"""Probe 5: revision loop edge cases (extraction, duplicate and late replies, caps across restarts, isolation)."""
import os
import unittest

import support
import desktop_jobs
import planning_daemon
import planning_queue
import test_revision_loop

planning_daemon.log = lambda message: None


class SpecExtraction(unittest.TestCase):
    extract = staticmethod(desktop_jobs.extract_spec)

    def test_plain_reply_is_used_verbatim(self):
        text = 'Create hello.txt containing hi.\n\nAcceptance:\n- file exists'
        self.assertEqual(self.extract(text), text)

    def test_whole_reply_wrapped_in_a_fence(self):
        self.assertEqual(self.extract('```markdown\n# Spec\nDo the thing.\n```'), '# Spec\nDo the thing.')
        self.assertEqual(self.extract('~~~\n# Spec\nDo the thing.\n~~~'), '# Spec\nDo the thing.')

    def test_preamble_and_postscript_around_a_fenced_block(self):
        reply = ('Here is the revised specification, addressing all review points:\n\n```markdown\n# Spec\nDo the thing carefully.\n\n'
                 'Acceptance: tests pass.\n```\n\nLet me know if you want changes!')
        self.assertEqual(self.extract(reply), '# Spec\nDo the thing carefully.\n\nAcceptance: tests pass.')

    def test_fenced_spec_that_itself_contains_code(self):
        reply = ('Sure!\n````markdown\n# Spec\nAdd the helper:\n\n```python\ndef add(a, b):\n    return a + b\n```\n\nAcceptance: add(1, 2) == 3\n````')
        self.assertEqual(self.extract(reply), '# Spec\nAdd the helper:\n\n```python\ndef add(a, b):\n    return a + b\n```\n\nAcceptance: add(1, 2) == 3')
        triple = 'Sure:\n```\n# Spec\nAdd the helper:\n```python\nx = 1\n```\nAcceptance: x is 1 and plenty of other words to dominate\n```'
        self.assertIn('x = 1', self.extract(triple))
        self.assertTrue(self.extract(triple).startswith('# Spec'))

    def test_spec_with_a_code_sample_is_not_cut_apart(self):
        reply = '# Plan\nIntro paragraph.\n\n```py\nprint(1)\n```\n\n' + 'More requirements follow here. ' * 12
        self.assertEqual(self.extract(reply), reply.strip())

    def test_labelled_section(self):
        reply = 'Thanks for the feedback, I have tightened the scope.\n\n**Revised specification:**\n\n# Title\nbody body body body body'
        self.assertEqual(self.extract(reply), '# Title\nbody body body body body')
        reply = 'Updated below.\n\n## Specification\n\nDo the thing with enough detail here.'
        self.assertEqual(self.extract(reply), 'Do the thing with enough detail here.')
        korean = '검토 반영했습니다.\n\n수정된 명세:\n\n# 제목\n내용 내용 내용 내용 내용 내용'
        self.assertEqual(self.extract(korean), '# 제목\n내용 내용 내용 내용 내용 내용')

    def test_spec_that_starts_with_its_own_heading_is_kept(self):
        text = '# Specification\nDo X with enough details to be a real spec.'
        self.assertEqual(self.extract(text), text)

    def test_never_empty(self):
        self.assertEqual(self.extract('```\n```'), '```\n```')
        self.assertEqual(self.extract('  x  '), 'x')


