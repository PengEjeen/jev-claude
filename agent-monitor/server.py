#!/usr/bin/env python3
import argparse
import base64
import hmac
import ipaddress
import json
import os
import secrets
import sys
import time
import uuid
from collections import Counter
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import desktop_jobs
from planning_queue import plan_summaries, run_plan, state_file

PAGE = Path(__file__).with_name('index.html')
DASHBOARD = Path(__file__).with_name('dashboard.html')
RECENT_SECONDS = 24 * 60 * 60
QUIET_SECONDS = 5 * 60
TAIL_BYTES = 2 * 1024 * 1024


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def decode_lines(lines):
    for line in lines:
        try:
            record = json.loads(line)
        except (ValueError, UnicodeError):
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
    meta = first.get('payload', {}) if first.get('type') == 'session_meta' else {}
    source = child_source(meta.get('source')) or child_source(meta.get('thread_source'))
    cwd = meta.get('cwd')
    model = None
    status = 'unknown'
    state_time = updated
    for record in tail(path):
        payload = record.get('payload') or {}
        if record.get('type') == 'turn_context':
            cwd = payload.get('cwd') or cwd
            model = payload.get('model') or model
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
    return {'id': meta.get('id') or path.stem, 'engine': 'Codex',
            'name': source.get('agent_role') or source.get('agent_nickname') or 'Codex',
            'parent': source.get('parent_thread_id'), 'project': cwd,
            'model': model, 'status': status, 'updated': updated}


def event_time(record, fallback):
    try:
        return datetime.fromisoformat(record['timestamp'].replace('Z', '+00:00')).timestamp()
    except (KeyError, ValueError, AttributeError, TypeError):
        return fallback


def claude_session(path, updated, now):
    child = path.parent.name == 'subagents'
    meta = read_json(path.with_suffix('.meta.json')) if child else {}
    if not isinstance(meta, dict):
        meta = {}
    project = None
    model = meta.get('model')
    status = 'unknown'
    for record in tail(path):
        project = record.get('cwd') or project
        kind = record.get('type')
        if kind == 'user':
            if not record.get('isMeta'):
                status = 'running'
        elif kind == 'assistant':
            model = (record.get('message') or {}).get('model') or model
            if record.get('isApiErrorMessage'):
                status = 'failed'
            elif record.get('isAbortedMidStream'):
                status = 'stopped'
            else:
                status = 'running'
        elif kind == 'system' and record.get('subtype') == 'turn_duration':
            status = 'complete'
    if child and meta.get('finished'):
        if status not in ('failed', 'stopped'):
            status = 'complete'
    if status == 'running' and now - updated > QUIET_SECONDS:
        status = 'unconfirmed'
    return {'id': path.stem, 'engine': 'Claude', 'name': meta.get('agentType') or 'Claude Code',
            'parent': path.parent.parent.name if child else None, 'project': project,
            'model': model, 'status': status, 'updated': updated}


def routing_events(path, projects_by_session, now):
    try:
        records = tail(path)
    except OSError:
        return []
    events = []
    for record in records:
        kind = record.get('event')
        session_id = record.get('sessionId')
        updated = event_time(record, 0)
        if kind not in ('route', 'fork', 'agent_result') or now - updated >= RECENT_SECONDS:
            continue
        if session_id not in projects_by_session:
            continue
        events.append({
            'kind': kind, 'session': session_id, 'project': projects_by_session[session_id],
            'updated': updated, 'source': record.get('source'), 'stage': record.get('stage'),
            'agent': record.get('selectedAgent') or record.get('pluginAgent') or record.get('agent'),
            'mcpServers': record.get('mcpServers'),
            'model': record.get('model'), 'codexMode': record.get('codexMode'),
            'latencyMs': record.get('latencyMs'), 'failed': record.get('failed'),
            'interrupted': record.get('interrupted'),
            'failure': record.get('failure') if isinstance(record.get('failure'), str) else None,
        })
    return events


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


def snapshot(home=None, now=None, include_processes=True):
    home = home or Path.home()
    now = time.time() if now is None else now
    codex_home = Path(os.environ.get('CODEX_HOME', home / '.codex'))
    claude_home = Path(os.environ.get('CLAUDE_CONFIG_DIR', home / '.claude'))
    sources = ((claude_home / 'projects', claude_session), (codex_home / 'sessions', codex_session))
    sessions = []
    for root, parser in sources:
        candidates = []
        for path in root.rglob('*.jsonl'):
            try:
                updated = path.stat().st_mtime
            except OSError:
                continue
            if now - updated < RECENT_SECONDS:
                candidates.append((updated, path))
        for updated, path in sorted(candidates, reverse=True):
            try:
                sessions.append(parser(path, updated, now))
            except OSError:
                continue
    projects_by_session = {item['id']: item['project'] for item in sessions if item['project']}
    for item in sessions:
        item['project'] = projects_by_session.get(item['parent']) or item['project']
    events = routing_events(claude_home / 'jev-router' / 'events.jsonl', projects_by_session, now)
    return {'updated': now, 'sessions': sessions, 'events': events, 'plans': plan_summaries(),
            'processes': list(process_list()) if include_processes else []}


