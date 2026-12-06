"""Probe 2: kill -9 the real daemon process at each step; after a restart nothing is lost, duplicated or stuck."""
import multiprocessing
import os
import random
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

import support
import desktop_jobs
import planning_daemon
import planning_queue

planning_daemon.log = lambda message: None
ROOT = Path(__file__).resolve().parents[1]
CONTEXT = multiprocessing.get_context('fork')


def wait_for(check, timeout=30, interval=0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = check()
        if value:
            return value
        time.sleep(interval)
    return check()


class DaemonProcessCase(support.StateCase):
    def setUp(self):
        super().setUp()
        os.environ.update(JEV_POLL_SECONDS='0.3', JEV_KILL_GRACE='0.3')
        self.started = []
        self.addCleanup(self.cleanup_processes)
        self.projects = {'p': str(self.project), 'q': str(self.other)}

    def start_daemon(self):
        log = open(str(Path(self.tmp.name) / 'daemon.out'), 'ab')
        self.addCleanup(log.close)
        process = subprocess.Popen([sys.executable, str(ROOT / 'planning_daemon.py'), '--project', 'p=' + str(self.project),
                                    '--project', 'q=' + str(self.other)], cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT)
        self.started.append(process)
        wait_for(lambda: planning_daemon.heartbeat_path().exists(), 10)
        return process

    def cleanup_processes(self):
        for process in self.started:   # only processes this test started, by pid
            if process.poll() is None:
                process.kill()
            process.wait()
        for line in (self.pids.read_text().split() if self.pids.exists() else []):
            if planning_queue.proc_start(int(line)):
                try:
                    os.kill(int(line), signal.SIGKILL)
                except OSError:
                    pass

    def status(self, plan):
        return self.row(plan)['status']

    def fake_pids(self):
        return [int(x) for x in self.pids.read_text().split()] if self.pids.exists() else []

    def review_calls(self):
        return [c for c in self.claude_calls() if '--agent' in c['args']]

    def run_calls(self):
        return [c for c in self.claude_calls() if '--print' in c['args']]


class CrashRestart(DaemonProcessCase):
    def test_kill9_mid_review_then_restart_reviews_once_and_runs(self):
        os.environ.update(FAKE_MODE='slow', FAKE_SLEEP='60', FAKE_ONCE=str(Path(self.tmp.name) / 'once'))
        plan = self.plan()
        first = self.start_daemon()
        self.assertTrue(wait_for(lambda: self.status(plan) == 'reviewing' and self.fake_pids()))
        orphan = self.fake_pids()[0]
        first.kill()
        first.wait()
        self.assertEqual(self.status(plan), 'reviewing')            # the crash left it in-progress...
        self.assertTrue(planning_queue.proc_start(orphan))          # ...and the stray claude is still running
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.status(plan) == 'session_ended', 30), self.status(plan))
        self.assertEqual(len(self.review_calls()), 2)               # crashed attempt + the retry
        self.assertEqual(len(self.run_calls()), 1)                  # but only one implementation run
        self.assertEqual(len(self.results(plan)), 1)
        self.assertFalse(planning_queue.proc_start(orphan), 'orphaned claude from the dead daemon was not killed')
        self.assertEqual((self.project / 'hello.txt').read_text(), 'hi\n')

    def test_kill9_mid_run_marks_failed_kills_orphan_and_never_reruns(self):
        os.environ.update(FAKE_MODE='slow', FAKE_SLEEP='60', FAKE_ONCE=str(Path(self.tmp.name) / 'once'))
        plan = self.plan(status='reviewed')
        first = self.start_daemon()
        self.assertTrue(wait_for(lambda: self.status(plan) == 'running' and self.fake_pids()))
        orphan = self.fake_pids()[0]
        first.kill()
        first.wait()
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.status(plan) == 'failed', 20), self.status(plan))
        results = self.results(plan)
        self.assertEqual(len(results), 1)
        self.assertIn('interrupted', results[0]['message'])
        self.assertTrue(wait_for(lambda: planning_queue.proc_start(orphan) is None, 5), 'orphan runner still alive')
        time.sleep(1.5)   # several more ticks: no re-run, no second result
        self.assertEqual(len(self.run_calls()), 1)
        self.assertEqual(len(self.results(plan)), 1)

    def test_sigterm_mid_run_stops_runner_and_records_stopped(self):
        os.environ.update(FAKE_MODE='slow', FAKE_SLEEP='60')
        plan = self.plan(status='reviewed')
        daemon = self.start_daemon()
        self.assertTrue(wait_for(lambda: self.status(plan) == 'running' and self.fake_pids()))
        runner = self.fake_pids()[0]
        daemon.send_signal(signal.SIGTERM)
        self.assertEqual(daemon.wait(30), 0)
        self.assertEqual(self.status(plan), 'stopped')
        self.assertFalse(planning_queue.proc_start(runner))
        self.assertFalse(planning_daemon.heartbeat_path().exists())   # clean stop removes the heartbeat
        self.assertEqual(len(self.results(plan)), 1)

    def test_restart_after_feedback_job_created_sends_it_exactly_once(self):
        os.environ['FAKE_REVIEW'] = 'Needs work.\nVERDICT: REVISE'
        session = desktop_jobs.create_session('p', 'p')
        job = desktop_jobs.create_job(session, 'plan please', self.projects)
        with planning_queue.database() as connection:
            connection.execute("UPDATE desktop_jobs SET status = 'sent' WHERE id = ?", (job,))
        plan = desktop_jobs.register_spec(job, 'draft spec', self.projects)
        for _ in range(3):   # crash and restart the daemon around the feedback step several times
            daemon = self.start_daemon()
            wait_for(lambda: self.status(plan) == 'needs-revision', 20)
            time.sleep(1.0)
            daemon.kill()
            daemon.wait()
        with planning_queue.database() as connection:
            jobs = connection.execute("SELECT job_id FROM desktop_feedback WHERE plan_id = ? AND kind = 'revise'", (plan,)).fetchall()
            waiting = connection.execute("SELECT COUNT(*) FROM desktop_jobs WHERE prompt LIKE '[Opus 검토 결과%'").fetchone()[0]
        self.assertEqual((len(jobs), waiting), (1, 1))
        self.assertEqual(len(self.review_calls()), 1)   # a settled review is never repeated by restarts


