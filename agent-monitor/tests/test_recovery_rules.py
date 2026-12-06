"""Round-2 probes: stale-recovery edge cases and housekeeping (disk hygiene)."""
import os
import subprocess
import time
import unittest

import support
import planning_daemon
import planning_queue

planning_daemon.log = lambda message: None


class RecoveryRules(support.StateCase):
    def claim(self, plan, status, owner, age=7200):
        with planning_queue.database() as connection:
            connection.execute('UPDATE plans SET status = ?, owner = ?, updated = ? WHERE id = ?', (status, owner, time.time() - age, plan))

    def test_live_owner_is_never_recovered_by_the_clock(self):
        other = subprocess.Popen(['sleep', '60'])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        plan = self.plan()
        self.claim(plan, 'running', planning_queue.process_ref(other.pid))   # e.g. the dashboard server running it, clock jumped
        self.assertEqual(planning_daemon.recover_stale(), [])
        self.assertEqual(self.row(plan)['status'], 'running')
        other.kill()
        other.wait()
        self.assertEqual(planning_daemon.recover_stale()[0][1:], ('running', 'failed'))   # owner gone: immediate, no waiting

    def test_dead_pid_reuse_is_not_mistaken_for_the_owner(self):
        plan = self.plan()
        self.claim(plan, 'reviewing', f'{os.getpid()}:1', age=0)   # same pid, different start time = a different process
        self.assertEqual(planning_daemon.recover_stale()[0][1:], ('reviewing', 'review-pending'))

    def test_own_row_without_a_working_thread_is_recovered_but_not_while_in_flight(self):
        plan = self.plan()
        self.claim(plan, 'reviewing', planning_queue.process_ref(), age=0)
        self.assertEqual(planning_daemon.recover_stale(current={plan}), [])
        self.assertEqual(planning_daemon.recover_stale()[0][1:], ('reviewing', 'review-pending'))

    def test_recovery_kills_a_leftover_runner_but_only_if_it_is_the_recorded_process(self):
        runner = subprocess.Popen(['sleep', '60'], start_new_session=True)
        self.addCleanup(runner.wait)
        self.addCleanup(runner.kill)
        plan = self.plan()
        self.claim(plan, 'running', '1:1')
        with planning_queue.database() as connection:
            connection.execute('UPDATE plans SET runner_ref = ? WHERE id = ?', (f'{runner.pid}:1', plan))   # wrong start time
        planning_daemon.recover_stale()
        time.sleep(0.3)
        self.assertIsNone(runner.poll(), 'killed a process that merely reused the pid')
        plan2 = self.plan(title='second', cwd=self.other)
        self.claim(plan2, 'running', '1:1')
        with planning_queue.database() as connection:
            connection.execute('UPDATE plans SET runner_ref = ? WHERE id = ?', (planning_queue.process_ref(runner.pid), plan2))
        planning_daemon.recover_stale()
        self.assertIsNotNone(runner.wait(10))

    def test_review_is_refused_unless_the_plan_is_pending(self):
        plan = self.plan()
        with planning_queue.database() as connection:
            connection.execute("UPDATE plans SET status = 'reviewing', owner = 'x:1' WHERE id = ?", (plan,))
        # the real owner (this process) finishes after someone else already recovered the row
        os.environ['FAKE_REVIEW'] = 'late\nVERDICT: APPROVE'
        with self.assertRaises(SystemExit):
            planning_queue.do_review(plan)   # status is not review-pending: refused outright
        self.assertEqual(self.row(plan)['status'], 'reviewing')

    def test_mark_failed_reports_only_real_failures(self):
        plan = self.plan(status='running')
        planning_daemon.mark_failed(plan, 'late failure')
        self.assertEqual(self.row(plan)['status'], 'running')
        self.assertEqual(self.results(plan), [])

    def test_housekeeping_prunes_old_logs_and_leftovers_only(self):
        directory = planning_queue.state_file().parent
        self.plan()
        old_id, new_id = 'a' * 8 + '-0000-0000-0000-' + 'b' * 12, 'c' * 8 + '-0000-0000-0000-' + 'd' * 12
        old, new = directory / f'{old_id}-claude.log', directory / f'{new_id}-claude.log'
        stale_dir, fresh_dir = directory / 'agent-result-old', directory / 'agent-result-new'
        tmp_beat = directory / 'daemon.heartbeat.json.123.tmp'
        keep = directory / 'daemon.log'
        for path in (old, new, tmp_beat, keep):
            path.write_text('x')
        stale_dir.mkdir()
        fresh_dir.mkdir()
        past = time.time() - 40 * 86400
        for path in (old, stale_dir):
            os.utime(str(path), (past, past))
        os.utime(str(tmp_beat), (time.time() - 7200,) * 2)
        self.assertEqual(planning_daemon.housekeeping(), 3)
        self.assertEqual(sorted(p.name for p in (old, new, stale_dir, fresh_dir, tmp_beat, keep) if p.exists()),
                         sorted([new.name, fresh_dir.name, keep.name]))


if __name__ == '__main__':
    unittest.main()
