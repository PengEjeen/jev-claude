import os
import time
import unittest

import support
import planning_daemon
import planning_queue
import desktop_jobs

planning_daemon.log = lambda message: None   # keep test output quiet


class ParseVerdict(unittest.TestCase):
    def test_approve_and_revise(self):
        self.assertEqual(planning_queue.parse_verdict('notes\nVERDICT: APPROVE'), 'APPROVE')
        self.assertEqual(planning_queue.parse_verdict('notes\nVERDICT: REVISE\n\n'), 'REVISE')

    def test_markdown_decoration_on_last_line_is_tolerated(self):
        self.assertEqual(planning_queue.parse_verdict('x\n**VERDICT: APPROVE**'), 'APPROVE')
        self.assertEqual(planning_queue.parse_verdict('x\n`VERDICT: APPROVE`'), 'APPROVE')

    def test_anything_else_is_revise(self):
        for text in ('', None, 'no verdict', 'VERDICT: APPROVE\nbut wait', 'VERDICT: MAYBE', 'verdict: approve',
                     'VERDICT: APPROVE please', 'I would APPROVE this'):
            self.assertEqual(planning_queue.parse_verdict(text), 'REVISE', text)


class Transitions(support.StateCase):
    def test_review_approve_then_run(self):
        plan = self.plan()
        self.assertEqual(planning_queue.do_review(plan)[0], 'APPROVE')
        self.assertEqual(self.row(plan)['status'], 'reviewed')
        self.assertEqual(planning_queue.run_plan(plan, headless=True, autonomous=True), 0)
        self.assertEqual(self.row(plan)['status'], 'session_ended')
        self.assertTrue((self.project / 'hello.txt').is_file())
        self.assertEqual([r['status'] for r in self.results(plan)], ['session_ended'])
        run = self.claude_calls()[-1]
        self.assertIn('Do not merge, push', run['stdin'])
        self.assertIn('acceptEdits', run['args'])

    def test_review_revise(self):
        os.environ['FAKE_REVIEW'] = 'Too vague.\nVERDICT: REVISE'
        plan = self.plan()
        self.assertEqual(planning_queue.do_review(plan)[0], 'REVISE')
        row = self.row(plan)
        self.assertEqual((row['status'], row['verdict']), ('needs-revision', 'REVISE'))
        with self.assertRaises(SystemExit):
            planning_queue.run_plan(plan, headless=True)

    def test_missing_verdict_means_needs_revision(self):
        os.environ['FAKE_REVIEW'] = 'Sounds good to me.'
        plan = self.plan()
        planning_queue.do_review(plan)
        self.assertEqual(self.row(plan)['status'], 'needs-revision')

    def test_failed_review_restores_previous_status(self):
        os.environ['FAKE_CLAUDE_FAIL'] = '1'
        plan = self.plan()
        with self.assertRaises(SystemExit):
            planning_queue.do_review(plan)
        self.assertEqual(self.row(plan)['status'], 'review-pending')

    def test_review_pending_cannot_run_without_skip_review(self):
        plan = self.plan()
        with self.assertRaises(SystemExit):
            planning_queue.run_plan(plan, headless=True)
        self.assertEqual(self.row(plan)['status'], 'review-pending')
        self.assertEqual(planning_queue.run_plan(plan, headless=True, skip_review=True), 0)

    def test_legacy_queued_rows_still_run_manually(self):
        plan = self.plan(status='queued')
        self.assertEqual(planning_queue.run_plan(plan, headless=True), 0)
        self.assertEqual(self.row(plan)['status'], 'session_ended')

    def test_failed_run_is_recorded(self):
        plan = self.plan(status='reviewed')
        os.environ['FAKE_CLAUDE_FAIL'] = '1'
        self.assertNotEqual(planning_queue.run_plan(plan, headless=True), 0)
        self.assertEqual(self.row(plan)['status'], 'failed')

    def test_denied_run_that_changed_nothing_is_failed(self):
        plan = self.plan(status='reviewed')
        os.environ.update(FAKE_DENY='1', FAKE_WRITE='0')
        self.assertEqual(planning_queue.run_plan(plan, headless=True), 1)
        self.assertEqual(self.row(plan)['status'], 'failed')
        self.assertIn('Run blocked', self.results(plan)[0]['message'])

    def test_denial_with_real_changes_is_still_success_with_note(self):
        plan = self.plan(status='reviewed')
        os.environ['FAKE_DENY'] = '1'
        self.assertEqual(planning_queue.run_plan(plan, headless=True), 0)
        self.assertEqual(self.row(plan)['status'], 'session_ended')
        self.assertIn('denied by permissions', self.results(plan)[0]['message'])

    def test_one_running_job_per_project(self):
        first, second = self.plan(status='reviewed'), self.plan(status='reviewed', title='Second')
        with planning_queue.database() as connection:
            connection.execute("UPDATE plans SET status = 'running' WHERE id = ?", (first,))
        with self.assertRaises(ValueError):
            planning_queue.run_plan(second, headless=True)


