#!/usr/bin/env python3
import argparse
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import signal
import socket
import sqlite3
import sys
import time
import uuid
import math
from collections import Counter
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from threading import Lock, Thread

import desktop_jobs
import session_work
from planning_queue import plan_summaries, run_plan, state_file

PAGE = Path(__file__).with_name('index.html')            # served at /legacy (old controller UI)
DASHBOARD = Path(__file__).with_name('dashboard.html')    # served at /dashboard-old (old read-only dashboard)
APP_PAGE = Path(__file__).with_name('app.html')           # unified UI served at / and /dashboard
STATIC_DIR = Path(__file__).with_name('static').resolve()
STATIC_TYPES = {'.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8'}
STATIC_NAME = re.compile(r'[a-z0-9][a-z0-9_-]*\.(?:js|css)')  # flat directory, no separators or dots besides the extension
# Scripts and styles from this origin only. Inline styles are not needed: the UI sets styles through the CSSOM
# (element.style / custom properties), which style-src 'self' does not block.
PAGE_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
RECENT_SECONDS = 24 * 60 * 60
QUIET_SECONDS = 5 * 60
TAIL_BYTES = 2 * 1024 * 1024
WORK_BYTES = 64 * 1024 * 1024  # most of one transcript that is read for its work history, once; then only appended bytes
# Routing events from these smoke-test sessions are noise on the dashboard.
# Throwaway project dirs (scratch/test runs) must not show up as projects.
IGNORED_PROJECT_PREFIXES = ('/tmp/',)
TEST_SESSION_PREFIXES = ('manual-test', 'typesafe-manual-test', 'chain-test', 'selfroute-test')
REVIEW_TEXT_LIMIT = 4000
REVISION_CAP = 3                      # planning_daemon: at most 3 automatic revisions per original plan
CAP_MARKER = '[자동 수정 한도 도달]'    # appended to a plan's review when the cap was reached
HEARTBEAT_NAME = 'daemon.heartbeat.json'
HEARTBEAT_STALE_SECONDS = 20
HEARTBEAT_READ_LIMIT = 64 * 1024
HEARTBEAT_QUEUE_KEYS = ('review_pending', 'reviewed', 'running', 'needs_revision', 'failed_last_24h')
STATUS_MAX_STALE_SECONDS = 10         # a refresh in progress may be covered by a result at most this old
STATUS_TTL_SECONDS = 1.5              # snapshot() walks every transcript; concurrent pollers share one result for this long
EVENT_LIMIT = 2000                    # newest routing events kept in /api/status (the file tail can hold far more)
SESSION_LIMIT = 1500
REQUEST_TIMEOUT_SECONDS = 20          # slow or silent clients must not hold a thread forever
STARTED_AT = time.time()
STARTED_MONO = time.monotonic()
CONFIG_FILE_LIMIT = 64 * 1024  # per project config file read
CONFIG_ITEM_LIMIT = 40         # agents / skills / servers listed per project
CONFIG_TEXT_LIMIT = 300
USAGE_READ_BUDGET = 16 * 1024 * 1024  # max new transcript bytes parsed per request; the rest continues next refresh
USAGE_WINDOW_SECONDS = 5 * 60 * 60
# ESTIMATE ONLY: USD per 1M tokens, from Anthropic's published first-party list prices (cached 2026-11-03).
# (input, output, cache_read). Cache-write prices are not documented here, so cache-creation tokens are never priced.
# A model missing from this table, or with cache_read None, is shown as tokens only for that part.
PRICE_ESTIMATE_PER_MTOK = {
    'claude-opus-5-6': (4.00, 20.00, 0.20),
    'claude-opus-5-5': (4.00, 20.00, 0.20),
    'claude-sonnet-5-6': (2.00, 10.00, 0.10),
    'claude-sonnet-5-5': (2.00, 10.00, 0.10),
    'claude-haiku-5-5': (0.10, 0.50, None),
}


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError, RecursionError):
        return {}


def text(value):
    """A transcript field that must be text. Another program writes these files, so any field may hold anything."""
    return value if isinstance(value, str) and value else None


def mapping(value):
    return value if isinstance(value, dict) else {}


def decode_lines(lines):
    for line in lines:
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(record, dict):
            yield record


def tail(path):
    with path.open('rb') as stream:
        size = stream.seek(0, os.SEEK_END)
        stream.seek(max(0, size - TAIL_BYTES))
        if size > TAIL_BYTES:
            stream.readline()
        return list(decode_lines(stream.read().splitlines()))


_work_cache = {}  # path -> (bytes read, the last bytes before that point, Work fed so far)


def followed_work(path, feed, make):
    """The session's Work, fed with the lines appended since the last call: 3 hours of a busy session do not fit in the tail."""
    with path.open('rb') as stream:
        size = stream.seek(0, os.SEEK_END)
        done, mark, work = _work_cache.get(str(path), (0, b'', None))
        stream.seek(max(0, done - len(mark)))
        if work is None or size < done or stream.read(len(mark)) != mark:  # new, or rewritten in place
            work, done = make(), max(0, size - WORK_BYTES)
            stream.seek(done)
            if done:
                done += len(stream.readline())
        while done < size:
            line = stream.readline()
            if not line.endswith(b'\n'):
                break   # still being written
            done += len(line)
            for record in decode_lines([line]):
                try:
                    feed(work, record)
                except (ArithmeticError, AttributeError, TypeError, ValueError):
                    continue
        stream.seek(max(0, done - 64))
        _work_cache[str(path)] = (done, stream.read(min(done, 64)), work)
    return work


def child_source(source):
    if not isinstance(source, dict):
        return {}
    subagent = source.get('subagent', {})
    if not isinstance(subagent, dict):
        return {}
    spawn = subagent.get('thread_spawn', {})
    return spawn if isinstance(spawn, dict) else {}


