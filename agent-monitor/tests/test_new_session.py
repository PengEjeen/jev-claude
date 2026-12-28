"""새 채팅: the project gets a new primary conversation and the old one moves to the archive."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import desktop_jobs
import server


class NewSession(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        old = os.environ.get('XDG_STATE_HOME')
        os.environ['XDG_STATE_HOME'] = home.name
        self.addCleanup(lambda: os.environ.pop('XDG_STATE_HOME') if old is None else os.environ.__setitem__('XDG_STATE_HOME', old))
        self.projects = {'p': home.name}
        self.first = desktop_jobs.create_session('p', 'p')

    def act(self, action='new_session', **data):
        fake = SimpleNamespace(server=SimpleNamespace(control_projects=self.projects))
        return server.MonitorHandler.control_action(fake, {'action': action, **data})

    def sessions(self):
        return {s['id']: s for s in desktop_jobs.project_sessions(self.projects)}

    def test_new_chat_becomes_primary_and_the_old_one_is_kept(self):
        job = desktop_jobs.create_job(self.first, 'hello', self.projects)
        new = self.act(project='p', title='p')['session']
        found = self.sessions()
        self.assertNotEqual(new, self.first)
        self.assertTrue(found[new]['is_primary'])
        self.assertFalse(found[self.first]['is_primary'])
        self.assertNotEqual(found[new]['chat'], found[self.first]['chat'])
        self.assertRegex(found[new]['chat'], r'^JEV-[a-f0-9]{12}$')
        # the message that never left is not shown as waiting for ever, and is not sent to either chat
        self.assertEqual([(j['id'], j['status']) for j in desktop_jobs.jobs()], [(job, 'failed')])
        self.assertIsNone(desktop_jobs.claim_job([found[self.first]['chat'], found[new]['chat']]))
        later = desktop_jobs.create_job(new, 'again', self.projects)
        self.assertEqual(desktop_jobs.claim_job([found[new]['chat']])['id'], later)

    def test_an_unused_chat_is_reused(self):
        self.assertEqual(self.act(project='p', title='p')['session'], self.first)
        self.assertEqual(len(self.sessions()), 1)

    def test_refused_while_a_message_is_being_sent(self):
        desktop_jobs.create_job(self.first, 'hello', self.projects)
        self.assertTrue(desktop_jobs.claim_job([self.sessions()[self.first]['chat']]))
        with self.assertRaises(ValueError):
            self.act(project='p', title='p')
        self.assertTrue(self.sessions()[self.first]['is_primary'])

    def test_a_copied_message_counts_as_sent_and_takes_an_answer(self):
        job = desktop_jobs.create_job(self.first, 'hello', self.projects)
        self.act('copied', job=job)
        self.assertEqual(desktop_jobs.jobs()[0]['status'], 'sent')
        self.assertIsNone(desktop_jobs.claim_job([self.sessions()[self.first]['chat']]))
        desktop_jobs.save_reply(job, 'answer')
        self.assertEqual(desktop_jobs.jobs()[0]['reply'], 'answer')
        with self.assertRaises(ValueError):
            self.act('copied', job=job)

    def test_bad_project_or_title(self):
        for data in ({'project': 'x', 'title': 'p'}, {'project': 'p', 'title': ' '}, {'project': 'p', 'title': 'a' * 141}):
            with self.assertRaises(ValueError):
                self.act(**data)


class HiddenBridge(NewSession):
    """The bridge on the hidden desktop: it may start the chat of a new conversation, once."""

    def setUp(self):
        super().setUp()
        self.server = SimpleNamespace(control_projects=self.projects, inbox=Path(self.projects['p'], 'inbox'), active_chat='', visible_chats=[],
                                      bridge_issue='offline', bridge_seen=0, bridge_saved=0, bridge_hidden=False, bridge_can_create=False, tickets={})
        self.label = self.sessions()[self.first]['chat']

    def act(self, action='new_session', **data):
        return server.MonitorHandler.control_action(SimpleNamespace(server=self.server), {'action': action, **data})

    def next(self, chat='', available='', visible='', issue='chat-unidentified', hidden='yes', new_chat='ready'):
        return self.act('next', chat=chat, available=available, visible=visible or available, issue=issue, hidden=hidden, new_chat=new_chat)

    def status(self, job):
        return {j['id']: j['status'] for j in desktop_jobs.jobs()}[job]

    def test_first_message_starts_a_chat_and_later_ones_go_to_it(self):
        job = desktop_jobs.create_job(self.first, 'say "hi"', self.projects)
        offered = self.next()['job']
        self.assertEqual({key: offered[key] for key in ('id', 'prompt', 'chat', 'session_id', 'has_attachments', 'new_chat')},
                         {'id': job, 'prompt': 'say "hi"', 'chat': self.label, 'session_id': self.first, 'has_attachments': 0, 'new_chat': True})
        self.act('delivery', job=job, outcome='sent', detail='')
        later = desktop_jobs.create_job(self.first, 'more', self.projects)
        self.assertIsNone(self.next()['job'])   # not connected yet: never a second chat
        found = self.next(chat=self.label, available=self.label)
        self.assertEqual((found['job']['id'], 'new_chat' in found['job']), (later, False))
        self.assertEqual(found['pendingReplies'], [{'id': job, 'chat': self.label, 'prompt': 'say "hi"'}])
        self.act('capture_reply', job=job, reply='hello')
        self.assertEqual(desktop_jobs.jobs()[0]['reply'], 'hello')

    def test_only_a_hidden_bridge_that_can_create_is_offered_it(self):
        desktop_jobs.create_job(self.first, 'hi', self.projects)
        self.assertIsNone(self.next(hidden='')['job'])
        self.assertIsNone(self.next(new_chat='')['job'])
        self.assertIsNone(self.act('next', chat='', available='', visible='', issue='')['job'])
        self.assertNotIn('new_chat', self.next(available=self.label)['job'])   # already in the app: no new chat

    def test_never_a_second_chat_after_an_uncertain_or_lost_send(self):
        job = desktop_jobs.create_job(self.first, 'hi', self.projects)
        self.assertTrue(self.next()['job']['new_chat'])
        self.assertIsNone(self.next()['job'])   # still sending
        self.act('delivery', job=job, outcome='uncertain', detail='')
        desktop_jobs.create_job(self.first, 'more', self.projects)
        self.assertIsNone(self.next()['job'])
        with self.assertRaises(ValueError):
            self.act('retry', job=job)
        for outcome in ('failed', 'waiting', 'uncertain'):
            with self.assertRaises(ValueError):
                self.act('delivery', job=job, outcome=outcome, detail='')
        self.act('delivery', job=job, outcome='sent', detail='found')   # the bridge found it in the chat it made
        self.assertEqual(self.status(job), 'sent')
        self.assertIsNone(self.next()['job'])

    def test_a_message_that_was_never_sent_may_try_again(self):
        job = desktop_jobs.create_job(self.first, 'hi', self.projects)
        self.next()
        self.act('delivery', job=job, outcome='failed', detail='')
        self.assertIsNone(self.next()['job'])   # only when the user asks
        self.act('retry', job=job)
        self.assertTrue(self.next()['job']['new_chat'])

    def test_a_copied_conversation_does_not_get_a_chat_of_its_own(self):
        self.act('copied', job=desktop_jobs.create_job(self.first, 'by hand', self.projects))
        desktop_jobs.create_job(self.first, 'more', self.projects)
        self.assertIsNone(self.next()['job'])

    def test_messages_for_another_chat_than_the_open_one(self):
        self.projects['q'] = self.projects['p']
        other = desktop_jobs.create_session('q', 'q')
        label = self.sessions()[other]['chat']
        job = desktop_jobs.create_job(other, 'hi', self.projects)
        both = f'{self.label},{label}'
        self.assertIsNone(self.next(chat=self.label, available=both, hidden='', new_chat='')['job'])   # the user's app is not switched
        self.assertEqual(self.next(chat=self.label, available=both)['job']['id'], job)
        self.act('delivery', job=job, outcome='sent', detail='')
        self.assertEqual([p['chat'] for p in self.next(chat=self.label, available=both)['pendingReplies']], [label])

    def test_state_tells_the_page_it_is_hidden_and_stays_online_while_sending(self):
        self.next()
        state = self.act('state')
        self.assertEqual((state['bridgeOnline'], state['bridgeHidden'], state['bridgeCanCreate']), (True, True, True))
        desktop_jobs.create_job(self.first, 'hi', self.projects)
        self.next()
        self.server.bridge_seen -= 40
        self.assertTrue(self.act('state')['bridgeOnline'])
        self.server.bridge_seen -= 40
        state = self.act('state')
        self.assertEqual((state['bridgeOnline'], state['bridgeHidden'], state['bridgeCanCreate']), (False, False, False))

    def test_the_user_cannot_be_asked_to_open_a_chat_in_a_hidden_app(self):
        job = desktop_jobs.create_job(self.first, 'hi', self.projects)
        self.next(visible=self.label, issue='visible-unconfirmed', new_chat='')
        with self.assertRaises(ValueError):
            self.act('send_current', job=job)

    def test_dashboard_ticket_works_once_and_keeps_the_key_out_of_the_page(self):
        key = 'k' * 40
        with server.MonitorServer(('127.0.0.1', 0), server.MonitorHandler) as http:
            vars(http).update(vars(self.server), control_token=key)
            threading.Thread(target=http.serve_forever, daemon=True).start()
            self.addCleanup(http.shutdown)
            base = f'http://127.0.0.1:{http.server_port}'

            def get(path, **headers):
                try:
                    with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers)) as response:
                        return response.status, response.read().decode()
                except urllib.error.HTTPError as error:
                    return error.code, ''

            request = urllib.request.Request(base + '/api/control', json.dumps({'action': 'ticket'}).encode(), {'X-JEV-Control': key})
            with urllib.request.urlopen(request) as response:
                ticket = json.load(response)['ticket']
            status, page = get('/open/' + ticket)
            self.assertEqual((status, key in page, f'/open/{ticket}.js' in page), (200, False, True))
            self.assertEqual(get(f'/open/{ticket}.js', **{'Sec-Fetch-Site': 'cross-site'})[0], 404)
            self.assertIn(key, get(f'/open/{ticket}.js')[1])
            self.assertEqual((get(f'/open/{ticket}.js')[0], get('/open/' + ticket)[0], get('/open/' + 'x' * 32)[0]), (404, 404, 404))
            http.tickets['o' * 32] = time.monotonic() - 1
            self.assertEqual(get('/open/' + 'o' * 32 + '.js')[0], 404)
            http.shutdown()


if __name__ == '__main__':
    unittest.main()