class Daemon(support.StateCase):
    def daemon(self):
        return planning_daemon.Daemon({'p': str(self.project), 'q': str(self.other)})

    def tick(self, daemon, times=2):
        for _ in range(times):
            daemon.run_once()
            self.drain(daemon)

    def test_full_automatic_flow(self):
        plan = self.plan()
        self.tick(self.daemon(), 3)
        self.assertEqual(self.row(plan)['status'], 'session_ended')
        self.assertEqual(self.row(plan)['verdict'], 'APPROVE')

    def test_revise_stops_the_flow(self):
        os.environ['FAKE_REVIEW'] = 'VERDICT: REVISE'
        plan = self.plan()
        self.tick(self.daemon(), 3)
        self.assertEqual(self.row(plan)['status'], 'needs-revision')
        self.assertFalse((self.project / 'hello.txt').exists())

    def test_autorun_off_reviews_only(self):
        os.environ['JEV_AUTORUN'] = '0'
        plan = self.plan()
        self.tick(self.daemon(), 4)
        self.assertEqual(self.row(plan)['status'], 'reviewed')
        self.assertFalse((self.project / 'hello.txt').exists())
        self.assertFalse(any('--print' in call['args'] for call in self.claude_calls()))

    def test_autorun_off_still_allows_manual_run(self):
        os.environ['JEV_AUTORUN'] = '0'
        plan = self.plan()
        self.tick(self.daemon(), 2)
        self.assertEqual(planning_queue.run_plan(plan, headless=True), 0)

    def test_daemon_ignores_legacy_queued(self):
        plan = self.plan(status='queued')
        self.tick(self.daemon(), 3)
        self.assertEqual(self.row(plan)['status'], 'queued')
        self.assertEqual(self.claude_calls(), [])

    def test_project_isolation(self):
        a = self.plan(project='p', cwd=self.project)
        b = self.plan(project='q', cwd=self.other)
        c = self.plan(project='p', cwd=self.project, title='Second in p')
        found = planning_daemon.candidates(True)
        self.assertEqual({row['id'] for row in found.values()}, {a, b})   # oldest per project only
        self.tick(self.daemon(), 1)
        self.assertEqual(self.row(a)['status'], 'reviewed')
        self.assertEqual(self.row(b)['status'], 'reviewed')
        self.assertEqual(self.row(c)['status'], 'review-pending')
        self.tick(self.daemon(), 1)
        self.assertEqual((self.project / 'hello.txt').read_text(), 'hi\n')
        self.assertEqual((self.other / 'hello.txt').read_text(), 'hi\n')
        runs = [call['cwd'] for call in self.claude_calls() if '--print' in call['args']]
        self.assertEqual(sorted(runs), sorted([str(self.project), str(self.other)]))

    def test_busy_project_defers_reviewed_plan(self):
        running, waiting = self.plan(status='running'), self.plan(status='reviewed', title='Waiting')
        self.assertEqual(planning_daemon.candidates(True), {})
        with planning_queue.database() as connection:
            connection.execute("UPDATE plans SET status = 'session_ended' WHERE id = ?", (running,))
        self.assertEqual([row['id'] for row in planning_daemon.candidates(True).values()], [waiting])

    def test_unregistered_project_is_refused(self):
        stranger = self.project.parent / 'stranger'
        stranger.mkdir()
        plan = self.plan(project='x', cwd=stranger)
        self.tick(self.daemon(), 1)
        self.assertEqual(self.row(plan)['status'], 'failed')
        self.assertEqual(self.claude_calls(), [])

    def test_stale_recovery(self):
        reviewing, running, fresh = self.plan(), self.plan(title='B', cwd=self.other), self.plan(title='C', cwd=self.other)
        old = time.time() - 3600
        with planning_queue.database() as connection:
            connection.execute("UPDATE plans SET status = 'reviewing', updated = ? WHERE id = ?", (old, reviewing))
            connection.execute("UPDATE plans SET status = 'running', updated = ? WHERE id = ?", (old, running))
            connection.execute("UPDATE plans SET status = 'running', updated = ? WHERE id = ?", (time.time(), fresh))
        recovered = {item[0]: item[2] for item in planning_daemon.recover_stale()}
        self.assertEqual(recovered, {reviewing: 'review-pending', running: 'failed'})
        self.assertEqual(self.row(reviewing)['status'], 'review-pending')
        self.assertEqual(self.row(running)['status'], 'failed')
        self.assertIn('stuck', self.results(running)[0]['message'])
        self.assertEqual(self.row(fresh)['status'], 'running')

    def test_stale_recovery_skips_jobs_in_flight(self):
        plan = self.plan(status='running')
        with planning_queue.database() as connection:
            connection.execute('UPDATE plans SET updated = ?', (time.time() - 3600,))
        self.assertEqual(planning_daemon.recover_stale(current={plan}), [])
        os.environ['JEV_STALE_SECONDS'] = '999999'
        self.assertEqual(planning_daemon.recover_stale(), [])