def codex_session(path, updated, now):
    with path.open('rb') as stream:
        first = next(decode_lines([stream.readline()]), {})
    meta = mapping(first.get('payload')) if first.get('type') == 'session_meta' else {}
    source = child_source(meta.get('source')) or child_source(meta.get('thread_source'))
    started_in = cwd = text(meta.get('cwd'))
    model = None
    status = 'unknown'
    state_time = updated
    work = followed_work(path, lambda work, record: work.codex(record), lambda: session_work.Work(child=bool(source)))
    for record in tail(path):
        payload = mapping(record.get('payload'))
        if record.get('type') == 'turn_context':
            cwd = text(payload.get('cwd')) or cwd
            model = text(payload.get('model')) or model
        if record.get('type') != 'event_msg':
            continue
        event = payload.get('type')
        if event in ('task_started', 'turn_started', 'task_complete', 'turn_complete', 'turn_aborted'):
            state_time = event_time(record, updated)
        if event in ('task_started', 'turn_started'):
            status = 'running'
        elif event in ('task_complete', 'turn_complete'):
            status = 'failed' if payload.get('error') else 'complete'
        elif event == 'turn_aborted':
            status = 'stopped'
    if status == 'running' and now - state_time > QUIET_SECONDS and now - updated > QUIET_SECONDS:
        status = 'unconfirmed'
    return {'id': text(meta.get('id')) or path.stem, 'engine': 'Codex',
            'name': text(source.get('agent_role')) or text(source.get('agent_nickname')) or 'Codex',
            'parent': text(source.get('parent_thread_id')), 'project': cwd,
            'model': model, 'status': status, 'updated': updated, 'work': work.result(started_in or cwd)}


def event_time(record, fallback):
    try:
        return datetime.fromisoformat(record['timestamp'].replace('Z', '+00:00')).timestamp()
    except (ArithmeticError, KeyError, ValueError, AttributeError, TypeError):
        return fallback


def subagents_dir(path):
    """The nearest 'subagents' folder above a transcript (workflow workers sit deeper than direct sub-agents), or None."""
    return next((p for p in path.parents if p.name == 'subagents'), None)


def claude_session(path, updated, now):
    sub = subagents_dir(path)
    child = sub is not None
    meta = mapping(read_json(path.with_suffix('.meta.json'))) if child else {}
    project = None
    model = text(meta.get('model'))
    status = 'unknown'
    answered = False  # a worker's StructuredOutput call is its final answer
    work = followed_work(path, lambda work, record: work.claude(record), lambda: session_work.Work(child=child))
    work.describe(meta.get('description'))
    for record in tail(path):
        project = text(record.get('cwd')) or project
        kind = record.get('type')
        if kind == 'user':
            if not record.get('isMeta'):
                status = 'running'
        elif kind == 'assistant':
            model = text(mapping(record.get('message')).get('model')) or model
            content = mapping(record.get('message')).get('content')
            answered = answered or (isinstance(content, list) and any(
                isinstance(part, dict) and part.get('type') == 'tool_use' and part.get('name') == 'StructuredOutput' for part in content))
            if record.get('isApiErrorMessage'):
                status = 'failed'
            elif record.get('isAbortedMidStream'):
                status = 'stopped'
            else:
                status = 'running'
        elif kind == 'system' and record.get('subtype') == 'turn_duration':
            status = 'complete'
    if child and (meta.get('finished') or answered):
        if status not in ('failed', 'stopped'):
            status = 'complete'
    if status == 'running' and now - updated > QUIET_SECONDS:
        status = 'unconfirmed'
    folder = sub.parent.parent if child else path.parent
    project = session_work.launch_dir(folder.name, project, (Path.home(), *list(folder.parents)[2:3]))
    return {'id': path.stem, 'engine': 'Claude', 'name': text(meta.get('agentType')) or 'Claude Code',
            'parent': sub.parent.name if child else None, 'project': project,
            'model': model, 'status': status, 'updated': updated, 'work': work.result(project, live=(status == 'running'))}


def is_test_session(session_id):
    return isinstance(session_id, str) and session_id.startswith(TEST_SESSION_PREFIXES)


def plan_reviews(limit=100):
    """Read verdict/review/revision chain per plan id; tolerant of columns that do not exist yet."""
    path = state_file()
    if not path.is_file():
        return {}
    try:
        connection = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=2)
    except sqlite3.Error:
        return {}
    try:
        columns = {row[1] for row in connection.execute('PRAGMA table_info(plans)')}
        wanted = [name for name in ('verdict', 'review', 'revises') if name in columns]
        if not wanted:
            return {}
        rows = connection.execute(f'SELECT id, {", ".join(wanted)} FROM plans ORDER BY created DESC LIMIT ?', (limit,))
        found = {row[0]: dict(zip(wanted, row[1:])) for row in rows}
        if 'revises' in columns:  # chain depth needs ancestors that may be older than the newest `limit` plans
            parents = dict(connection.execute('SELECT id, revises FROM plans WHERE revises IS NOT NULL LIMIT 20000'))
            for plan_id, extra in found.items():
                depth, current, seen = 0, plan_id, set()
                while current in parents and current not in seen and depth < 50:
                    seen.add(current)
                    current = parents[current]
                    depth += 1
                extra['revisionRound'] = depth
        return found
    except sqlite3.Error:
        return {}
    finally:
        connection.close()


def with_reviews(plans):
    reviews = plan_reviews()
    for plan in plans:
        extra = reviews.get(plan.get('id'), {})
        if extra.get('verdict'):
            plan['verdict'] = extra['verdict']
        if isinstance(extra.get('review'), str) and extra['review']:
            plan['review'] = extra['review'][:REVIEW_TEXT_LIMIT]
            plan['capped'] = CAP_MARKER in extra['review']  # decided on the full text: the marker sits at the very end
        if extra.get('revisionRound'):
            plan['revisionRound'] = extra['revisionRound']
            plan['revisionCap'] = REVISION_CAP
    return plans


