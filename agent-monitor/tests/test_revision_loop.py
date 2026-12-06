import os
import unittest

import support
import desktop_jobs
import planning_daemon
import planning_queue

planning_daemon.log = lambda message: None


class RevisionLoop(support.StateCase):
    def setUp(self):
        super().setUp()
        self.projects = {'p': str(self.project), 'q': str(self.other)}

    def daemon(self):
        return planning_daemon.Daemon(self.projects)

    def tick(self, daemon=None, times=1):
        daemon = daemon or self.daemon()
        for _ in range(times):
            daemon.run_once()
            self.drain(daemon)

    def desktop_plan(self, project='p', spec='make hello.txt'):
        session = desktop_jobs.create_session(project, project)
        job = desktop_jobs.create_job(session, 'plan please', self.projects)
        with planning_queue.database() as connection:
            connection.execute("UPDATE desktop_jobs SET status = 'sent' WHERE id = ?", (job,))
        return desktop_jobs.register_spec(job, spec, self.projects), session

    def chat(self, session):
        with planning_queue.database() as connection:
            return connection.execute('SELECT chat FROM desktop_sessions WHERE id = ?', (session,)).fetchone()['chat']

    def feedback_jobs(self):
        with planning_queue.database() as connection:
            return [dict(r) for r in connection.execute('''SELECT j.id, j.prompt, j.status, t.session_id, f.plan_id AS for_plan
                FROM desktop_feedback f JOIN desktop_jobs j ON j.id = f.job_id JOIN desktop_turns t ON t.job_id = j.id
                WHERE f.kind = 'revise' ORDER BY f.created''')]

    def bridge_deliver_and_reply(self, session, reply):
        """Fake bridge: claim the waiting message for this chat, mark it sent, then ChatGPT answers."""
        claimed = desktop_jobs.claim_job([self.chat(session)])
        self.assertIsNotNone(claimed)
        desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
        desktop_jobs.save_reply(claimed['id'], reply)
        return claimed

    def send_back(self, times=1):
        os.environ['FAKE_REVIEW'] = 'Needs work.\nVERDICT: REVISE'
        self.tick(times=times)

    def test_full_loop_revise_then_approve_then_run(self):
        plan, session = self.desktop_plan()
        self.send_back(2)
        self.assertEqual(self.row(plan)['status'], 'needs-revision')
        feedback = self.feedback_jobs()
        self.assertEqual(len(feedback), 1)
        self.assertEqual((feedback[0]['for_plan'], feedback[0]['session_id'], feedback[0]['status']), (plan, session, 'waiting'))
        self.assertIn('Needs work.', feedback[0]['prompt'])
        self.assertIn('수정된 명세 전체', feedback[0]['prompt'])
        self.tick(times=2)   # still exactly one
        self.assertEqual(len(self.feedback_jobs()), 1)

        os.environ['FAKE_REVIEW'] = 'Good.\nVERDICT: APPROVE'
        self.bridge_deliver_and_reply(session, 'Revised spec: create hello.txt containing hi.')
        with planning_queue.database() as connection:
            revised = connection.execute('SELECT * FROM plans WHERE revises = ?', (plan,)).fetchone()
        self.assertEqual((revised['status'], revised['cwd']), ('review-pending', str(self.project)))
        self.assertEqual(revised['specification'], 'Revised spec: create hello.txt containing hi.')
        self.tick(times=3)
        self.assertEqual(self.row(revised['id'])['status'], 'session_ended')
        self.assertEqual((self.project / 'hello.txt').read_text(), 'hi\n')
        self.assertEqual(self.row(plan)['status'], 'needs-revision')

        # exactly one result message goes back for the auto-run, no extra notice
        desktop_jobs.share_plan_results(self.projects)
        desktop_jobs.share_plan_results(self.projects)
        results = [j for j in desktop_jobs.jobs() if j['prompt'].startswith('[Claude 구현 결과')]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['session_id'], session)

    def test_ordinary_replies_are_not_registered(self):
        plan, session = self.desktop_plan()
        job = desktop_jobs.create_job(session, 'just chatting', self.projects)
        claimed = desktop_jobs.claim_job([self.chat(session)])
        desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
        # claim_job delivers the oldest waiting job; whichever it was, only feedback jobs may register plans
        desktop_jobs.save_reply(claimed['id'], 'some long answer')
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM plans').fetchone()[0], 1)

    def test_round_cap_leaves_note_for_human(self):
        plan, session = self.desktop_plan()
        current = plan
        for round_number in range(1, 4):
            self.send_back(2)
            self.assertEqual(self.row(current)['status'], 'needs-revision')
            self.assertEqual(len(self.feedback_jobs()), round_number)
            self.bridge_deliver_and_reply(session, 'revision %d' % round_number)
            with planning_queue.database() as connection:
                current = connection.execute('SELECT id FROM plans WHERE revises = ?', (current,)).fetchone()['id']
        self.send_back(3)   # 4th REVISE: cap reached
        row = self.row(current)
        self.assertEqual(row['status'], 'needs-revision')
        self.assertIn('자동 수정 한도 도달', row['review'])
        self.assertEqual(len(self.feedback_jobs()), 3)
        self.tick(times=2)
        self.assertEqual(self.row(current)['review'].count('자동 수정 한도 도달'), 1)
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM plans').fetchone()[0], 4)

    def test_autorevise_off(self):
        os.environ['JEV_AUTOREVISE'] = '0'
        self.addCleanup(os.environ.pop, 'JEV_AUTOREVISE', None)
        plan, session = self.desktop_plan()
        self.send_back(3)
        self.assertEqual(self.row(plan)['status'], 'needs-revision')
        self.assertEqual(self.feedback_jobs(), [])
        self.assertEqual(desktop_jobs.queue_revision_feedback(self.projects), [])

    def test_autorevise_off_does_not_register_feedback_replies(self):
        plan, session = self.desktop_plan()
        self.send_back(2)
        os.environ['JEV_AUTOREVISE'] = '0'
        self.addCleanup(os.environ.pop, 'JEV_AUTOREVISE', None)
        self.bridge_deliver_and_reply(session, 'revised')
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM plans').fetchone()[0], 1)

    def test_idempotent_across_daemon_restart(self):
        plan, session = self.desktop_plan()
        self.send_back(2)
        for _ in range(3):   # fresh Daemon objects, as after a restart
            self.tick(self.daemon(), 2)
        self.assertEqual(len(self.feedback_jobs()), 1)
        self.bridge_deliver_and_reply(session, 'revised once')
        for _ in range(2):
            self.tick(self.daemon(), 1)
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM plans WHERE revises = ?', (plan,)).fetchone()[0], 1)
        desktop_jobs.save_reply(self.feedback_jobs()[0]['id'], 'revised once', idempotent=True)   # re-captured reply
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM plans').fetchone()[0], 2)

    def test_project_isolation(self):
        a, session_a = self.desktop_plan('p')
        b, session_b = self.desktop_plan('q', spec='other project spec')
        self.send_back(2)
        feedback = {item['for_plan']: item for item in self.feedback_jobs()}
        self.assertEqual(feedback[a]['session_id'], session_a)
        self.assertEqual(feedback[b]['session_id'], session_b)
        self.assertNotEqual(session_a, session_b)
        # q's chat only ever receives q's feedback
        claimed = desktop_jobs.claim_job([self.chat(session_b)])
        self.assertEqual(claimed['id'], feedback[b]['id'])
        desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
        desktop_jobs.save_reply(claimed['id'], 'revised for q')
        with planning_queue.database() as connection:
            revised = connection.execute('SELECT project, cwd FROM plans WHERE revises = ?', (b,)).fetchone()
            self.assertEqual((revised['project'], revised['cwd']), ('q', str(self.other)))
            self.assertIsNone(connection.execute('SELECT 1 FROM plans WHERE revises = ?', (a,)).fetchone())

    def test_project_not_registered_with_daemon_gets_nothing(self):
        plan, session = self.desktop_plan('q')
        os.environ['FAKE_REVIEW'] = 'x\nVERDICT: REVISE'
        planning_queue.do_review(plan)
        self.assertEqual(desktop_jobs.queue_revision_feedback({'p': str(self.project)}), [])
        self.assertEqual(self.feedback_jobs(), [])

    def test_mcp_plans_get_no_feedback_job(self):
        plan = self.plan()
        self.send_back(2)
        self.assertEqual(self.row(plan)['status'], 'needs-revision')
        self.assertEqual(self.feedback_jobs(), [])


if __name__ == '__main__':
    unittest.main()