class DesktopPath(support.StateCase):
    def sent_job(self, projects):
        session = desktop_jobs.create_session('p', 'p')
        job = desktop_jobs.create_job(session, 'please plan hello', projects)
        with planning_queue.database() as connection:
            connection.execute("UPDATE desktop_jobs SET status = 'sent' WHERE id = ?", (job,))
        return job

    def test_register_spec_creates_review_pending_plan(self):
        projects = {'p': str(self.project)}
        job = self.sent_job(projects)
        plan = desktop_jobs.register_spec(job, 'Create hello.txt containing hi.', projects)
        row = self.row(plan)
        self.assertEqual((row['status'], row['project'], row['cwd']), ('review-pending', 'p', str(self.project)))
        self.assertEqual(desktop_jobs.register_spec(job, 'ignored second spec', projects), plan)   # idempotent

    def test_desktop_plan_is_reviewed_run_and_result_shared_back(self):
        projects = {'p': str(self.project)}
        job = self.sent_job(projects)
        plan = desktop_jobs.register_spec(job, 'Create hello.txt containing hi.', projects)
        daemon = planning_daemon.Daemon(projects)
        for _ in range(3):
            daemon.run_once()
            self.drain(daemon)
        self.assertEqual(self.row(plan)['status'], 'session_ended')
        desktop_jobs.share_plan_results(projects)
        shared = [j for j in desktop_jobs.jobs() if j['id'] != job]
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0]['status'], 'waiting')
        self.assertIn('작업 완료', shared[0]['prompt'])
        self.assertIn('implemented', shared[0]['prompt'])
        desktop_jobs.share_plan_results(projects)   # not duplicated
        self.assertEqual(len(desktop_jobs.jobs()), 2)

    def test_failed_auto_run_is_also_shared_back(self):
        projects = {'p': str(self.project)}
        job = self.sent_job(projects)
        plan = desktop_jobs.register_spec(job, 'Create hello.txt containing hi.', projects)
        planning_queue.do_review(plan)
        os.environ['FAKE_CLAUDE_FAIL'] = '1'
        planning_queue.run_plan(plan, headless=True, autonomous=True)
        desktop_jobs.share_plan_results(projects)
        self.assertIn('실행 실패', [j for j in desktop_jobs.jobs() if j['id'] != job][0]['prompt'])

    def test_manual_run_of_registered_plan_needs_review_or_skip(self):
        projects = {'p': str(self.project)}
        plan = desktop_jobs.register_spec(self.sent_job(projects), 'Create hello.txt containing hi.', projects)
        with self.assertRaises(SystemExit):
            planning_queue.run_plan(plan, headless=True)
        planning_queue.do_review(plan)
        self.assertEqual(planning_queue.run_plan(plan, headless=True), 0)


class McpServer(support.StateCase):
    def test_submit_and_status(self):
        try:
            import planning_mcp
        except ImportError:
            self.skipTest('mcp package (Python >= 3.10) not installed for this interpreter')
        server = planning_mcp.create_server({'p': str(self.project)})
        self.assertTrue(server)
        submitted = planning_mcp.submit_guidance(planning_queue.save_plan('p', str(self.project), 't', 's', status='review-pending'))
        self.assertEqual(submitted['plan_id'], submitted['id'])
        view = planning_mcp.status_view(planning_queue.plan_status(submitted['id']))
        self.assertEqual(view['status'], 'review-pending')
        with self.assertRaises(ValueError):
            planning_mcp.status_view(None)


if __name__ == '__main__':
    unittest.main()