def clip(value, limit=CONFIG_TEXT_LIMIT):
    text = ' '.join(str(value).split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def read_config_text(root, path):
    """Read a small text file only if it really lives inside root (no symlink escapes)."""
    try:
        real = path.resolve()
        real.relative_to(root)
        if not real.is_file():
            return None
        with real.open('rb') as stream:
            return stream.read(CONFIG_FILE_LIMIT).decode('utf-8', errors='replace')
    except (OSError, ValueError, RuntimeError):
        return None


def list_field(value):
    if isinstance(value, list):
        return [clip(item, 60) for item in value[:30]]
    return [clip(part, 60) for part in re.split(r'[,\s]+', str(value or '')) if part][:30]


def parse_markdown_agent(text):
    meta, body = {}, text
    if text.startswith('---'):
        head, _, rest = text[3:].partition('\n---')
        body = rest
        key = None
        for line in head.splitlines():
            item = re.match(r'^\s+-\s+(.*)$', line)
            if item and key:
                meta[key] = (meta[key] if isinstance(meta.get(key), list) else []) + [item.group(1).strip().strip('"\'')]
                continue
            pair = re.match(r'^([A-Za-z0-9_-]+):\s*(.*)$', line)
            if pair:
                key = pair.group(1).lower()
                value = pair.group(2).strip().strip('"\'')
                meta[key] = value if value else []
    role = next((line.strip() for line in body.splitlines() if line.strip()), '')
    return meta, role


def parse_toml_agent(text):
    """Tiny top-level-only TOML reader (Python 3.7 has no tomllib): key = "str" / array / triple-quoted."""
    meta, lines, i = {}, text.splitlines(), 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if line.startswith('['):
            break
        pair = re.match(r'^([A-Za-z0-9_-]+)\s*=\s*(.*)$', line)
        if not pair:
            continue
        key, value = pair.group(1).lower(), pair.group(2).strip()
        if value.startswith('"""'):
            chunk = [value[3:]]
            while '"""' not in chunk[-1] and i < len(lines):
                chunk.append(lines[i])
                i += 1
            meta[key] = '\n'.join(chunk).split('"""')[0]
        elif value.startswith('['):
            meta[key] = re.findall(r'"([^"]*)"', value)
        else:
            meta[key] = value.strip('"\'')
    role = next((line.strip() for line in str(meta.get('developer_instructions', '')).splitlines() if line.strip()), '')
    return meta, role


def agent_entries(root, directory, scope):
    entries = []
    try:
        files = sorted(directory.glob('*.md')) + sorted(directory.glob('*.toml'))
    except OSError:
        return entries
    for path in files[:CONFIG_ITEM_LIMIT]:
        text = read_config_text(root, path)
        if text is None:
            continue
        meta, role = (parse_markdown_agent if path.suffix == '.md' else parse_toml_agent)(text)
        entries.append({'name': clip(meta.get('name') or path.stem, 80), 'scope': scope, 'file': path.name,
                        'description': clip(meta.get('description', '')), 'model': clip(meta.get('model', ''), 80),
                        'tools': list_field(meta.get('tools') or meta.get('allowed-tools') or ''),
                        'role': clip(role)})
    return entries


def settings_summary(root):
    out = {'files': [], 'hooks': {}, 'permissions': {}}
    for path in sorted((root / '.claude').glob('settings*.json'))[:6]:
        text = read_config_text(root, path)
        try:
            data = json.loads(text) if text else None
        except ValueError:
            data = None
        if not isinstance(data, dict):
            continue
        out['files'].append(path.name)
        hooks = data.get('hooks')
        for event, groups in (hooks.items() if isinstance(hooks, dict) else []):
            count = sum(len(g.get('hooks', [])) if isinstance(g, dict) and isinstance(g.get('hooks'), list) else 1
                        for g in groups) if isinstance(groups, list) else 0
            out['hooks'][clip(event, 40)] = out['hooks'].get(clip(event, 40), 0) + count
        permissions = data.get('permissions')
        for kind in ('allow', 'ask', 'deny'):
            rules = permissions.get(kind) if isinstance(permissions, dict) else None
            if isinstance(rules, list):
                out['permissions'][kind] = out['permissions'].get(kind, 0) + len(rules)
    return out  # counts only: no commands, rules, env values or secrets


def skill_entries(root):
    skills = []
    base = root / '.claude' / 'skills'
    try:
        folders = sorted(path for path in base.iterdir() if path.is_dir())[:CONFIG_ITEM_LIMIT]
    except OSError:
        return skills
    for folder in folders:
        text = read_config_text(root, folder / 'SKILL.md')
        if text is None:
            continue
        meta, _role = parse_markdown_agent(text)
        skills.append({'name': clip(meta.get('name') or folder.name, 80), 'description': clip(meta.get('description', ''))})
    return skills


def mcp_entries(root):
    servers = {}
    text = read_config_text(root, root / '.mcp.json')
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        data = {}
    found = data.get('mcpServers') if isinstance(data, dict) else None
    for name, spec in (found.items() if isinstance(found, dict) else []):
        kind = spec.get('type') if isinstance(spec, dict) else None
        servers[clip(name, 60)] = clip(kind or ('stdio' if isinstance(spec, dict) and 'command' in spec else 'unknown'), 20)
    return [{'name': name, 'type': kind} for name, kind in sorted(servers.items())[:CONFIG_ITEM_LIMIT]]  # never args/env/urls


def allowed_project_paths(server, sessions):
    paths = {}
    for source in (list(getattr(server, 'control_projects', {}).values()), [item['project'] for item in sessions]):
        for raw in source:
            try:
                if raw:
                    paths[str(Path(raw).resolve())] = raw
            except (OSError, RuntimeError, ValueError):  # ValueError: NUL byte in a transcript cwd
                continue
    return paths


def project_config(requested, allowed, home):
    """Read-only agent setup for one project. Only for paths registered with --project or seen in sessions."""
    try:
        real = str(Path(requested).resolve())
    except (OSError, RuntimeError, ValueError):
        return None
    if real not in allowed or not Path(real).is_dir():
        return None
    root = Path(real)
    user_root = Path(os.environ.get('CLAUDE_CONFIG_DIR', home / '.claude')).resolve()
    agents = agent_entries(root, root / '.claude' / 'agents', 'project')
    agents += agent_entries(user_root, user_root / 'agents', 'user')
    return {'path': allowed[real], 'agents': agents, 'settings': settings_summary(root),
            'skills': skill_entries(root), 'mcp': mcp_entries(root)}


def routing_events(path, projects_by_session, now):
    try:
        records = tail(path)
    except OSError:
        return []
    events = []
    for record in records:
        kind = record.get('event')
        session_id = text(record.get('sessionId'))
        updated = event_time(record, 0)
        if kind not in ('route', 'fork', 'agent_result') or now - updated >= RECENT_SECONDS:
            continue
        if session_id not in projects_by_session or is_test_session(session_id):
            continue
        servers, latency = record.get('mcpServers'), record.get('latencyMs')
        events.append({
            'kind': kind, 'session': session_id, 'project': projects_by_session[session_id],
            'updated': updated, 'source': text(record.get('source')), 'stage': text(record.get('stage')),
            'agent': text(record.get('selectedAgent')) or text(record.get('pluginAgent')) or text(record.get('agent')),
            'mcpServers': [name for name in servers if text(name)] if isinstance(servers, list) else None,
            'model': text(record.get('model')), 'codexMode': text(record.get('codexMode')),
            'latencyMs': latency if _finite(latency) is not None else None, 'failed': bool(record.get('failed')),
            'interrupted': bool(record.get('interrupted')),
            'failure': record.get('failure')[:500] if isinstance(record.get('failure'), str) else None,
        })
    return events


_usage_lock = Lock()
_usage_files = {}  # path -> {'mtime','size','offset','project','items': {key: (ts, model, in, out, cc, cr)}}
_router_state = {'path': None, 'size': 0, 'offset': 0, 'items': []}


def _counts(usage, key):
    value = usage.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 10**12 else 0


def _read_new(path, state, budget, on_record):
    """Parse only complete lines appended since state['offset']; returns bytes consumed."""
    try:
        size = path.stat().st_size
        if size < state['offset']:  # truncated or rewritten: start over
            state['offset'] = 0
            state['items'] = {} if isinstance(state['items'], dict) else []
        if size == state['offset'] or budget <= 0:
            return 0
        with path.open('rb') as stream:
            stream.seek(state['offset'])
            chunk = stream.read(min(size - state['offset'], budget))
    except OSError:
        return 0
    end = chunk.rfind(b'\n') + 1
    if end == 0:
        if len(chunk) < budget and state['offset'] + len(chunk) >= size:
            end = len(chunk)  # last line without newline, file fully read
        else:
            return len(chunk)
    for line in chunk[:end].splitlines():
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(record, dict):
            on_record(record)
    state['offset'] += end
    return end


def _empty_bucket():
    return {'in': 0, 'out': 0, 'cacheRead': 0, 'cacheWrite': 0, 'calls': 0}


def _add(bucket, item):
    bucket['in'] += item[2]
    bucket['out'] += item[3]
    bucket['cacheWrite'] += item[4]
    bucket['cacheRead'] += item[5]
    bucket['calls'] += 1


def _cost(models):
    """Estimated USD for priced models; tokens that could not be priced are reported, never guessed."""
    usd, unpriced, uncounted = 0.0, [], {'cacheWrite': 0, 'cacheReadUnpriced': 0}
    for model, tokens in models.items():
        price = PRICE_ESTIMATE_PER_MTOK.get(model)
        uncounted['cacheWrite'] += tokens['cacheWrite']
        if price is None:
            unpriced.append(model)
            continue
        usd += (tokens['in'] * price[0] + tokens['out'] * price[1]) / 1e6
        if price[2] is None:
            uncounted['cacheReadUnpriced'] += tokens['cacheRead']
        else:
            usd += tokens['cacheRead'] * price[2] / 1e6
    return {'usd': round(usd, 4), 'unpricedModels': sorted(unpriced), 'excludedTokens': uncounted}


def _scope(items, since):
    total, models = _empty_bucket(), {}
    for item in items:
        if item[0] >= since:
            _add(total, item)
            _add(models.setdefault(item[1] or 'unknown', _empty_bucket()), item)
    return {'total': total, 'models': models, 'cost': _cost(models)}


def usage_snapshot(claude_home, projects_by_session, now):
    """Token usage from Claude Code transcripts (read-only, incremental, counts only - never message content)."""
    midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    since_five = now - USAGE_WINDOW_SECONDS
    earliest = min(midnight, since_five)
    budget = USAGE_READ_BUDGET
    partial = False
    with _usage_lock:
        live = set()
        for path in (claude_home / 'projects').rglob('*.jsonl'):
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_mtime < earliest:
                continue
            key = str(path)
            live.add(key)
            state = _usage_files.setdefault(key, {'offset': 0, 'project': None, 'items': {}})
            if state['offset'] >= stat.st_size:
                continue
            if budget <= 0:
                partial = True
                continue

            def on_record(record, state=state, stat=stat):
                state['project'] = state['project'] or text(record.get('cwd'))
                message = record.get('message')
                if record.get('type') != 'assistant' or not isinstance(message, dict) or not isinstance(message.get('usage'), dict):
                    return
                usage = message['usage']
                ident = (text(message.get('id')) or text(record.get('uuid')) or str(state['offset'])) + '|' + str(record.get('requestId') or '')
                state['items'][ident] = (event_time(record, stat.st_mtime), text(message.get('model')),
                                         _counts(usage, 'input_tokens'), _counts(usage, 'output_tokens'),
                                         _counts(usage, 'cache_creation_input_tokens'), _counts(usage, 'cache_read_input_tokens'))
            budget -= _read_new(path, state, budget, on_record)
            if state['offset'] < stat.st_size:
                partial = True
        for key in [k for k in _usage_files if k not in live]:
            del _usage_files[key]
        by_project, all_items = {}, []
        for key, state in _usage_files.items():
            path = Path(key)
            project = state['project'] or (projects_by_session.get(subagents_dir(path).parent.name) if subagents_dir(path) else None) \
                or projects_by_session.get(path.stem)
            items = [item for item in state['items'].values() if item[0] >= earliest]
            all_items.extend(items)
            if project and not project.startswith(IGNORED_PROJECT_PREFIXES):  # still counted in the totals above
                by_project.setdefault(project, []).extend(items)
        router = _router_usage(claude_home / 'jev-router' / 'events.jsonl', earliest)
    projects = {project: {'today': _scope(items, midnight), 'last5h': _scope(items, since_five)} for project, items in by_project.items()}
    top = max(projects.items(), key=lambda kv: kv[1]['today']['total']['in'] + kv[1]['today']['total']['out'], default=None)
    return {'todayStart': midnight, 'since5h': since_five, 'partial': partial,
            'today': _scope(all_items, midnight), 'last5h': _scope(all_items, since_five), 'projects': projects,
            'topProject': top[0] if top and top[1]['today']['total']['calls'] else None,
            'router': {'today': _router_scope(router, midnight), 'last5h': _router_scope(router, since_five)},
            'priceTable': {m: {'in': p[0], 'out': p[1], 'cacheRead': p[2]} for m, p in PRICE_ESTIMATE_PER_MTOK.items()},
            'rateLimitAvailable': False}


def _router_usage(path, earliest):
    state = _router_state
    key = str(path)
    if state['path'] != key:
        state.update({'path': key, 'size': 0, 'offset': 0, 'items': []})
    def on_record(record):
        if record.get('event') == 'route':
            state['items'].append((event_time(record, 0), _counts(record, 'inputTokens'), _counts(record, 'outputTokens')))
    _read_new(path, state, USAGE_READ_BUDGET, on_record)
    state['items'] = [item for item in state['items'] if item[0] >= earliest]
    return list(state['items'])


def _router_scope(items, since):
    picked = [item for item in items if item[0] >= since]
    return {'in': sum(i[1] for i in picked), 'out': sum(i[2] for i in picked), 'calls': len(picked)}


def process_list():
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / 'comm').read_text().strip()
            if name not in ('claude', 'codex', 'codex-linux-x86', 'claude-code'):
                continue
            project = os.readlink(entry / 'cwd')
        except OSError:
            continue
        yield {'pid': int(entry.name), 'engine': 'Claude' if name.startswith('claude') else 'Codex',
               'project': project}