class Replies(test_revision_loop.RevisionLoop):
    def test_markdown_wrapped_reply_registers_the_inner_spec(self):
        plan, session = self.desktop_plan()
        self.send_back(2)
        self.bridge_deliver_and_reply(session, 'Here is the revised spec:\n\n```markdown\nRevised: create hello.txt containing hi.\n```\n\nThanks!')
        with planning_queue.database() as connection:
            revised = connection.execute('SELECT * FROM plans WHERE revises = ?', (plan,)).fetchone()
        self.assertEqual(revised['specification'], 'Revised: create hello.txt containing hi.')

    def test_reply_arriving_twice_creates_one_plan(self):
        plan, session = self.desktop_plan()
        self.send_back(2)
        claimed = self.bridge_deliver_and_reply(session, 'revised once')
        with self.assertRaises(ValueError):
            desktop_jobs.save_reply(claimed['id'], 'revised once')                  # plain duplicate is refused
        desktop_jobs.save_reply(claimed['id'], 'different text', idempotent=True)   # re-captured reply is a no-op
        desktop_jobs.save_reply(claimed['id'], 'revised once', idempotent=True)
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM plans WHERE revises = ?', (plan,)).fetchone()[0], 1)

    def test_reply_after_the_plan_was_superseded_does_not_fork_the_chain(self):
        plan, session = self.desktop_plan()
        self.send_back(2)
        # a human (or MCP) resubmits a fixed plan before ChatGPT answers
        manual = planning_queue.save_plan('p', str(self.project), 'Add hello', 'Human fixed spec', status='review-pending', revises=plan)['id']
        claimed = self.bridge_deliver_and_reply(session, 'late ChatGPT revision')
        with planning_queue.database() as connection:
            children = [r['id'] for r in connection.execute('SELECT id FROM plans WHERE revises = ?', (plan,))]
            job = connection.execute('SELECT * FROM desktop_jobs WHERE id = ?', (claimed['id'],)).fetchone()
        self.assertEqual(children, [manual])
        self.assertEqual((job['status'], job['plan_id']), ('registered', manual))

    def test_no_feedback_when_the_plan_was_already_revised(self):
        plan, session = self.desktop_plan()
        os.environ['FAKE_REVIEW'] = 'x\nVERDICT: REVISE'
        planning_queue.do_review(plan)
        planning_queue.save_plan('p', str(self.project), 'Add hello', 'Human fixed spec', status='review-pending', revises=plan)
        self.assertEqual(desktop_jobs.queue_revision_feedback(self.projects), [])

    def test_over_long_reply_does_not_crash_or_lose_the_reply(self):
        plan, session = self.desktop_plan()
        self.send_back(2)
        claimed = desktop_jobs.claim_job([self.chat(session)])
        desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
        desktop_jobs.save_reply(claimed['id'], 'z' * 40000)    # saveable (<= 40000) and registrable
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM plans WHERE revises = ?', (plan,)).fetchone()[0], 1)

    def test_cap_of_three_survives_daemon_restarts(self):
        plan, session = self.desktop_plan()
        current = plan
        os.environ['FAKE_REVIEW'] = 'Needs work.\nVERDICT: REVISE'
        for round_number in range(1, 4):
            self.tick(self.daemon(), 3)            # a new daemon every time, as after a restart
            self.assertEqual(self.row(current)['status'], 'needs-revision')
            self.bridge_deliver_and_reply(session, 'revision %d' % round_number)
            with planning_queue.database() as connection:
                current = connection.execute('SELECT id FROM plans WHERE revises = ?', (current,)).fetchone()['id']
        self.tick(self.daemon(), 3)
        self.tick(self.daemon(), 3)
        self.assertEqual(len(self.feedback_jobs()), 3)
        self.assertEqual(self.row(current)['review'].count('자동 수정 한도 도달'), 1)

    def test_two_projects_never_see_each_others_feedback_or_replies(self):
        a, session_a = self.desktop_plan('p', spec='spec for p')
        b, session_b = self.desktop_plan('q', spec='spec for q')
        self.send_back(2)
        claimed_a = desktop_jobs.claim_job([self.chat(session_a)])
        self.assertEqual(claimed_a['session_id'], session_a)
        self.assertIsNone(desktop_jobs.claim_job([self.chat(session_a)]))      # one in flight per chat
        desktop_jobs.finish_delivery(claimed_a['id'], 'sent', '')
        desktop_jobs.save_reply(claimed_a['id'], 'revised for p only')
        with planning_queue.database() as connection:
            rows = {r['project']: r['specification'] for r in connection.execute('SELECT project, specification FROM plans WHERE revises IS NOT NULL')}
        self.assertEqual(rows, {'p': 'revised for p only'})


if __name__ == '__main__':
    unittest.main()
