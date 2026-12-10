"""The monitor driving the real jev-harness-router/bin/codex-task.sh with a fake `codex` on PATH."""
import os
import signal
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

import support
import desktop_jobs
import planning_queue

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / 'jev-harness-router' / 'bin' / 'codex-task.sh'

FAKE_CODEX = r'''#!/usr/bin/env bash
cat >/dev/null
printf '%s' "${JEV_CODEX_TIMEOUT:-unset}" > "$FAKE_DIR/budget"
if [[ -n ${FAKE_TREE:-} ]]; then
    [[ $FAKE_TREE == stubborn ]] && trap '' TERM
    if [[ $FAKE_TREE == respawn ]]; then
        # Starts another process while shutting down, then exits and leaves it behind.
        trap 'sleep 60 >/dev/null 2>&1 & echo "$!" >> "$FAKE_DIR/pids"; exit 143' TERM
    elif [[ $FAKE_TREE == clean-env ]]; then
        trap 'env -i /bin/sleep 60 >/dev/null 2>&1 & echo "$!" >> "$FAKE_DIR/pids"; exit 143' TERM
    elif [[ $FAKE_TREE == detached ]]; then
        # Clean environment and its own session: nothing ties it to this run except ancestry.
        trap 'env -i /usr/bin/setsid /bin/sleep 60 >/dev/null 2>&1 & echo "$!" >> "$FAKE_DIR/pids"; exit 143' TERM
    fi
    sleep 60 >/dev/null 2>&1 &
    echo "$$ $!" > "$FAKE_DIR/pids"
    wait
fi
while [[ $# -gt 0 ]]; do
    if [[ $1 == --output-last-message ]]; then printf '%s\n' "${FAKE_REPLY:-}" > "$2"; fi
    shift
done
exit "${FAKE_EXIT:-0}"
'''

FINDINGS = 'Bug at hello.py:1: the greeting is missing.'


class CodexCase(support.StateCase):
    def setUp(self):
        super().setUp()
        self.fake_dir = Path(self.tmp.name).resolve() / 'codex-bin'
        self.fake_dir.mkdir()
        codex = self.fake_dir / 'codex'
        codex.write_text(FAKE_CODEX)
        codex.chmod(0o755)
        patch = mock.patch.dict(os.environ, {
            'PATH': str(self.fake_dir) + os.pathsep + os.environ['PATH'], 'HOME': str(self.fake_dir),
            'FAKE_DIR': str(self.fake_dir), 'JEV_CODEX_DISABLED': '0'})
        patch.start()
        self.addCleanup(patch.stop)
        for key in ('JEV_CODEX_TIMEOUT', 'FAKE_REPLY', 'FAKE_EXIT', 'FAKE_TREE'):
            os.environ.pop(key, None)

    def verify(self, plan):
        return planning_queue.run_plan(plan, runner='verify', headless=True)