_session_cache = {}  # path -> (mtime, size, parsed item); finished transcripts are not re-read on every poll


def parse_session(parser, path, updated, now, seen, cacheable=True):
    key = str(path)
    seen.add(key)
    size = path.stat().st_size
    hit = _session_cache.get(key)
    if cacheable and hit and hit[0] == updated and hit[1] == size:
        return dict(hit[2])
    item = parser(path, updated, now)
    if cacheable and item.get('status') != 'running':  # 'running' turns into 'unconfirmed' as the clock advances, so it is always re-evaluated
        _session_cache[key] = (updated, size, dict(item))
    return item


def snapshot(home=None, now=None, include_processes=True, include_usage=True):
    home = home or Path.home()
    injected_now = now  # a caller-supplied clock (tests) must not be mixed with results cached under the real clock
    now = time.time() if now is None else now
    codex_home = Path(os.environ.get('CODEX_HOME', home / '.codex'))
    claude_home = Path(os.environ.get('CLAUDE_CONFIG_DIR', home / '.claude'))
    sources = ((claude_home / 'projects', claude_session), (codex_home / 'sessions', codex_session))
    sessions = []
    seen_sessions = set()
    for root, parser in sources:
        candidates = []
        for path in root.rglob('*.jsonl'):
            if path.name == 'journal.jsonl' and parser is claude_session:  # a Workflow run's log, not a session
                continue
            try:
                updated = path.stat().st_mtime
            except OSError:
                continue
            if now - updated < RECENT_SECONDS:
                candidates.append((updated, path))
        for updated, path in sorted(candidates, reverse=True):
            try:
                item = parse_session(parser, path, updated, now, seen_sessions, injected_now is None)
                if str(item.get('project') or '').startswith(IGNORED_PROJECT_PREFIXES):
                    continue
                item['work'] = session_work.recent(item['work'], now)  # a copy: the cached entry keeps the full history
                sessions.append(item)
            except Exception:  # one malformed transcript must not take the page down
                continue
    for key in [key for key in _session_cache if key not in seen_sessions]:
        del _session_cache[key]
    for key in [key for key in _work_cache if key not in seen_sessions]:
        del _work_cache[key]
    projects_by_session = {item['id']: item['project'] for item in sessions if item['project']}
    for item in sessions:
        item['project'] = projects_by_session.get(item['parent']) or item['project']
    events = routing_events(claude_home / 'jev-router' / 'events.jsonl', projects_by_session, now)[-EVENT_LIMIT:]
    return {'updated': now, 'sessions': sessions[:SESSION_LIMIT], 'events': events, 'plans': with_reviews(plan_summaries()),
            'processes': list(process_list()) if include_processes else [],
            'usage': usage_snapshot(claude_home, projects_by_session, now) if include_usage else None}