def _loop_feedback(projects):
    while True:
        desktop_jobs.queue_revision_feedback(projects)


def _loop_replies(session_chat):
    while True:
        claimed = desktop_jobs.claim_job([session_chat])
        if claimed:
            desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
            desktop_jobs.save_reply(claimed['id'], 'revised %s' % claimed['id'])


class KilledMidTransaction(support.StateCase):
    """kill -9 a process that loops over the feedback-creation and reply-registration transactions at random moments."""

    def test_feedback_creation_and_reply_registration_are_atomic_under_kill9(self):
        projects = {'p': str(self.project)}
        session = desktop_jobs.create_session('p', 'p')
        os.environ['FAKE_REVIEW'] = 'x\nVERDICT: REVISE'
        plans = []
        for number in range(12):
            job = desktop_jobs.create_job(session, 'plan %d' % number, projects)
            with planning_queue.database() as connection:
                connection.execute("UPDATE desktop_jobs SET status = 'sent' WHERE id = ?", (job,))
            plans.append(desktop_jobs.register_spec(job, 'draft %d' % number, projects))
        for plan in plans:
            planning_queue.do_review(plan)
        chat = self.chat(session)
        rng = random.Random(7)
        for target in (_loop_feedback, _loop_replies, _loop_feedback, _loop_replies, _loop_feedback, _loop_replies):
            child = CONTEXT.Process(target=target, args=(projects if target is _loop_feedback else chat,))
            child.start()
            time.sleep(rng.uniform(0.05, 0.4))
            os.kill(child.pid, signal.SIGKILL)
            child.join(10)
        for _ in range(30):   # whatever is left after the kills: finish normally
            desktop_jobs.queue_revision_feedback(projects)
            claimed = desktop_jobs.claim_job([chat])
            if claimed:
                desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
                desktop_jobs.save_reply(claimed['id'], 'revised %s' % claimed['id'])
        with planning_queue.database() as connection:
            feedback = [dict(r) for r in connection.execute("SELECT * FROM desktop_feedback WHERE kind = 'revise'")]
            self.assertEqual(sorted(f['plan_id'] for f in feedback), sorted(plans))     # exactly one per plan: none lost, none doubled
            for item in feedback:
                job = connection.execute('SELECT * FROM desktop_jobs WHERE id = ?', (item['job_id'],)).fetchone()
                self.assertIsNotNone(job, 'feedback row without its job (torn)')
                self.assertIsNotNone(connection.execute('SELECT 1 FROM desktop_turns WHERE job_id = ?', (item['job_id'],)).fetchone())
                children = connection.execute('SELECT id FROM plans WHERE revises = ?', (item['plan_id'],)).fetchall()
                self.assertLessEqual(len(children), 1)
                if job['status'] == 'registered':
                    self.assertEqual(len(children), 1)
                    self.assertEqual(job['plan_id'], children[0]['id'])
                else:
                    self.assertEqual(children, [])
                    self.assertIsNone(job['plan_id'])
                    reply = connection.execute('SELECT reply FROM desktop_turns WHERE job_id = ?', (item['job_id'],)).fetchone()['reply']
                    self.assertIsNone(reply, 'reply stored without registering a plan (torn)')

    def chat(self, session):
        with planning_queue.database() as connection:
            return connection.execute('SELECT chat FROM desktop_sessions WHERE id = ?', (session,)).fetchone()['chat']


if __name__ == '__main__':
    unittest.main()
