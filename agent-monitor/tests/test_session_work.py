"""What a session is working on: title, request, narration and recent steps, plus which project it belongs to."""
import json
import os
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import session_work  # noqa: E402


def iso(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat().replace('+00:00', 'Z')


class WorkCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='jev-work-', dir='/var/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve() / 'home'
        self.project = self.home / 'app_one'
        (self.project / 'sub').mkdir(parents=True)
        self.now = time.time()
        env = mock.patch.dict(os.environ, {'XDG_STATE_HOME': str(self.home / 'state')})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('CLAUDE_CONFIG_DIR', None)
        os.environ.pop('CODEX_HOME', None)

    def rec(self, kind, content=None, ago=10, cwd=None, **extra):
        record = {'type': kind, 'cwd': str(cwd or self.project), 'timestamp': iso(self.now - ago), **extra}
        if content is not None:
            record['message'] = {'role': kind, 'content': content}
        return record

    def tool(self, name, ago=5, cwd=None, **args):
        return self.rec('assistant', [{'type': 'tool_use', 'name': name, 'input': args}], ago, cwd)

    def write(self, records, folder=None, name='s1.jsonl'):
        path = self.home / '.claude' / 'projects' / (folder or session_work.encode_dir(str(self.project))) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('\n'.join(json.dumps(r) for r in records) + '\n')
        return path

    def sessions(self):
        found = server.snapshot(home=self.home, now=self.now, include_processes=False, include_usage=False)['sessions']
        return {s['id']: s for s in found}

    def test_title_request_note_and_steps(self):
        self.write([
            self.rec('user', '첫 요청', 500), self.rec('user', '로그인   화면\n고쳐줘', 90),
            {'type': 'ai-title', 'aiTitle': '로그인 화면 수정'}, {'type': 'last-prompt', 'lastPrompt': '로그인 화면 고쳐줘'},
            self.rec('assistant', [{'type': 'text', 'text': '원인을 찾고 있습니다.'}], 40),
            self.tool('Read', 30, file_path=str(self.project / 'src' / 'login.ts')),
            self.rec('user', [{'type': 'tool_result', 'content': 'x'}], 29),
            self.tool('Edit', 20, file_path=str(self.project / 'src' / 'login.ts')),
        ])
        work = self.sessions()['s1']['work']
        self.assertEqual(work['title'], '로그인 화면 고쳐줘')   # the early automatic title yields to what is being asked now
        self.assertEqual(work['request'], '로그인 화면 고쳐줘')
        self.assertEqual(work['note'], '원인을 찾고 있습니다.')
        self.assertAlmostEqual(work['since'], self.now - 90, delta=1)
        self.assertEqual([(s['kind'], s['target']) for s in work['steps']], [('read', 'login.ts'), ('edit', 'login.ts')])

    def test_note_and_steps_belong_to_the_current_request(self):
        self.write([self.rec('user', 'a', 90), self.rec('assistant', [{'type': 'text', 'text': '이전 설명'}], 80), self.tool('Read', 70, file_path='/x/old.py'),
                    self.rec('user', 'b', 10)])
        work = self.sessions()['s1']['work']
        self.assertEqual((work['request'], work['note'], work['steps']), ('b', '', []))

    def test_command_text_never_leaves_the_transcript(self):
        self.write([self.rec('user', 'deploy', 50), self.tool('Bash', command='curl -H "Bearer TOPSECRET"', description='Call the API'),
                    self.tool('Bash', command='export K=TOPSECRET'), self.tool('WebFetch', url='https://u:TOPSECRET@example.com/p?k=TOPSECRET')])
        session = self.sessions()['s1']
        self.assertNotIn('TOPSECRET', json.dumps(session))
        self.assertEqual([s['target'] for s in session['work']['steps']], ['Call the API', '', 'example.com'])

    def test_meta_commands_and_malformed_records_are_ignored(self):
        self.write([self.rec('user', '진짜 요청', 50), self.rec('user', 'skill body', 40, isMeta=True), self.rec('user', '<command-name>/x</command-name>', 30),
                    self.rec('assistant', [None, 5, {'type': 'tool_use'}, {'type': 'tool_use', 'name': 'Read', 'input': 'bad'}, {'type': 'text', 'text': 7}]),
                    {'type': 'ai-title'}, {'type': 'last-prompt'}, {'type': 'user', 'message': 'str'}])
        work = self.sessions()['s1']['work']
        self.assertEqual(work['request'], '진짜 요청')
        self.assertEqual([s['kind'] for s in work['steps']], ['read'])

    def test_request_outside_the_tail_falls_back_to_last_prompt(self):
        self.write([self.tool('Read', file_path='/x/a.py'), {'type': 'last-prompt', 'lastPrompt': '아주 긴 작업'}])
        self.assertEqual(self.sessions()['s1']['work']['request'], '아주 긴 작업')

    def test_long_text_is_clipped_and_steps_are_capped(self):
        self.write([self.rec('user', '가' * 5000, 90)] + [self.tool('Read', file_path=f'/x/{i}.py') for i in range(100)])
        work = self.sessions()['s1']['work']
        self.assertLessEqual(len(work['request']), session_work.TEXT_LIMIT)
        self.assertEqual(len(work['steps']), session_work.STEP_LIMIT)
        self.assertEqual(work['steps'][-1]['target'], '99.py')

    def test_jev_wrapper_shows_the_users_request(self):
        request = self.project / '.jev' / 'requests' / 'r-1.md'
        request.parent.mkdir(parents=True)
        request.write_text('결제 페이지를 고쳐줘\n')
        wrapper = '[JEV-WF] Call the Workflow tool exactly once with name "jev-fanout" and args {"requestFile":"%s"}. When'
        self.write([self.rec('user', wrapper % '.jev/requests/r-1.md', 50, cwd=self.project), {'type': 'ai-title', 'aiTitle': 'JEV-WF fanout workflow run'}])
        work = self.sessions()['s1']['work']
        self.assertEqual((work['title'], work['request']), ('결제 페이지를 고쳐줘', '결제 페이지를 고쳐줘'))   # not the wrapper's title
        (self.home / 'secret.md').write_text('PRIVATE')
        for bad in ('.jev/requests/../../../secret.md', '../secret.md', '/etc/passwd', '.jev/requests/none.md'):
            self.write([self.rec('user', wrapper % bad, 50)])
            self.assertNotIn('PRIVATE', json.dumps(self.sessions()['s1']), bad)
        (request.parent / 'link.md').symlink_to(self.home / 'secret.md')
        self.write([self.rec('user', wrapper % '.jev/requests/link.md', 50)])
        self.assertNotIn('PRIVATE', json.dumps(self.sessions()['s1']))

    def test_session_stays_with_its_project_after_cd(self):
        self.write([self.rec('user', 'a', 50), self.rec('user', 'b', 10, cwd=self.project / 'sub')])
        self.assertEqual(self.sessions()['s1']['project'], str(self.project))

    def test_unknown_folder_and_home_sessions_use_the_current_directory(self):
        self.write([self.rec('user', 'a', cwd=self.project)], folder='-somewhere-else')
        self.write([self.rec('user', 'a', cwd=self.project)], folder=session_work.encode_dir(str(self.home)), name='s2.jsonl')
        found = self.sessions()
        self.assertEqual({found['s1']['project'], found['s2']['project']}, {str(self.project)})

    def test_subagent_title_is_its_task_description(self):
        self.write([self.rec('user', 'a', 50)])
        child = self.write([self.rec('user', 'long prompt', 20)], name='s1/subagents/agent-1.jsonl')
        child.with_suffix('.meta.json').write_text(json.dumps({'agentType': 'jev-builder', 'description': '테스트 작성'}))
        session = self.sessions()['agent-1']
        self.assertEqual((session['parent'], session['project'], session['work']['title']), ('s1', str(self.project), '테스트 작성'))

    def test_codex_session(self):
        path = self.home / '.codex' / 'sessions' / 'c1.jsonl'
        path.parent.mkdir(parents=True)
        rows = [{'type': 'session_meta', 'payload': {'id': 'c1', 'cwd': str(self.project)}},
                {'type': 'event_msg', 'timestamp': iso(self.now - 30), 'payload': {'type': 'user_message', 'message': '검증해줘'}},
                {'type': 'event_msg', 'timestamp': iso(self.now - 20), 'payload': {'type': 'agent_message', 'message': '테스트를 돌립니다'}},
                {'type': 'response_item', 'timestamp': iso(self.now - 10), 'payload': {'type': 'function_call', 'name': 'shell', 'arguments': '{"command":"TOPSECRET"}'}}]
        path.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
        work = self.sessions()['c1']['work']
        self.assertEqual((work['request'], work['note'], [s['kind'] for s in work['steps']]), ('검증해줘', '테스트를 돌립니다', ['run']))
        self.assertNotIn('TOPSECRET', json.dumps(work))

    def history(self, records, **write):
        self.write(records, **write)
        return self.sessions()['s1']['work']['history']

    def say(self, ago):
        return self.rec('assistant', [{'type': 'text', 'text': 'ok'}], ago)

    def test_task_is_named_by_the_request_and_fits_sixteen_characters(self):
        self.write([self.rec('user', '결제 버튼 고쳐줘', 50), {'type': 'ai-title', 'aiTitle': '로그인 화면 수정'}])
        self.assertEqual(self.sessions()['s1']['work']['task'], '결제 버튼 고쳐줘')
        self.write([self.rec('user', '안녕!', 50), {'type': 'ai-title', 'aiTitle': 'Refactor the payment retry queue'}])
        self.assertEqual(self.sessions()['s1']['work']['task'], 'Refactor the…')   # nothing usable in the request: the title names it

    def test_a_title_the_user_chose_stays(self):
        self.write([self.rec('user', '결제 버튼 고쳐줘', 50), {'type': 'custom-title', 'customTitle': '내가 붙인 이름'}])
        self.assertEqual(self.sessions()['s1']['work']['title'], '내가 붙인 이름')

    def test_a_short_follow_up_keeps_the_topic_and_shows_both(self):
        self.write([self.rec('user', '안내 및 경고 메시지의 UI와 문구를 전반적으로 개선해 주세요', 300), self.say(250),
                    self.rec('user', '그리고 저런건 x칠 수 있어야지', 200), self.say(150),
                    self.rec('user', '[Image #28] 이런거 다 빼', 100), {'type': 'ai-title', 'aiTitle': '간트차트 기능 방향'}])
        work = self.sessions()['s1']['work']
        self.assertEqual(work['request'], '안내 및 경고 메시지의 UI와 문구를 전반적으로 개선해 주세요 → 이런거 다 빼')
        self.assertEqual(work['title'], '안내 및 경고 메시지의 UI와 문구를 전반적으로 개선해 주세요')
        self.assertEqual(work['task'], '안내 및 경고 메시지의…')
        self.write([self.rec('user', '안내 문구를 전부 짧게 줄이고 사용자가 해야 할 조치를 한 줄로 알려 주도록 바꿔 주세요', 200), self.rec('user', '[Image #3]', 100)])
        self.assertEqual(self.sessions()['s1']['work']['request'], '안내 문구를 전부 짧게 줄이고 사용자가 해야 할 조치를 한 줄로 알려 주도록 바꿔 주세요 → (첨부)')

    def test_a_short_request_after_a_broken_chain_is_named_by_itself(self):
        day = 3 * 86400
        self.write([self.rec('user', '안내 및 경고 메시지의 UI와 문구를 전반적으로 개선해 주세요', day), self.say(day - 50),
                    self.rec('user', '그리고 저런건 x칠 수 있어야지', 100), self.rec('user', '이런거 다 빼', 50)])
        work = self.sessions()['s1']['work']
        self.assertEqual((work['request'], work['title'], work['task']), ('이런거 다 빼', '이런거 다 빼', '이런거 다 빼'))

    def test_a_follow_up_inside_a_connected_chain_keeps_the_topic(self):
        t = session_work.IDLE_SECONDS - 60
        self.write([self.rec('user', '안내 및 경고 메시지의 UI와 문구를 전반적으로 개선해 주세요', 3 * t), self.rec('user', '그리고 저런건 x칠 수 있어야지', 2 * t),
                    self.rec('user', '이런거 다 빼', t)])
        self.assertEqual(self.sessions()['s1']['work']['request'], '안내 및 경고 메시지의 UI와 문구를 전반적으로 개선해 주세요 → 이런거 다 빼')

    def steps_of(self, *calls):
        self.write([self.rec('user', 'x', 50), *calls])
        session = self.sessions()['s1']
        return session, [(s['kind'], s['target']) for s in session['work']['steps']]

    def test_a_shell_step_without_description_is_labelled_by_its_program_only(self):
        session, steps = self.steps_of(self.tool('Bash', command='cd /x/secretdir && pytest -q tests'), self.tool('Bash', command='cat secret.txt'),
                                       self.tool('Bash', command='FOO=1 mytool --token ABC'), self.tool('Bash', command='npx tsc --noEmit'),
                                       self.tool('Bash', command='npm run build'), self.tool('Bash', command='python3 -m pytest x'),
                                       self.tool('Bash', command='git push origin main'), self.tool('Bash', command='pip install requests'))
        self.assertEqual(steps, [('run', '테스트 실행'), ('read', '파일 읽기 · secret.txt'), ('run', 'mytool'), ('run', '타입·린트 검사'), ('run', '빌드'),
                                 ('run', '테스트 실행'), ('run', 'git push'), ('run', '의존성 설치')])
        text = json.dumps(session)
        for hidden in ('secretdir', '/x', 'ABC', '--token', '-q', 'requests', 'origin'):
            self.assertNotIn(hidden, text)

    def test_a_todo_step_shows_the_todo_in_progress(self):
        todos = [{'content': 'a', 'status': 'completed'}, {'content': 'b', 'status': 'pending'},
                 {'content': 'c', 'activeForm': 'Doing c', 'status': 'in_progress'}]
        self.assertEqual(self.steps_of(self.tool('TodoWrite', todos=todos))[1], [('other', 'Doing c')])
        self.assertEqual(self.steps_of(self.tool('TodoWrite', todos=todos[:2]))[1], [('other', 'b')])
        self.assertEqual(self.steps_of(self.tool('TodoWrite', todos=[]))[1], [('other', '')])

    def test_a_pasted_block_tag_is_not_shown_in_the_request(self):
        self.write([self.say(50), {'type': 'last-prompt', 'lastPrompt': '<pasted_content id="2c3a">\n단순한 화면 압축이 아니라 사용자가 기능을 빠르게 탐색하도록 개선해 주세요\n</pasted_content>'}])
        self.assertEqual(self.sessions()['s1']['work']['request'], '단순한 화면 압축이 아니라 사용자가 기능을 빠르게 탐색하도록 개선해 주세요')

    def test_the_note_is_one_plain_sentence(self):
        self.write([self.rec('user', '고쳐줘', 50),
                    self.rec('assistant', [{'type': 'text', 'text': '**표 행의 배지를 뺐습니다.** 새로고침해 확인해 주세요.\n\n| 항목 | 값 |\n|---|---|\n| a | b |'}], 40)])
        self.assertEqual(self.sessions()['s1']['work']['note'], '표 행의 배지를 뺐습니다.')
        self.assertEqual(session_work.first_sentence('| a | b |\n|---|---|\n## 제목\n본문입니다. 둘째 문장.'), '제목')

    def test_a_shell_step_is_read_edit_or_run_by_the_verb_of_its_description(self):
        self.write([self.rec('user', 'x', 50), self.tool('Bash', command='cat a', description='Read the notice components'),
                    self.tool('Bash', command='sed -i a', description='Rewrite notices with one shared layout'),
                    self.tool('Bash', command='npm test', description='Run notice tests and build'), self.tool('Bash', command='mytool')])
        steps = self.sessions()['s1']['work']['steps']
        self.assertEqual([(s['kind'], s['target']) for s in steps],
                         [('read', 'Read the notice components'), ('edit', 'Rewrite notices with one shared layout'), ('run', 'Run notice tests and build'), ('run', 'mytool')])

    def test_task_name_from_the_request(self):
        for request, expected in (
                ('안녕하세요, 로그인 화면 고쳐줘. 그리고 테스트도', '로그인 화면 고쳐줘'),
                ('## **결제 오류** 수정\n- 자세한 내용', '결제 오류 수정'),
                ('https://example.com/a/b\n/home/u/app/src/main.py 빌드 고쳐', '빌드 고쳐'),
                ('hey, can you fix the `src/app/login.ts` crash', 'fix the crash'),
                ('```\nsecret = 1\n```\n[배포](https://x.io/p) 확인', '배포 확인'),
                ('로그인/회원가입 점검', '로그인/회원가입 점검'),
                ('음성 인식 추가', '음성 인식 추가'),
                ('안녕!', ''),
                ('가' * 40, '가' * 15 + '…'),
        ):
            task = session_work.task_name(request)
            self.assertEqual(task, expected, request)
            self.assertLessEqual(len(task), 16)

    def test_history_stretches_split_on_requests_and_idle_gaps(self):
        found = self.history([
            self.rec('user', '로그인 고쳐', 4000), self.say(3900),
            self.rec('user', '결제 고쳐', 3800), self.say(3700),
            self.say(3000),
            self.rec('user', '배포 해줘', 100), self.say(50),
            {'type': 'ai-title', 'aiTitle': '세션 제목'},
        ])
        self.assertEqual([h['task'] for h in found], ['로그인 고쳐', '결제 고쳐', '결제 고쳐', '배포 해줘'])   # the open stretch is named by its request, not by the early title
        self.assertEqual([(round(self.now - h['from']), round(self.now - h['to'])) for h in found],
                         [(4000, 3900), (3800, 3700), (3000, 3000), (100, 50)])
        self.assertEqual(sorted(found[0]), ['from', 'task', 'to'])

    def test_history_merges_the_same_task_within_ten_minutes(self):
        found = self.history([self.rec('user', '빌드 고쳐', 900), self.say(800), self.rec('user', '빌드 고쳐', 400), self.say(300)])
        self.assertEqual([(round(self.now - h['from']), round(self.now - h['to'])) for h in found], [(900, 300)])

    def test_history_covers_three_hours_and_at_most_24_entries(self):
        hours = 3 * 3600
        found = self.history([self.rec('user', '옛날 일', hours + 2000), self.say(hours + 1900),
                              self.rec('user', '걸친 일', hours + 100), self.say(hours - 100)])
        self.assertEqual([h['task'] for h in found], ['걸친 일'])
        self.assertTrue(self.now - hours <= found[0]['from'] <= self.now - hours + 60)
        found = self.history([self.rec('user', f'작업 {i}', 3000 - i * 60) for i in range(40)])
        self.assertEqual((len(found), found[-1]['task']), (24, '작업 39'))

    def test_history_without_a_known_prompt_uses_the_title(self):
        records = [self.say(5000), self.say(4900), self.rec('user', '새 요청', 100)]
        self.assertEqual([h['task'] for h in self.history(records)], ['', '새 요청'])
        found = self.history(records + [{'type': 'ai-title', 'aiTitle': '전체 제목'}])
        self.assertEqual([h['task'] for h in found], ['전체 제목', '새 요청'])
        found = self.history([self.say(50), {'type': 'last-prompt', 'lastPrompt': '긴 작업'}])
        self.assertEqual([h['task'] for h in found], ['긴 작업'])

    def test_tool_results_sidechains_and_summaries_are_not_requests(self):
        self.write([
            self.rec('user', '진짜 요청', 100),
            self.rec('user', [{'type': 'tool_result', 'content': 'x'}, {'type': 'text', 'text': 'TOOLOUT'}], 90),
            self.rec('user', 'SIDE', 80, isSidechain=True),
            self.rec('user', 'SUMMARY', 70, isCompactSummary=True),
        ])
        work = self.sessions()['s1']['work']
        self.assertEqual((work['request'], work['task'], [h['task'] for h in work['history']]), ('진짜 요청', '진짜 요청', ['진짜 요청']))

    def test_subagent_prompt_names_no_task(self):
        self.write([self.rec('user', 'a', 50)])
        child = self.write([self.rec('user', 'LEADPROMPT', 20, isSidechain=True)], name='s1/subagents/agent-1.jsonl')
        work = self.sessions()['agent-1']['work']
        self.assertEqual((work['task'], [h['task'] for h in work['history']], work['request']), ('', [''], 'LEADPROMPT'))
        child.with_suffix('.meta.json').write_text(json.dumps({'description': '테스트 작성'}))
        work = self.sessions()['agent-1']['work']
        self.assertEqual((work['task'], [h['task'] for h in work['history']]), ('테스트 작성', ['테스트 작성']))

    def test_absolute_request_file(self):
        def request(folder, text, name='r-1.md'):
            path = folder / '.jev' / 'requests' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            return path

        def shown(path):
            wrapper = '[JEV-WF] Call the Workflow tool exactly once with name "jev-fanout" and args %s. When'
            self.write([self.rec('user', wrapper % json.dumps({'requestFile': str(path)}, separators=(',', ':')), 50)])
            work = self.sessions()['s1']['work']
            self.assertNotIn('PRIVATE', json.dumps(work), str(path))
            return work['request'], work['task'], [h['task'] for h in work['history']]

        inside = request(self.project, '결제 고쳐')
        self.assertEqual(shown(inside), ('결제 고쳐', '결제 고쳐', ['결제 고쳐']))
        self.assertEqual(shown(request(self.project / 'sub', '하위 요청'))[0], '하위 요청')
        self.assertEqual(shown(request(self.project / '한글 "폴더"', '이름 요청'))[0], '이름 요청')

        outside = request(self.home / 'other', 'PRIVATE')
        stray = self.project / 'notes.md'
        stray.write_text('PRIVATE')
        (inside.parent / 'out.md').symlink_to(outside)
        (inside.parent / 'stray.md').symlink_to(stray)
        (self.project / 'linked').mkdir()
        (self.project / 'linked' / '.jev').symlink_to(self.home / 'other' / '.jev')
        for bad in (outside, stray, inside.parent / 'out.md', inside.parent / 'stray.md',
                    self.project / 'linked' / '.jev' / 'requests' / 'r-1.md',
                    f'{self.project}/../other/.jev/requests/r-1.md', inside.parent / 'none.md'):
            self.assertEqual(shown(bad)[0], '', str(bad))

    def test_cached_session_still_loses_old_stretches(self):
        path = self.write([self.rec('user', '첫 일', 7200), {'type': 'system', 'subtype': 'turn_duration'}])
        os.utime(path, (self.now - 7200, self.now - 7200))
        server._session_cache.clear()

        def at(now):
            with mock.patch.object(server.time, 'time', return_value=now):
                found = server.snapshot(home=self.home, include_processes=False, include_usage=False)['sessions']
            return [h['task'] for h in found[0]['work']['history']]

        self.assertEqual(at(self.now), ['첫 일'])
        with mock.patch.object(server, 'claude_session', side_effect=AssertionError('re-parsed')):
            self.assertEqual(at(self.now + 2 * 3600), [])
        self.assertEqual(at(self.now), ['첫 일'])

    def test_codex_history(self):
        path = self.home / '.codex' / 'sessions' / 'c1.jsonl'
        path.parent.mkdir(parents=True)
        rows = [{'type': 'session_meta', 'payload': {'id': 'c1', 'cwd': str(self.project)}},
                {'type': 'event_msg', 'timestamp': iso(self.now - 2000), 'payload': {'type': 'user_message', 'message': '검증해줘'}},
                {'type': 'response_item', 'timestamp': iso(self.now - 1900), 'payload': {'type': 'function_call', 'name': 'shell'}}]
        path.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
        work = self.sessions()['c1']['work']
        self.assertEqual((work['task'], [h['task'] for h in work['history']]), ('검증해줘', ['검증해줘']))

    def test_work_is_only_served_on_loopback(self):
        self.write([self.rec('user', '비공개 요청', 50)])
        for host, visible in (('127.0.0.1', True), ('0.0.0.0', False), ('192.168.0.5', False)):
            fake = types.SimpleNamespace(server_address=(host, 1))
            with mock.patch.object(server.Path, 'home', return_value=self.home):
                body = server.cached_status(fake)['body'].decode()
            self.assertEqual('비공개 요청' in body, visible, host)
            for key in ('"work"', '"history"', '"task"'):
                self.assertEqual(key in body, visible, f'{host} {key}')

    def test_history_is_ordered_and_never_in_the_future(self):
        self.write([self.rec('user', '둘째 작업', 1000), self.rec('user', '첫 작업', 4000), self.rec('user', '미래 작업', -7200)])
        history = self.sessions()['s1']['work']['history']
        self.assertEqual([h['task'] for h in history], ['첫 작업', '둘째 작업'])
        self.assertTrue(all(h['from'] <= h['to'] <= self.now for h in history))

    def test_codex_message_as_a_block_list(self):
        work = session_work.Work()
        work.codex({'type': 'event_msg', 'timestamp': iso(self.now), 'payload': {'type': 'user_message', 'message': [{'type': 'text', 'text': '로그인 고치기'}]}})
        self.assertEqual(work.result(str(self.project))['request'], '로그인 고치기')

    def test_workflow_journal_is_not_a_session(self):
        self.write([self.rec('user', '작업', 20)])
        self.write([{'type': 'x'}], name='s1/subagents/workflows/wf_1/journal.jsonl')
        self.assertEqual(set(self.sessions()), {'s1'})

    def test_workflow_worker_is_a_child_of_its_lead(self):
        self.write([self.rec('user', '작업', 20)])
        deep = self.project / 'sub' / 'deeper'
        deep.mkdir()
        self.write([self.rec('user', '워커', 10, cwd=deep)], name='s1/subagents/workflows/wf_1/agent-x.jsonl')
        worker = self.sessions()['agent-x']
        self.assertEqual((worker['parent'], worker['project']), ('s1', str(self.project)))

    def test_tool_results_files_are_not_project_files(self):
        self.assertEqual(session_work.step_target('Read', {'file_path': '/x/tool-results/abc.txt'}), '이전 도구 결과')
        self.assertEqual(session_work.step_target('Read', {'file_path': '/x/src/app.py'}), 'app.py')

    def test_bash_file_names_and_git_subcommand_only(self):
        label = session_work.command_label
        self.assertEqual(label('cd /x && cat src/a.py'), '파일 읽기 · a.py')
        out = label('sed -n 1,20p ../b.test.ts c.md --token=ABC123')
        self.assertEqual(out, '파일 읽기 · b.test.ts, c.md')
        self.assertEqual(label('wc -l a.py b.py c.py'), 'wc · a.py, b.py')
        for cmd in ('cat secret', 'cat -n', 'cat "$F"', 'cat *.py', 'cat k=v.py', 'cat file.toolongext1', 'grep foo'):
            self.assertEqual(label(cmd), '파일 읽기', cmd)
        self.assertEqual(label('git diff --stat HEAD~1 --token=ABC123'), 'git diff')
        self.assertEqual(label('git frobnicate ABC123'), 'git')
        self.assertEqual(label('git -c x=ABC123 status'), 'git')
        self.assertEqual(label('git'), 'git')
        for text in (label('cat a.py --token=ABC123'), label('git push ABC123'), label('cat /tmp/ABC123/x.py')):
            self.assertNotIn('ABC123', text)
        self.assertNotIn('/', label('cat /tmp/ABC123/x.py'))

    def test_skill_step_keeps_only_the_name_after_the_prefix(self):
        self.assertEqual(session_work.step_target('Skill', {'skill': 'superpowers:test-driven-development'}), 'test-driven-development')
        self.assertEqual(session_work.step_target('Skill', {'skill': 'plain'}), 'plain')

    def test_shallow_config_folder(self):
        path = self.write([self.rec('user', '로그인 고치기', 50)])
        root = path.parent.parent.parent
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(root)
        found = server.claude_session(path.relative_to(root), self.now, self.now)
        self.assertEqual(found['project'], str(self.project))

    def test_wrapper_with_spaces_in_its_json(self):
        folder = self.project / '.jev' / 'requests'
        folder.mkdir(parents=True)
        (folder / 'r-9.md').write_text('결제 고치기')
        text = '[JEV-WF] Call it with args {"requestFile": "%s"}.' % (folder / 'r-9.md')
        self.assertEqual(session_work.Work().words(str(self.project), text), '결제 고치기')
    def test_one_odd_transcript_does_not_break_the_status(self):
        self.write([self.rec('user', '정상 작업', 50)])
        self.write([self.rec('user', '잘린 이모지 \ud83d', 50)], name='s2.jsonl')
        self.write([{'type': 'assistant', 'message': ['x'], 'cwd': str(self.project)}], name='s3.jsonl')
        with mock.patch.object(server.Path, 'home', return_value=self.home):
            body = server.cached_status(types.SimpleNamespace(server_address=('127.0.0.1', 1)))['body'].decode()
        self.assertIn('정상 작업', body)
        self.assertIn('잘린 이모지', body)

    def test_an_old_record_written_late_does_not_bridge_a_pause(self):
        self.write([self.rec('user', '새 작업', 100), self.tool('Read', 3000, file_path='a.ts')])
        spans = [(round(self.now - h['from']), round(self.now - h['to'])) for h in self.sessions()['s1']['work']['history']]
        self.assertEqual(spans, [(3000, 3000), (100, 100)])

    def test_codex_wrapper_resolves_from_the_launch_folder(self):
        folder = self.project / '.jev' / 'requests'
        folder.mkdir(parents=True)
        (folder / 'r-7.md').write_text('배포 고치기')
        path = self.home / '.codex' / 'sessions' / 'c2.jsonl'
        path.parent.mkdir(parents=True)
        text = '[JEV-WF] args {"requestFile" : "%s"}.' % (folder / 'r-7.md')
        rows = [{'type': 'session_meta', 'payload': {'id': 'c2', 'cwd': str(self.project)}},
                {'type': 'event_msg', 'timestamp': iso(self.now - 50), 'payload': {'type': 'user_message', 'message': text}},
                {'type': 'turn_context', 'payload': {'cwd': str(self.project / 'sub')}}]
        path.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
        self.assertEqual(self.sessions()['c2']['work']['request'], '배포 고치기')

    def test_history_reaches_past_the_tail_and_reads_only_what_was_added(self):
        filler = [self.rec('user', [{'type': 'tool_result', 'content': 'x' * 100_000}], 9000 - i * 200) for i in range(40)]
        path = self.write([self.rec('user', '긴 작업', 9000), *filler, self.tool('Edit', 60, file_path='a.ts')])
        self.assertGreater(path.stat().st_size, server.TAIL_BYTES)
        work = self.sessions()['s1']['work']
        self.assertEqual((work['request'], work['task']), ('긴 작업', '긴 작업'))
        self.assertAlmostEqual(work['history'][0]['from'], self.now - 9000, delta=1)
        size = path.stat().st_size
        with path.open('a') as stream:
            stream.write(json.dumps(self.rec('user', '다음 작업', 30)) + '\n' + '{"type": "user", "mess')   # a line still being written
        with mock.patch.object(session_work.Work, 'claude', autospec=True, side_effect=session_work.Work.claude) as fed:
            self.assertEqual(self.sessions()['s1']['work']['request'], '다음 작업')
        self.assertEqual(fed.call_count, 1)
        self.assertGreater(path.stat().st_size, size)

    def test_a_rewritten_transcript_is_read_again(self):
        self.write([self.rec('user', '옛 작업', 90)])
        self.assertEqual(self.sessions()['s1']['work']['request'], '옛 작업')
        self.write([self.rec('user', '바뀐 작업', 80), self.tool('Read', 70, file_path='b.ts'), self.tool('Read', 60, file_path='c.ts')])
        work = self.sessions()['s1']['work']
        self.assertEqual((work['request'], [h['task'] for h in work['history']]), ('바뀐 작업', ['바뀐 작업']))

    ODD = (None, 7, 1.5, True, [], ['x'], {}, {'a': 1})   # what a damaged record may hold where text belongs

    def full_snapshot(self):
        """The whole status, usage included, as the browser must be able to parse it."""
        def refuse(value):
            raise AssertionError(f'not valid JSON for a browser: {value}')
        server._usage_files.clear()
        result = server.snapshot(home=self.home, now=self.now, include_processes=False)
        server.stable_digest(result)
        return json.loads(json.dumps(result, ensure_ascii=False).encode(errors='replace'), parse_constant=refuse)

    def test_damaged_claude_records_keep_the_session_and_the_status(self):
        usage = {'input_tokens': 5, 'output_tokens': 2}
        good = [self.rec('user', '로그인 고쳐줘', 60),
                {**self.rec('assistant', ago=50), 'message': {'id': 'm1', 'model': 'claude-x', 'content': [], 'usage': usage}}]
        for odd in self.ODD:
            with self.subTest(odd=odd):
                bad = [{**self.rec('assistant', ago=20), 'cwd': odd}, {**self.rec('assistant', ago=20), 'message': odd},
                       {**self.rec('assistant', ago=20), 'timestamp': odd}, {**self.rec('user', '', 20), 'type': odd},
                       {**self.rec('assistant', ago=20), 'requestId': odd, 'message': {'id': odd, 'model': odd, 'content': odd, 'usage': odd}},
                       {**self.rec('assistant', ago=20), 'uuid': odd, 'message': {'id': odd, 'model': odd, 'usage': {'input_tokens': odd}}}]
                for records in (good + bad, bad + good):
                    self.write(records)
                    result = self.full_snapshot()
                    session = next(s for s in result['sessions'] if s['id'] == 's1')
                    self.assertEqual((session['project'], session['model'], session['work']['request']),
                                     (str(self.project), 'claude-x', '로그인 고쳐줘'))
                    self.assertGreaterEqual(result['usage']['last5h']['total']['in'], 5)

    def test_damaged_codex_records_keep_the_session_and_the_status(self):
        folder = self.home / '.codex' / 'sessions'
        folder.mkdir(parents=True)
        for odd in self.ODD:
            with self.subTest(odd=odd):
                start = {'type': 'session_meta', 'payload': {'id': odd, 'cwd': str(self.project), 'source': {'subagent': {'thread_spawn': {
                    'agent_role': odd, 'agent_nickname': odd, 'parent_thread_id': odd}}}}}
                started = {'type': 'event_msg', 'timestamp': iso(self.now - 30), 'payload': {'type': 'task_started'}}
                bad = [{'type': kind, 'timestamp': odd, 'payload': odd} for kind in ('turn_context', 'event_msg', 'response_item')]
                bad.append({'type': 'turn_context', 'payload': {'cwd': odd, 'model': odd}})
                (folder / 'c1.jsonl').write_text('\n'.join(map(json.dumps, [start, started, *bad])) + '\n')
                (folder / 'c2.jsonl').write_text(json.dumps({'type': 'session_meta', 'payload': odd}) + '\n')
                found = {s['id']: s for s in self.full_snapshot()['sessions']}
                self.assertEqual((found['c1']['project'], found['c1']['status'], found['c1']['name'], found['c1']['parent']),
                                 (str(self.project), 'running', 'Codex', None))
                self.assertIn('c2', found)

    def test_damaged_router_events_and_agent_meta(self):
        self.write([self.rec('user', '요청', 60)])
        child = self.home / '.claude' / 'projects' / session_work.encode_dir(str(self.project)) / 's1' / 'subagents' / 'agent-a.jsonl'
        child.parent.mkdir(parents=True)
        child.write_text(json.dumps(self.rec('user', '맡긴 일', 30)) + '\n')
        log = self.home / '.claude' / 'jev-router' / 'events.jsonl'
        log.parent.mkdir(parents=True)
        for odd in (*self.ODD, float('inf'), float('nan')):
            with self.subTest(odd=odd):
                child.with_suffix('.meta.json').write_text(json.dumps({'agentType': odd, 'model': odd, 'description': odd}))
                route = {'event': 'route', 'timestamp': iso(self.now - 5), 'sessionId': 's1'}
                keys = ('source', 'stage', 'selectedAgent', 'model', 'codexMode', 'latencyMs', 'failure', 'inputTokens', 'mcpServers')
                log.write_text('\n'.join(map(json.dumps, [{**route, 'sessionId': odd}, {**route, 'event': odd}, {**route, **dict.fromkeys(keys, odd)},
                                                          {**route, 'selectedAgent': 'jev-builder', 'latencyMs': 12}])) + '\n')
                result = self.full_snapshot()
                self.assertEqual({s['id']: s['name'] for s in result['sessions']}, {'s1': 'Claude Code', 'agent-a': 'Claude Code'})
                self.assertEqual((result['events'][-1]['agent'], result['events'][-1]['latencyMs']), ('jev-builder', 12))

    def test_extreme_values_do_not_break_the_status(self):
        path = self.write([self.rec('user', '요청', 60)])
        extreme = [{**self.rec('assistant', ago=20), 'message': {'id': 'm', 'model': 'claude-opus-5-6', 'usage': {'input_tokens': 10 ** 400}}},
                   {**self.rec('assistant', ago=20), 'timestamp': '0001-01-01T00:00:00+14:00'},
                   {**self.rec('assistant', ago=20), 'timestamp': '9999-12-31T23:59:59-14:00'}]
        with path.open('a') as stream:
            stream.write('[' * 200000 + '\n' + '\n'.join(map(json.dumps, extreme)) + '\n')
        self.assertEqual([s['work']['request'] for s in self.full_snapshot()['sessions']], ['요청'])

    def child_work(self, description, request=None, target=None):
        work = session_work.Work(description, child=True)
        work.claude(self.rec('user', request or '일을 해라', 30))
        if target:
            work.claude(self.tool('Read', 5, file_path='/x/src/' + target))
        return work

    def test_heading_names_a_pasted_document(self):
        doc = '\n# JEV 실행 구조 개편안\n\n기존 JEV의 리드 사후 검토가 약하다. 이어서 길게 쓴 문서 본문.'
        work = session_work.Work()
        work.claude(self.rec('user', doc, 30))
        result = work.result(str(self.project))
        self.assertEqual(result['task'], 'JEV 실행 구조 개편안')
        self.assertEqual(result['title'], 'JEV 실행 구조 개편안')
        self.assertEqual(result['request'], 'JEV 실행 구조 개편안')

    def test_request_without_heading_is_unchanged(self):
        work = session_work.Work()
        work.claude(self.rec('user', '로그인 화면 고쳐줘\n# 뒤쪽 제목', 30))
        result = work.result(str(self.project))
        self.assertEqual((result['task'], result['title']), ('로그인 화면 고쳐줘', '로그인 화면 고쳐줘 뒤쪽 제목'))

    def test_running_worker_title_shows_its_step(self):
        work = self.child_work('로그인 점검', target='login.ts')
        live = work.result(str(self.project), live=True)
        self.assertEqual((live['title'], live['task']), ('로그인 점검 · login.ts', '로그인 점검'))
        self.assertEqual(work.result(str(self.project))['title'], '로그인 점검')
        self.assertEqual(self.child_work('로그인 점검').result(str(self.project), live=True)['title'], '로그인 점검')

    def test_server_passes_live_for_running_sessions(self):
        with mock.patch.object(session_work.Work, 'result', autospec=True, return_value={}) as result:
            work = self.child_work('x')
            work.result('p', live=True)
        self.assertTrue(result.call_args.kwargs['live'])
        self.assertIn("live=(status == 'running')", Path(server.__file__).read_text())

    def test_plan_worker_gets_a_readable_name(self):
        result = self.child_work('plan').result(str(self.project))
        self.assertEqual((result['task'], result['title']), ('작업 분해 계획', '작업 분해 계획'))

    def test_worker_request_skips_boilerplate(self):
        request = ('Skill: superpowers:test-driven-development\nSkill: ponytail:ponytail\n'
                   '[Workflow harness — user request] 하니스가 요청을 그대로 전달한다.\n둘째 줄도 같은 문단.\n\n'
                   '로그인 버그를 고쳐라. 그 다음 테스트를 돌려라.')
        self.assertEqual(self.child_work('w', request).result(str(self.project))['request'], '로그인 버그를 고쳐라. 그 다음 테스트를 돌려라.')


if __name__ == '__main__':
    unittest.main()