def read_file(path):
    return path.read_bytes()


def static_asset(name):
    """Serve only flat, whitelisted-extension files that really live in static/ (no traversal, no symlink escapes)."""
    if not STATIC_NAME.fullmatch(name):
        return None
    try:
        real = (STATIC_DIR / name).resolve()
        if real.parent != STATIC_DIR or not real.is_file():
            return None
        return real.read_bytes(), STATIC_TYPES[real.suffix]
    except OSError:
        return None


def _finite(value):
    try:
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None
    except OverflowError:  # an integer too large for a float
        return None


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 10**9 else None


def pid_alive(pid):
    """True/False for a real pid, None when the value cannot be a pid. Zombies count as gone."""
    if not isinstance(pid, int) or isinstance(pid, bool) or not 1 < pid < 2**31:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    try:
        with open(f'/proc/{pid}/stat', 'rb') as stream:
            return stream.read(512).rpartition(b')')[2].split()[:1] != [b'Z']
    except (OSError, IndexError):
        return True


def read_heartbeat():
    """(data, problem): data is the parsed heartbeat dict; problem is None, 'missing', 'unreadable' or 'invalid'."""
    path = state_file().with_name(HEARTBEAT_NAME)
    for attempt in (0, 1):
        try:
            with path.open('rb') as stream:
                raw = stream.read(HEARTBEAT_READ_LIMIT + 1)
        except (FileNotFoundError, NotADirectoryError):
            return None, 'missing'
        except OSError:
            return None, 'unreadable'
        try:
            data = json.loads(raw.decode('utf-8')) if len(raw) <= HEARTBEAT_READ_LIMIT else None
        except (ValueError, UnicodeError):
            data = None
        if isinstance(data, dict):
            return data, None
        if attempt == 0:
            time.sleep(0.05)  # the writer is atomic, but tolerate a partial read once before calling it broken
    return None, 'invalid'


def automation_status(now=None):
    """Planning-daemon liveness from its heartbeat file. Only whitelisted, size-bounded fields leave this function."""
    now = time.time() if now is None else now
    data, problem = read_heartbeat()
    if problem == 'missing':
        return {'state': 'missing', 'ageSeconds': None, 'pidAlive': None}
    out = {'state': 'stale', 'ageSeconds': None, 'pidAlive': None}
    if problem:
        out['problem'] = problem
        return out
    ts = _finite(data.get('ts'))
    pid = data.get('pid') if isinstance(data.get('pid'), int) and not isinstance(data.get('pid'), bool) else None
    queue = data.get('queue') if isinstance(data.get('queue'), dict) else {}
    last_error = data.get('last_error')
    projects = data.get('projects') if isinstance(data.get('projects'), list) else []
    out.update({
        'pid': pid, 'ts': ts, 'started': _finite(data.get('started')), 'version': _count(data.get('version')),
        'autorun': data['autorun'] if isinstance(data.get('autorun'), bool) else None,
        'autorevise': data['autorevise'] if isinstance(data.get('autorevise'), bool) else None,
        'projects': [clip(item, 60) for item in projects[:50] if isinstance(item, str)],
        'queue': {key: _count(queue.get(key)) for key in HEARTBEAT_QUEUE_KEYS},
        'last_error': clip(last_error, 300) if isinstance(last_error, str) and last_error.strip() else None,
        'pidAlive': pid_alive(pid)})
    if ts is None:
        out['problem'] = 'invalid'
        return out
    out['ageSeconds'] = round(max(0.0, now - ts), 1)
    if ts - now > 60:
        out['problem'] = 'clock'   # heartbeat claims to be from the future: not trustworthy
    elif out['pidAlive'] is False:
        out['problem'] = 'process-gone'
    elif out['ageSeconds'] <= HEARTBEAT_STALE_SECONDS:
        out['state'] = 'running'
    return out


def stable_digest(payload):
    """Hash of everything except the clock-derived fields, so an unchanged snapshot can answer 304."""
    stable = {**payload, 'updated': 0}
    if isinstance(stable.get('usage'), dict):
        stable['usage'] = {**stable['usage'], 'since5h': 0}
    if isinstance(stable.get('automation'), dict):
        stable['automation'] = {**stable['automation'], 'ts': 0, 'ageSeconds': 0}  # `state` stays: a state change must bust the ETag
    return hashlib.sha1(json.dumps(stable, sort_keys=True, ensure_ascii=False, default=str).encode(errors='replace')).hexdigest()