class MonitorHandler(BaseHTTPRequestHandler):
    def valid_host(self):
        host, separator, port = self.headers.get('Host', '').rpartition(':')
        try:
            allowed_host = host == 'localhost' or isinstance(ipaddress.ip_address(host), ipaddress.IPv4Address)
        except ValueError:
            allowed_host = False
        return bool(separator and port == str(self.server.server_port) and allowed_host)

    def do_GET(self):
        if not self.valid_host():
            self.send_error(403)
            return
        if self.path == '/api/status':
            body = json.dumps({**snapshot(), 'controller': bool(getattr(self.server, 'control_token', None))}, ensure_ascii=False).encode()
            content_type = 'application/json; charset=utf-8'
        elif self.path in ('/', '/dashboard', '/legacy'):
            # '/' keeps the controller page in --control mode: windows-bridge.ps1 pins its origin to '/'.
            controller = bool(getattr(self.server, 'control_token', None))
            page = DASHBOARD if self.path == '/dashboard' or (self.path == '/' and not controller) else PAGE
            body = page.read_bytes()
            content_type = 'text/html; charset=utf-8'
        else:
            self.send_error(404)
            return
        self.respond(200, content_type, body)

    def json_response(self, status, data):
        self.respond(status, 'application/json; charset=utf-8', json.dumps(data, ensure_ascii=False).encode())

    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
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
            visible = {session['id'] for session in all_sessions}
            desktop_jobs.share_plan_results(projects)
            visible_jobs = [job for job in desktop_jobs.jobs() if job['session_id'] in visible]
            desktop_jobs.collect_specs(self.server.inbox, visible_jobs, projects)
            if action == 'next':
                manual = desktop_jobs.claim_manual_delivery(seen_labels) if not chat and issue in ('visible-unconfirmed', 'can-open') else None
                reply_chats = {session['id']: session['chat'] for session in sessions
                               if session['chat'] in ([matched] if chat else seen_labels)}
                prompts = {job['id']: (job['session_id'], ' '.join(job['prompt'].split())) for job in visible_jobs
                           if job['status'] in ('sent', 'registered', 'uncertain')}
                prompt_counts = Counter(prompts.values())
                pending = [{'id': job['id'], 'chat': reply_chats[job['session_id']],
                            'prompt': job['prompt'] if prompt_counts[prompts[job['id']]] == 1 else ''}
                           for job in reversed(visible_jobs) if job['session_id'] in reply_chats
                           and job['status'] in ('sent', 'registered') and not job['reply']][:8]
                return {'job': manual or desktop_jobs.claim_job([matched] if matched else (candidates if not chat else [])),
                        'pendingReplies': pending}
            online = time.time() - self.server.bridge_seen < 12
            return {'jobs': [job for job in desktop_jobs.jobs() if job['session_id'] in visible],
                    'sessions': sessions, 'archivedSessions': [session for session in all_sessions if not session['is_primary']],
                    'projects': [{'name': name, 'path': path} for name, path in projects.items()],
                    'bridgeOnline': online, 'activeChat': self.server.active_chat if online else '',
                    'visibleChats': self.server.visible_chats if online else [],
                    'bridgeIssue': self.server.bridge_issue if online else 'offline'}
        if action == 'new_session':
            if data['project'] not in projects:
                raise ValueError('등록된 프로젝트를 선택하세요.')
            return {'session': desktop_jobs.create_session(data['project'], data['title'])}
        if action == 'create':
            return {'job': desktop_jobs.create_job(data['session'], data['prompt'], projects, data.get('attachments'))}
        if action == 'attachments':
            return {'files': [{'name': file['name'], 'content': base64.b64encode(file['bytes']).decode('ascii')}
                              for file in desktop_jobs.delivery_files(data['job'])]}
        if action == 'send_current':
            if time.time() - self.server.bridge_seen >= 12 or self.server.bridge_issue not in ('visible-unconfirmed', 'can-open'):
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
        raise ValueError('Unknown action.')

    def log_message(self, _format, *_args):
        pass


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
        with ThreadingHTTPServer(('0.0.0.0', args.port), MonitorHandler) as server:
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
                server.inbox = args.inbox.resolve()
                server.inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
                if args.control_key_stdin:
                    Thread(target=shutdown_after_launcher_exit, args=(server, sys.stdin), daemon=True).start()
                else:
                    print(f'Local control key: {server.control_token}', flush=True)
            print(f'Agent monitor listening on 0.0.0.0:{server.server_port} (local: http://localhost:{server.server_port})', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except OSError as error:
        parser.exit(1, f'Could not start the local monitor: {error}\n')


if __name__ == '__main__':
    main()
