#!/usr/bin/env python3
"""Seed a fake HOME for the dashboard UI smoke test. Stdlib only; never touches the real HOME.

usage: seed.py ROOT      (ROOT must be a NEW directory outside /tmp/, see IGNORED_PROJECT_PREFIXES in server.py)
Writes ROOT/home (fake HOME), ROOT/projects/alpha, ROOT/projects/beta, ROOT/projects/outside,
and prints a JSON manifest on stdout.
"""
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(sys.argv[1]).resolve()
HOME = ROOT / 'home'
if str(ROOT).startswith('/tmp/'):
    sys.exit('ROOT must not be under /tmp/ (server.py ignores such projects)')
os.environ['HOME'] = str(HOME)
os.environ['XDG_STATE_HOME'] = str(HOME / '.local' / 'state')
os.environ.pop('CLAUDE_CONFIG_DIR', None)
os.environ.pop('CODEX_HOME', None)
sys.path.insert(0, str(HERE.parent.parent))
import planning_queue  # noqa: E402  (imported only to create the plan schema, with the fake HOME in place)

NOW = time.time()


def iso(offset):
    return datetime.fromtimestamp(NOW - offset, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def project(name, agents, skills, mcp):
    root = ROOT / 'projects' / name
    for fname, (desc, model) in agents.items():
        write(root / '.claude' / 'agents' / (fname + '.md'),
              f'---\nname: {fname}\ndescription: {desc}\nmodel: {model}\ntools: Read, Edit\n---\n{fname} 역할 설명 ({name} 전용)\n')
    for sk, desc in skills.items():
        write(root / '.claude' / 'skills' / sk / 'SKILL.md', f'---\nname: {sk}\ndescription: {desc}\n---\nbody\n')
    write(root / '.mcp.json', json.dumps({'mcpServers': {m: {'command': 'x', 'args': ['SECRET']} for m in mcp}}))
    write(root / '.claude' / 'settings.json', json.dumps({'hooks': {'PreToolUse': [{'hooks': [{}]}]}, 'permissions': {'allow': ['a', 'b']}}))
    return str(root)


ALPHA = project('alpha', {'alpha-planner': ('알파 전용 기획 에이전트', 'claude-opus-5-5'), 'alpha-builder': ('alpha builder', 'claude-sonnet-5-5')},
                {'alpha-skill': 'ALPHA-ONLY 스킬'}, ['alpha-mcp'])
BETA = project('beta', {'beta-reviewer': ('베타 전용 리뷰 에이전트', 'claude-haiku-5-5')},
               {'beta-skill': 'BETA-ONLY 스킬', 'beta-skill-2': 'second'}, ['beta-mcp', 'beta-mcp-2'])
OUTSIDE = str(ROOT / 'projects' / 'outside')
Path(OUTSIDE).mkdir(parents=True, exist_ok=True)
# GHOST: seen only through a plan (no session, not registered): the server serves no config for it.
GHOST = str(ROOT / 'projects' / 'ghost')
Path(GHOST).mkdir(parents=True, exist_ok=True)
# DUP: an unregistered project whose folder is also called "alpha" (different full path).
DUP = str(ROOT / 'projects' / 'zz' / 'alpha')
Path(DUP).mkdir(parents=True, exist_ok=True)

claude = HOME / '.claude'
# a user-scope agent that shows up in every project's agent list (per-project UI state must not leak through it)
write(claude / 'agents' / 'shared-user.md', '---\nname: shared-user\ndescription: shared user agent\nmodel: claude-sonnet-5-5\n---\nshared-user 역할\n')
# --- sessions + usage transcripts -------------------------------------------------
USAGE = {'alpha': 0, 'beta': 0, 'dup': 0}


def transcript(proj, label, sid, last, model, turns):
    lines = [{'type': 'user', 'cwd': proj, 'timestamp': iso(60), 'message': {'role': 'user', 'content': 'hi'}}]
    for i, (inp, out, cr, cw) in enumerate(turns):
        lines.append({'type': 'assistant', 'cwd': proj, 'timestamp': iso(50 - i), 'uuid': f'{sid}-{i}', 'requestId': f'r{i}',
                      'message': {'id': f'{sid}-m{i}', 'model': model,
                                  'usage': {'input_tokens': inp, 'output_tokens': out, 'cache_read_input_tokens': cr, 'cache_creation_input_tokens': cw}}})
        USAGE[label] += out
    if last == 'failed':
        lines.append({'type': 'assistant', 'cwd': proj, 'timestamp': iso(5), 'isApiErrorMessage': True, 'message': {'model': model}})
    elif last == 'complete':
        lines.append({'type': 'system', 'subtype': 'turn_duration', 'cwd': proj, 'timestamp': iso(5)})
    elif last == 'running':
        lines.append({'type': 'user', 'cwd': proj, 'timestamp': iso(1), 'message': {'role': 'user', 'content': 'go'}})
    enc = proj.replace('/', '-')
    write(claude / 'projects' / enc / (sid + '.jsonl'), '\n'.join(json.dumps(x) for x in lines) + '\n')


transcript(ALPHA, 'alpha', 'alpha-run', 'running', 'claude-sonnet-5-5', [(1200, 3400, 90000, 5000), (800, 2100, 120000, 0)])
transcript(ALPHA, 'alpha', 'alpha-done', 'complete', 'claude-opus-5-5', [(15000, 12000, 400000, 20000)])
transcript(ALPHA, 'alpha', 'alpha-fail', 'failed', 'claude-sonnet-5-5', [(100, 50, 0, 0)])
transcript(BETA, 'beta', 'beta-run', 'running', 'claude-haiku-5-5', [(5000, 900, 0, 0)])
transcript(DUP, 'dup', 'dup-done', 'complete', 'claude-sonnet-5-5', [(10, 20, 0, 0)])
transcript(BETA, 'beta', 'beta-done', 'complete', 'some-unpriced-model', [(333, 777, 11, 22)])

# --- what the sessions are doing (session.work): a running task with files and a helper, and one finished a while ago ---
def work(proj, sid, title, ago, files, parent=None, done=False):
    base = claude / 'projects' / proj.replace('/', '-')
    path = base / parent / 'subagents' / (sid + '.jsonl') if parent else base / (sid + '.jsonl')
    lines = [{'type': 'user', 'cwd': proj, 'timestamp': iso(ago), 'message': {'role': 'user', 'content': title}},
             {'type': 'ai-title', 'aiTitle': title}]
    for i, (tool, name) in enumerate(files):
        lines.append({'type': 'assistant', 'cwd': proj, 'timestamp': iso(20 - i), 'message': {'content': [
            {'type': 'tool_use', 'name': tool, 'input': {'file_path': proj + '/' + name}}]}})
    if done:
        lines.append({'type': 'system', 'subtype': 'turn_duration', 'cwd': proj, 'timestamp': iso(5)})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as out:
        out.write('\n'.join(json.dumps(x, ensure_ascii=False) for x in lines) + '\n')


work(ALPHA, 'alpha-run', '결제 오류 고치기', 1080, [('Read', 'cart.ts'), ('Edit', 'Checkout.tsx')])
work(ALPHA, 'agent-alpha-helper', '테스트 돌리기', 600, [('Read', 'cart.test.ts')], parent='alpha-run')
work(DUP, 'dup-done', '설치 안내 쓰기', 3000, [('Edit', 'README.md')], done=True)

# --- routing events ---------------------------------------------------------------
events = []


def ev(sid, off, source, agent, failure=None, kind='route', stage='plan', latency=420, model='claude-sonnet-5-5'):
    rec = {'event': kind, 'sessionId': sid, 'timestamp': iso(off), 'source': source, 'stage': stage,
           'selectedAgent': agent, 'model': model, 'latencyMs': latency}
    if failure:
        rec['failed'] = True
        rec['failure'] = failure
    events.append(rec)


ev('alpha-run', 900, 'jev', 'planner')
ev('alpha-run', 800, 'jev', 'backend', latency=310)
ev('alpha-run', 700, 'shortcut', 'reviewer')
ev('alpha-run', 600, 'cache', 'qa')
ev('alpha-done', 500, 'fallback', 'backend', failure='jev 타임아웃 (timeout)')
ev('alpha-done', 400, 'jev', 'reviewer')
# beta: last three routes = fallback + failure -> outage banner for beta only
ev('beta-run', 900, 'jev', 'planner')
ev('beta-run', 300, 'fallback', 'backend', failure='BETA-ONLY 503 upstream')
ev('beta-run', 200, 'fallback', 'reviewer', failure='BETA-ONLY 503 upstream')
ev('beta-done', 100, 'fallback', 'qa', failure='BETA-ONLY 503 upstream')
write(claude / 'jev-router' / 'events.jsonl', '\n'.join(json.dumps(x, ensure_ascii=False) for x in events) + '\n')

# --- plans (every status) -----------------------------------------------------------
LONG = '아주 긴 한국어 제목 ' * 8
specs = [
    (ALPHA, 'review-pending', 'ALPHA-ONLY 검토 대기 기획', None, None),
    (ALPHA, 'reviewed', 'ALPHA-ONLY 검토 완료 기획', 'APPROVE', '문제 없음. 승인합니다.\n두 번째 줄'),
    (ALPHA, 'needs-revision', 'ALPHA-ONLY 수정 필요 ' + LONG, 'REVISE', '요구사항 누락: 롤백 절차가 없습니다.'),
    (ALPHA, 'running', 'ALPHA-ONLY 실행 중', 'APPROVE', 'ok'),
    (BETA, 'queued', 'BETA-ONLY 접수 기획', None, None),
    (BETA, 'reviewed', 'BETA-ONLY 검토 완료', 'APPROVE', 'ok'),
    (BETA, 'session_ended', 'BETA-ONLY 세션 종료', 'APPROVE', 'ok'),
    (BETA, 'failed', 'BETA-ONLY 실패 기획', None, None),
    (GHOST, 'review-pending', 'GHOST-ONLY 기획', None, None),
]
plan_ids = {}
ALIAS = {ALPHA: 'alpha', BETA: 'beta', GHOST: 'ghost'}  # plans carry the project alias of the submitting daemon/ChatGPT project
for proj, status, title, verdict, review in specs:
    saved = planning_queue.save_plan(ALIAS[proj], proj, title, 'spec ' + title)
    with planning_queue.database() as c:
        c.execute('UPDATE plans SET status=?, verdict=?, review=? WHERE id=?', (status, verdict, review, saved['id']))
    plan_ids[status + ('-b' if proj == BETA else '-g' if proj == GHOST else '-a')] = saved['id']
    if title in ('ALPHA-ONLY 검토 완료 기획', 'BETA-ONLY 검토 완료'):  # a run log makes the 로그 보기 button appear
        write(planning_queue.state_file().with_name(saved['id'] + '-claude.log'), 'seed log line ' + title + '\n')

# revision chain (original -> r1 -> r2 -> r3): the last one hit the automatic revision cap
chain, prev = {}, None
for label, status, review in (('orig', 'needs-revision', '요구사항 누락'), ('r1', 'needs-revision', '여전히 누락'),
                              ('r2', 'needs-revision', '한 번 더 수정 필요'),
                              ('r3', 'needs-revision', '검토 의견: 여전히 부족합니다.\n\n[자동 수정 한도 도달] 사람이 명세를 고쳐 등록하세요.')):
    saved = planning_queue.save_plan('alpha', ALPHA, 'ALPHA-CHAIN ' + label, 'chain spec ' + label, revises=prev)
    with planning_queue.database() as c:
        c.execute('UPDATE plans SET status=?, verdict=?, review=? WHERE id=?', (status, 'REVISE', review, saved['id']))
    chain[label] = prev = saved['id']

# daemon heartbeat (fresh, owned by the parent process = the test runner, which is alive). The UI test rewrites it per state.
heartbeat = planning_queue.state_file().with_name('daemon.heartbeat.json')
heartbeat.write_text(json.dumps({'pid': os.getppid(), 'ts': time.time(), 'started': time.time() - 3600, 'autorun': True, 'autorevise': True,
                                 'projects': ['alpha', 'beta'], 'queue': {'review_pending': 2, 'reviewed': 1, 'running': 1, 'needs_revision': 1, 'failed_last_24h': 0},
                                 'last_error': None, 'version': 1}))

print(json.dumps({'root': str(ROOT), 'home': str(HOME), 'alpha': ALPHA, 'beta': BETA, 'outside': OUTSIDE, 'ghost': GHOST, 'dup': DUP,
                  'plans': plan_ids, 'chain': chain, 'heartbeat': str(heartbeat), 'alphaOutputTokens': USAGE['alpha'], 'betaOutputTokens': USAGE['beta']}))