def status_etag(payload):
    return f'"{stable_digest(payload)[:24]}"'


def loopback_only(server):
    try:
        return ipaddress.ip_address(server.server_address[0]).is_loopback
    except (AttributeError, ValueError):
        return False


_status_lock = Lock()
_status_cache = {}


def cached_status(server, now=None):
    """The expensive part of /api/status (transcript scan, usage), shared by concurrent pollers for STATUS_TTL_SECONDS.

    Returns {'payload', 'stable': stable-hash of payload, 'body': JSON bytes}. The entry is never mutated after it is published.
    """
    key = (id(server), loopback_only(server), str(Path.home()), os.environ.get('CLAUDE_CONFIG_DIR'), os.environ.get('CODEX_HOME'), str(state_file()))
    entry = _status_cache.get(key)
    age = time.monotonic() - entry['mono'] if entry else None
    if entry and age < STATUS_TTL_SECONDS:
        return entry
    # Expired: exactly one thread recomputes. The others keep serving the previous result (stale-while-revalidate, at most
    # STATUS_MAX_STALE_SECONDS old) instead of queueing behind a CPU-bound scan; with nothing usable they wait for it.
    if not _status_lock.acquire(blocking=entry is None or age > STATUS_MAX_STALE_SECONDS):
        return entry
    try:
        entry = _status_cache.get(key)
        if entry and time.monotonic() - entry['mono'] < STATUS_TTL_SECONDS:
            return entry
        payload = {**snapshot(now=now), 'controller': bool(getattr(server, 'control_token', None)),
                   'registered': [{'name': name, 'path': path} for name, path in getattr(server, 'control_projects', {}).items()]}
        if not loopback_only(server):  # prompts and narration are private: never serve them to the network
            payload['sessions'] = [{k: v for k, v in item.items() if k != 'work'} for item in payload['sessions']]
        entry = {'mono': time.monotonic(), 'payload': payload, 'body': json.dumps(payload, ensure_ascii=False).encode(errors='replace'),  # half an emoji
                 'stable': stable_digest(payload)}
        if len(_status_cache) > 8:
            _status_cache.clear()
        _status_cache[key] = entry
        return entry
    finally:
        _status_lock.release()