class Verdicts(CodexCase):
    CASES = ((FINDINGS + '\nVERDICT: FAIL', 3, 'verification_failed'),
             (FINDINGS, 4, 'verification_no_verdict'))

    def test_findings_are_kept_and_the_plan_can_be_verified_again(self):
        for reply, code, result in self.CASES:
            for prior in ('queued', 'reviewed', 'session_ended'):
                with self.subTest(code=code, prior=prior):
                    os.environ['FAKE_REPLY'] = reply
                    plan = self.plan(status=prior, title=f'{prior} {code}')
                    self.assertEqual(self.verify(plan), code)
                    self.assertEqual(self.row(plan)['status'], prior)
                    saved = self.results(plan)[-1]
                    self.assertEqual(saved['status'], result)
                    self.assertIn(FINDINGS, saved['message'])
                    self.assertNotIn('Run failed', saved['message'])
                    os.environ['FAKE_REPLY'] = 'Fixed.\nVERDICT: PASS'
                    self.assertEqual(self.verify(plan), 0)
                    self.assertEqual(self.row(plan)['status'], 'verification_ended')

    def test_repeated_verification_does_not_use_up_the_daemon_run_attempts(self):
        os.environ['FAKE_REPLY'] = 'VERDICT: FAIL'
        plan = self.plan(status='reviewed')
        for _ in range(4):
            self.verify(plan)
        self.assertEqual(planning_queue.attempt_info(plan, 'run')[0], 0)

    def test_codex_crashing_with_a_verdict_exit_code_is_still_a_failed_run(self):
        for code in ('3', '4'):
            with self.subTest(code=code):
                os.environ['FAKE_EXIT'] = code
                plan = self.plan(status='reviewed', title=code)
                self.assertEqual(self.verify(plan), 1)
                self.assertEqual(self.row(plan)['status'], 'failed')

    def test_both_outcomes_are_shared_back_to_the_chat(self):
        projects = {'p': str(self.project)}
        session = desktop_jobs.create_session('p', 'p')
        job = desktop_jobs.create_job(session, 'please plan hello', projects)
        with planning_queue.database() as connection:
            connection.execute("UPDATE desktop_jobs SET status = 'sent' WHERE id = ?", (job,))
        plan = desktop_jobs.register_spec(job, 'Create hello.txt containing hi.', projects)
        with planning_queue.database() as connection:
            connection.execute("UPDATE plans SET status = 'reviewed' WHERE id = ?", (plan,))
        for reply, _, _ in self.CASES:
            os.environ['FAKE_REPLY'] = reply
            self.verify(plan)
        desktop_jobs.share_plan_results(projects)
        prompts = [item['prompt'] for item in desktop_jobs.jobs() if item['id'] != job]
        self.assertEqual(len(prompts), 2)
        self.assertIn('검증 실패', prompts[0])
        self.assertIn('검증 판정 없음', prompts[1])
        self.assertTrue(all(FINDINGS in prompt for prompt in prompts))

    def test_the_dashboard_has_labels_for_the_new_results(self):
        static = ROOT / 'agent-monitor' / 'static'
        for name in ('fmt.js', 'model.js'):
            text = (static / name).read_text()
            for _, _, result in self.CASES:
                self.assertIn(result, text, name)


class Timeouts(CodexCase):
    def test_the_monitor_budget_is_passed_to_the_wrapper(self):
        for configured, expected in ((None, '7200'), ('1234', '1234')):
            with self.subTest(configured=configured):
                if configured:
                    os.environ['JEV_RUN_TIMEOUT'] = configured
                os.environ['FAKE_REPLY'] = 'VERDICT: PASS'
                self.assertEqual(self.verify(self.plan(status='reviewed', title=expected)), 0)
                self.assertEqual((self.fake_dir / 'budget').read_text(), expected)

    def test_a_wrapper_timeout_is_reported_as_a_timeout(self):
        os.environ['FAKE_EXIT'] = '124'
        plan = self.plan(status='reviewed')
        self.assertEqual(self.verify(plan), 124)
        message = self.results(plan)[-1]['message']
        self.assertIn('time limit', message)
        self.assertNotIn('Run failed', message)


class ProcessTree(CodexCase):
    def tree_pids(self):
        pids = [int(pid) for pid in (self.fake_dir / 'pids').read_text().split()]
        self.addCleanup(self.reap, pids)
        return pids

    @staticmethod
    def reap(pids):
        for pid in pids:
            if planning_queue.proc_start(pid):
                os.kill(pid, signal.SIGKILL)

    def assert_all_dead(self):
        pids = self.tree_pids()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and any(planning_queue.proc_start(pid) for pid in pids):
            time.sleep(0.05)
        self.assertEqual([pid for pid in pids if planning_queue.proc_start(pid)], [], 'codex processes were left running')

    def test_the_monitor_stopping_the_wrapper_stops_codex_and_its_children(self):
        for mode in ('polite', 'stubborn'):
            with self.subTest(mode=mode):
                os.environ.update(FAKE_TREE=mode, JEV_CODEX_TIMEOUT='60')
                log = self.fake_dir / 'log'
                outcome = planning_queue.supervise([str(WRAPPER), 'verify'], str(self.project), os.environ.copy(), 'task', log,
                                                   timeout=1.5)
                self.assertEqual(outcome.reason, 'timeout')
                self.assert_all_dead()

    def test_the_wrapper_timeout_stops_codex_and_its_children(self):
        for mode in ('polite', 'stubborn', 'respawn', 'clean-env', 'detached'):
            with self.subTest(mode=mode):
                os.environ.update(FAKE_TREE=mode, JEV_CODEX_TIMEOUT='1')
                run = subprocess.run([str(WRAPPER), 'verify'], cwd=str(self.project), input=b'task', capture_output=True,
                                     timeout=40)
                self.assertEqual(run.returncode, 124, run.stderr)
                self.assert_all_dead()


if __name__ == '__main__':
    unittest.main()