def status_response(server, if_none_match=None):
    """(status, body, etag). The automation block is computed per request so a dead daemon shows up immediately."""
    entry = cached_status(server)
    automation = automation_status()
    auto_stable = {**automation, 'ts': 0, 'ageSeconds': 0}
    tag = '"' + hashlib.sha1((entry['stable'] + json.dumps(auto_stable, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()[:24] + '"'
    if if_none_match == tag:
        return 304, b'', tag
    body = entry['body'][:-1] + b',"automation":' + json.dumps(automation, ensure_ascii=False).encode() + b'}'
    return 200, body, tag


def db_state():
    path = state_file()
    if not path.is_file():
        return 'missing'
    try:
        connection = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=1)
        try:
            connection.execute('SELECT 1 FROM sqlite_master LIMIT 1').fetchall()
        finally:
            connection.close()
        return 'ok'
    except sqlite3.Error:
        return 'unreadable'


_project_cache = {}


def cached_project_config(server, requested):
    entry = cached_status(server)
    allowed = allowed_project_paths(server, entry['payload']['sessions'])
    try:
        real = str(Path(requested).resolve())
    except (OSError, RuntimeError, ValueError):
        return None
    if real not in allowed:
        return None
    hit = _project_cache.get(real)
    if hit and time.monotonic() - hit[0] < STATUS_TTL_SECONDS:
        return hit[1]
    config = project_config(requested, allowed, Path.home())
    if config is not None:
        if len(_project_cache) > 64:
            _project_cache.clear()
        _project_cache[real] = (time.monotonic(), config)
    return config


class MonitorHandler(BaseHTTPRequestHandler):
    timeout = REQUEST_TIMEOUT_SECONDS
    head_only = False

    def valid_host(self):
        host, separator, port = self.headers.get('Host', '').rpartition(':')
        try:
            allowed_host = host == 'localhost' or isinstance(ipaddress.ip_address(host), ipaddress.IPv4Address)
        except ValueError:
            allowed_host = False
        return bool(separator and port == str(self.server.server_port) and allowed_host)

    def do_HEAD(self):
        self.head_only = True
        try:
            self.do_GET()
        finally:
            self.head_only = False

    def do_GET(self):
        try:
            self.serve_get()
        except (ConnectionError, socket.timeout):
            self.close_connection = True
        except Exception as error:  # a request must never kill its thread silently or leave the client hanging
            print(f'monitor: {self.command} {self.path[:200]!r} failed: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
            try:
                self.respond(500, 'application/json; charset=utf-8', b'{"error":"internal"}')
            except OSError:
                self.close_connection = True

    def serve_get(self):
        if not self.valid_host():
            self.send_error(403)
            return
        parts = urlsplit(self.path)
        route = parts.path
        headers = None
        if route == '/healthz':
            state = db_state()
            body = json.dumps({'ok': state != 'unreadable', 'pid': os.getpid(), 'uptimeSeconds': round(time.monotonic() - STARTED_MONO, 1),
                               'time': time.time(), 'db': state}).encode()
            self.respond(200 if state != 'unreadable' else 503, 'application/json; charset=utf-8', body)
            return
        if route == '/api/status':
            status, body, tag = status_response(self.server, self.headers.get('If-None-Match'))
            self.respond(status, 'application/json; charset=utf-8', body, {'ETag': tag})
            return
        elif route == '/api/project':
            query = parse_qs(parts.query)
            config = cached_project_config(self.server, query.get('path', [''])[0])
            if config is None:
                self.send_error(404)
                return
            body = json.dumps(config, ensure_ascii=False).encode()
            content_type = 'application/json; charset=utf-8'
        elif route in ('/', '/dashboard'):
            # windows-bridge.ps1 pins the page origin to '/', so the unified UI lives there.
            body, content_type = read_file(APP_PAGE), 'text/html; charset=utf-8'
            headers = {'Content-Security-Policy': PAGE_CSP, 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY'}
        elif match := re.fullmatch(r'/open/([\w-]{32})(\.js)?', route):
            # The launcher opens the dashboard with a one-time ticket, so the control key is in no command line,
            # URL or browser history. Only the script response, which uses the ticket up, carries the key.
            tickets = getattr(self.server, 'tickets', {})
            if (tickets.get(match[1], 0) < time.monotonic() or self.headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin')
                    or not ipaddress.ip_address(self.client_address[0]).is_loopback):
                self.send_error(404)
                return
            if not match[2]:
                script = f'<script type="module" src="/open/{match[1]}.js"></script></body>'
                body, content_type = read_file(APP_PAGE).replace(b'</body>', script.encode()), 'text/html; charset=utf-8'
                headers = {'Content-Security-Policy': PAGE_CSP, 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY'}
            else:
                if not self.head_only:
                    tickets.pop(match[1], None)
                body, content_type = ("import {S} from '/static/core.js';\nhistory.replaceState(null, '', '/' + location.hash);\n"
                                      f'S.key = {json.dumps(self.server.control_token)};\nS.refresh();\n').encode(), 'text/javascript; charset=utf-8'
        elif route in ('/legacy', '/dashboard-old'):
            # Legacy pages rely on inline scripts, so no script-blocking CSP here: only anti-framing.
            body, content_type = read_file(PAGE if route == '/legacy' else DASHBOARD), 'text/html; charset=utf-8'
            headers = {'Content-Security-Policy': "frame-ancestors 'none'", 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer'}
        elif route.startswith('/static/'):
            asset = static_asset(route[len('/static/'):])
            if asset is None:
                self.send_error(404)
                return
            body, content_type = asset
        else:
            self.send_error(404)
            return
        self.respond(200, content_type, body, headers)

    def json_response(self, status, data):
        self.respond(status, 'application/json; charset=utf-8', json.dumps(data, ensure_ascii=False).encode())

    def respond(self, status, content_type, body, headers=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if status != 304 and not self.head_only:
            self.wfile.write(body)

    def do_POST(self):
        if self.path != '/api/control' or not getattr(self.server, 'control_token', None):
            self.send_error(404)
            return
        origin = self.headers.get('Origin')
        host = self.headers.get('Host')
        if (not self.valid_host() or not ipaddress.ip_address(self.client_address[0]).is_loopback
                or (origin and origin != f'http://{host}')
                or not hmac.compare_digest(self.headers.get('X-JEV-Control', '').encode(), self.server.control_token.encode())):
            self.json_response(403, {'error': '로컬 주소와 제어 키를 확인하세요.'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= desktop_jobs.ATTACHMENT_LIMIT * 4 // 3 + 256000:
                raise ValueError('Invalid request size.')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict) or not all(
                isinstance(value, str) or (key == 'attachments' and data.get('action') == 'create' and isinstance(value, list))
                for key, value in data.items()
            ):
                raise ValueError('Expected string fields.')
            result = self.control_action(data)
        except (KeyError, ValueError) as error:
            self.json_response(400, {'error': str(error)})
        except OSError:
            self.json_response(500, {'error': '로컬 파일 또는 프로세스에 접근할 수 없습니다.'})
        else:
            self.json_response(200, result)

    def control_action(self, data):
        action = data['action']
        projects = self.server.control_projects
        if action in ('state', 'next'):
            all_sessions = desktop_jobs.project_sessions(projects)
            sessions = [session for session in all_sessions if session['is_primary']]
            if action == 'next':
                now = time.time()
                chat = data.get('chat', '')
                # A bridge on the hidden desktop owns the app: it opens the chat it needs and can start new ones.
                hidden = data.get('hidden') == 'yes'
                can_create = hidden and data.get('new_chat') == 'ready'
                labels = {session['chat'] for session in sessions}
                matched = chat if chat in labels else ''
                candidates = [label for label in data.get('available', '').split(',') if label in labels][:32]
                seen_labels = [label for label in data.get('visible', '').split(',') if label in labels][:32]
                issue = data.get('issue', '')
                if matched:
                    issue = 'paired'
                elif not chat and candidates:
                    issue = 'can-open'
                elif chat:
                    issue = 'unregistered'
                elif issue not in ('no-window', 'chat-unidentified', 'visible-unconfirmed', 'scan-error'):
                    issue = 'chat-unidentified'
                if (matched, issue) != (self.server.active_chat, self.server.bridge_issue) or now - self.server.bridge_saved >= 8:
                    desktop_jobs.note_bridge(matched, issue, now)
                    self.server.bridge_saved = now
                self.server.active_chat = matched
                self.server.visible_chats = seen_labels
                self.server.bridge_issue = issue
                self.server.bridge_seen = now
                self.server.bridge_hidden = hidden
                self.server.bridge_can_create = can_create
            visible = {session['id'] for session in all_sessions}
            desktop_jobs.share_plan_results(projects)
            visible_jobs = [job for job in desktop_jobs.jobs() if job['session_id'] in visible]
            desktop_jobs.collect_specs(self.server.inbox, visible_jobs, projects)
            if action == 'next':
                manual = desktop_jobs.claim_manual_delivery(seen_labels) if not hidden and not chat and issue in ('visible-unconfirmed', 'can-open') else None
                reply_chats = {session['id']: session['chat'] for session in sessions
                               if session['chat'] in ([matched] if chat and not hidden else seen_labels)}
                prompts = {job['id']: (job['session_id'], ' '.join(job['prompt'].split())) for job in visible_jobs
                           if job['status'] in ('sent', 'registered', 'uncertain')}
                prompt_counts = Counter(prompts.values())
                pending = [{'id': job['id'], 'chat': reply_chats[job['session_id']],
                            'prompt': job['prompt'] if prompt_counts[prompts[job['id']]] == 1 else ''}
                           for job in reversed(visible_jobs) if job['session_id'] in reply_chats
                           and job['status'] in ('sent', 'registered') and not job['reply']][:8]
                if hidden:
                    unseen = [session['chat'] for session in sessions if session['chat'] not in seen_labels] if can_create else []
                    job = desktop_jobs.claim_job([matched, *candidates], unseen)
                else:
                    job = manual or desktop_jobs.claim_job([matched] if matched else (candidates if not chat else []))
                if job:
                    self.server.bridge_seen = now + 45   # busy sending: it asks again only after the delivery
                return {'job': job, 'pendingReplies': pending}
            online = time.time() - self.server.bridge_seen < 12
            return {'jobs': [job for job in desktop_jobs.jobs() if job['session_id'] in visible],
                    'sessions': sessions, 'archivedSessions': [session for session in all_sessions if not session['is_primary']],
                    'projects': [{'name': name, 'path': path} for name, path in projects.items()],
                    'bridgeOnline': online, 'activeChat': self.server.active_chat if online else '',
                    'visibleChats': self.server.visible_chats if online else [],
                    'bridgeIssue': self.server.bridge_issue if online else 'offline',
                    'bridgeHidden': online and self.server.bridge_hidden,
                    'bridgeCanCreate': online and self.server.bridge_can_create}
        if action == 'ticket':
            ticket = secrets.token_urlsafe(24)
            self.server.tickets[ticket] = time.monotonic() + 60
            return {'ticket': ticket}
        if action == 'new_session':
            if data['project'] not in projects:
                raise ValueError('등록된 프로젝트를 선택하세요.')
            return {'session': desktop_jobs.new_chat(data['project'], data['title'])}
        if action == 'create':
            return {'job': desktop_jobs.create_job(data['session'], data['prompt'], projects, data.get('attachments'))}
        if action == 'attachments':
            return {'files': [{'name': file['name'], 'content': base64.b64encode(file['bytes']).decode('ascii')}
                              for file in desktop_jobs.delivery_files(data['job'])]}
        if action == 'send_current':
            if time.time() - self.server.bridge_seen >= 12 or self.server.bridge_hidden or self.server.bridge_issue not in ('visible-unconfirmed', 'can-open'):
                raise ValueError('ChatGPT 앱에서 대상 대화를 열고 브리지 상태를 확인하세요.')
            desktop_jobs.authorize_manual_delivery(data['job'], self.server.visible_chats)
            return {'ok': True}
        if action in ('reply', 'capture_reply'):
            desktop_jobs.save_reply(data['job'], data['reply'], idempotent=action == 'capture_reply')
            return {'ok': True}
        if action == 'delivery':
            desktop_jobs.finish_delivery(data['job'], data['outcome'], data.get('detail', ''))
            return {'ok': True}
        if action == 'retry':
            desktop_jobs.retry_delivery(data['job'], projects)
            return {'ok': True}
        if action == 'copied':
            desktop_jobs.mark_copied(data['job'], projects)
            return {'ok': True}
        if action == 'confirm':
            desktop_jobs.confirm_delivery(data['job'])
            return {'ok': True}
        if action == 'register':
            return {'plan': desktop_jobs.register_spec(data['job'], data['specification'], projects)}
        if action in ('run', 'log'):
            plan_id, runner = data['plan'], data['runner']
            if str(uuid.UUID(plan_id)) != plan_id or runner not in ('claude', 'verify', 'fix'):
                raise ValueError('작업 ID 또는 실행기가 올바르지 않습니다.')
            plans = [item for item in plan_summaries() if item['id'] == plan_id and item['cwd'] in projects.values()]
            if not plans:
                raise ValueError('이 프로젝트에 해당 작업이 없습니다.')
            if action == 'log':
                log = state_file().with_name(f'{plan_id}-{runner}.log')
                if not log.is_file():
                    return {'text': ''}
                with log.open('rb') as stream:
                    size = stream.seek(0, os.SEEK_END)
                    stream.seek(max(0, size - 8000))
                    return {'text': stream.read(8000).decode(errors='replace')}
            eligible = ('queued', 'reviewed', 'session_ended') if runner == 'verify' else ('queued', 'reviewed')
            if plans[0]['status'] not in eligible:
                raise ValueError('현재 상태에서는 이 실행기를 시작할 수 없습니다.')
            Thread(target=run_from_control, args=(plan_id, runner, tuple(projects.values())), daemon=True).start()
            return {'accepted': True}
        if action == 'stop_process':
            pid = int(data['pid'])
            registered = {str(Path(path).resolve()) for path in projects.values()}
            target = next((item for item in process_list() if item['pid'] == pid and str(Path(item['project']).resolve()) in registered), None)
            if target is None or pid == os.getpid():
                raise ValueError('등록된 프로젝트의 에이전트 프로세스만 중지할 수 있습니다.')
            os.kill(pid, signal.SIGTERM)
            return {'stopped': pid}
        raise ValueError('Unknown action.')

    def log_message(self, _format, *_args):
        pass


class MonitorServer(ThreadingHTTPServer):
    request_queue_size = 128   # the default of 5 drops SYNs under a burst: clients then stall for the 1 s / 3 s TCP retries
    daemon_threads = True


def run_from_control(plan_id, runner, projects):
    try:
        run_plan(plan_id, runner=runner, headless=True, allowed_projects=projects)
    except (OSError, SystemExit, ValueError) as error:
        print(f'Agent job {plan_id}: {error}', flush=True)


def shutdown_after_launcher_exit(server, stream):
    for _ in stream:
        pass
    server.shutdown()


def main():
    parser = argparse.ArgumentParser(description='Monitor local Claude and Codex activity')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--host', default=os.environ.get('JEV_MONITOR_HOST', '127.0.0.1'), help='bind address (default loopback only)')
    parser.add_argument('--snapshot', action='store_true')
    parser.add_argument('--control', action='store_true', help='Enable local authenticated agent control')
    parser.add_argument('--control-key-stdin', action='store_true', help='Read the launcher key and stop when its input pipe closes')
    parser.add_argument('--project', action='append', default=[], metavar='ALIAS=PATH')
    parser.add_argument('--inbox', type=Path, default=PAGE.parent / 'inbox')
    args = parser.parse_args()
    if args.snapshot:
        print(json.dumps(snapshot(), ensure_ascii=False))
        return
    if args.control_key_stdin and not args.control:
        parser.error('--control-key-stdin requires --control')
    control_token = None
    if args.control_key_stdin:
        control_token = sys.stdin.readline().strip()
        if not 32 <= len(control_token) <= 128 or not all(char.isascii() and (char.isalnum() or char in '-_') for char in control_token):
            parser.error('A valid launcher key is required on stdin.')
    try:
        with MonitorServer((args.host, args.port), MonitorHandler) as server:
            if args.control:
                try:
                    server.control_projects = desktop_jobs.project_map(args.project)
                except ValueError as error:
                    parser.error(str(error))
                server.control_token = control_token or secrets.token_urlsafe(24)
                server.bridge_seen = 0
                server.bridge_saved = 0
                server.active_chat = ''
                server.visible_chats = []
                server.bridge_issue = 'offline'
                server.bridge_hidden = server.bridge_can_create = False
                server.tickets = {}
                server.inbox = args.inbox.resolve()
                server.inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
                if args.control_key_stdin:
                    Thread(target=shutdown_after_launcher_exit, args=(server, sys.stdin), daemon=True).start()
                else:
                    print(f'Local control key: {server.control_token}', flush=True)
            print(f'Agent monitor listening on {args.host}:{server.server_port} (local: http://localhost:{server.server_port})', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except OSError as error:
        parser.exit(1, f'Could not start the local monitor: {error}\n')


if __name__ == '__main__':
    main()
