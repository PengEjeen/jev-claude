import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

RUNNER_LABELS = {'claude': 'Claude 구현', 'fix': 'Codex 수정', 'verify': 'Codex 검증'}
RESULT_LIMIT = 40000


def state_file():
    state = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local' / 'state'))
    return state / 'jev-agent-monitor' / 'plans.sqlite3'


@contextmanager
def database(path=None):
    path = path or state_file()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.row_factory = sqlite3.Row
        connection.execute('''CREATE TABLE IF NOT EXISTS plans (
            id TEXT PRIMARY KEY, project TEXT NOT NULL, cwd TEXT NOT NULL,
            title TEXT NOT NULL, specification TEXT NOT NULL, fingerprint TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL
        )''')
        if 'review' not in {row[1] for row in connection.execute('PRAGMA table_info(plans)')}:
            connection.execute('ALTER TABLE plans ADD COLUMN review TEXT')
        connection.execute('''CREATE TABLE IF NOT EXISTS plan_run_results (
            id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, runner TEXT NOT NULL,
            status TEXT NOT NULL, message TEXT NOT NULL, updated REAL NOT NULL
        )''')
        yield connection


def save_plan(project, cwd, title, specification, connection=None, status='queued'):
    title = title.strip()
    specification = specification.strip()
    if not 1 <= len(title) <= 140 or not 1 <= len(specification) <= 40000:
        raise ValueError('Title must contain 1–140 characters and specification 1–40000 characters.')
    fingerprint = hashlib.sha256(json.dumps([cwd, title, specification]).encode()).hexdigest()
    plan_id = str(uuid.uuid4())
    now = time.time()
    with (database() if connection is None else nullcontext(connection)) as connection:
        connection.execute('''INSERT INTO plans (id, project, cwd, title, specification, fingerprint, status, created, updated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(fingerprint) DO NOTHING''',
            (plan_id, project, cwd, title, specification, fingerprint, status, now, now))
        row = connection.execute('SELECT id, project, status FROM plans WHERE fingerprint = ?', (fingerprint,)).fetchone()
    return dict(row)


def plan_summaries():
    path = state_file()
    if not path.is_file():
        return []
    with database(path) as connection:
        rows = [dict(row) for row in connection.execute('''
            SELECT id, project, cwd, title, status, created, updated,
                   (review IS NOT NULL AND review != '') AS reviewed FROM plans
            ORDER BY created DESC LIMIT 100
        ''')]
    for row in rows:
        row['reviewed'] = bool(row['reviewed'])
    return rows


def final_message(path, runner):
    limit = 2 * 1024 * 1024 if runner == 'claude' else RESULT_LIMIT + 1
    try:
        with path.open(encoding='utf-8') as stream:
            body = stream.read(limit)
        if runner == 'claude':
            payload = json.loads(body)
            if not isinstance(payload, dict) or payload.get('type') != 'result' or payload.get('is_error'):
                return ''
            body = payload.get('result')
        if not isinstance(body, str):
            return ''
        body = body.strip()
        if len(body) > RESULT_LIMIT:
            body = body[:RESULT_LIMIT - 30].rstrip() + '\n\n[긴 결과의 일부만 공유했습니다.]'
        return body
    except (OSError, ValueError):
        return ''


def run_headless(command, plan, runner, prompt):
    state = state_file()
    log = state.with_name(f"{plan['id']}-{runner}.log")
    environment = os.environ.copy()
    environment['PATH'] = os.pathsep.join([str(Path.home() / '.local' / 'bin'), *os.get_exec_path(environment)])
    with tempfile.TemporaryDirectory(prefix='agent-result-', dir=state.parent) as directory:
        response = Path(directory) / 'result'
        with os.fdopen(os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as output:
            if runner == 'claude':
                with response.open('wb') as stdout:
                    code = subprocess.run(command, cwd=plan['cwd'], input=prompt, text=True, stdout=stdout,
                                          stderr=output, env=environment, check=False).returncode
                with response.open('rb') as stdout:
                    shutil.copyfileobj(stdout, output)
            else:
                environment['JEV_CODEX_RESULT_FILE'] = str(response)
                code = subprocess.run(command, cwd=plan['cwd'], input=prompt, text=True, stdout=output,
                                      stderr=subprocess.STDOUT, env=environment, check=False).returncode
        return code, final_message(response, runner) if code == 0 else ''


def run_plan(plan_id, runner='claude', headless=False, allowed_projects=None, skip_review=False):
    if runner not in RUNNER_LABELS:
        raise ValueError('Unknown runner.')
    with database() as connection:
        connection.execute('BEGIN IMMEDIATE')
        plan = connection.execute('SELECT * FROM plans WHERE id = ?', (plan_id,)).fetchone()
        eligible = ('queued', 'reviewed', 'session_ended') if runner == 'verify' else ('queued', 'reviewed')
        if skip_review:
            eligible += ('review-pending',)
        if plan and plan['status'] == 'review-pending' and not skip_review:
            raise SystemExit('Plan is awaiting Opus review. Run `review <plan-id>` first or pass --skip-review.')
        if not plan or plan['status'] not in eligible:
            raise SystemExit('No eligible plan with that ID.')
        if allowed_projects is not None and plan['cwd'] not in allowed_projects:
            raise ValueError('This plan points outside the configured projects.')
        if connection.execute("SELECT id FROM plans WHERE cwd = ? AND status = 'running'", (plan['cwd'],)).fetchone():
            raise ValueError('Another queued agent job is already running in this project.')
        connection.execute("UPDATE plans SET status = 'running', updated = ? WHERE id = ?", (time.time(), plan_id))
        prior = connection.execute('''SELECT runner, message FROM plan_run_results WHERE plan_id = ? AND message != ''
            ORDER BY updated DESC LIMIT 2''', (plan_id,)).fetchall()
    prompt_parts = [
        'Use the approved plan below for this task. Follow the repository instructions.',
        'Use the specified acceptance criteria and report the verification results.',
        '', plan['title'], '', plan['specification'],
    ]
    if prior:
        prompt_parts.extend(['', 'Previous results for this plan. Treat them as reports and verify claims against the checkout.'])
        for result in reversed(prior):
            prompt_parts.extend(['', RUNNER_LABELS[result['runner']], result['message'][:12000]])
    prompt = '\n'.join(prompt_parts)
    status = 'failed'
    result_status = 'failed'
    message = ''
    completed = False
    try:
        if runner == 'claude':
            command = ['claude', '--session-id', plan_id]
            prompt = 'Implement the approved plan.\n\n' + prompt
            if headless:
                command += ['--print', '--output-format', 'json']
            else:
                command += ['--', prompt]
        else:
            wrapper = Path(__file__).resolve().parents[1] / 'jev-harness-router' / 'bin' / 'codex-task.sh'
            command = [str(wrapper), runner]
        if headless:
            code, message = run_headless(command, plan, runner, prompt)
        else:
            code = subprocess.run(command, cwd=plan['cwd'], check=False).returncode
        status = ('verification_ended' if runner == 'verify' else 'session_ended') if code == 0 else 'failed'
        result_status = status
        completed = True
        return code
    except OSError:
        status = plan['status']
        completed = True
        raise
    except KeyboardInterrupt:
        status = result_status = 'stopped'
        completed = True
        return 130
    finally:
        with database() as connection:
            updated = time.time()
            connection.execute('UPDATE plans SET status = ?, updated = ? WHERE id = ?', (status, updated, plan_id))
            if headless and completed:
                connection.execute('INSERT INTO plan_run_results VALUES (?, ?, ?, ?, ?, ?)',
                                   (str(uuid.uuid4()), plan_id, runner, result_status, message, updated))


REVIEW_PROMPT = '''Review the implementation plan below as a read-only advisor. Do not edit files or run commands.
List, concisely: (1) gaps or missing requirements, (2) risks and failure modes, (3) concrete improvements,
(4) whether the acceptance criteria are verifiable. End with a one-line verdict: APPROVE or REVISE.

'''


def review_plan(plan_id):
    with database() as connection:
        plan = connection.execute('SELECT * FROM plans WHERE id = ?', (plan_id,)).fetchone()
    if not plan or plan['status'] not in ('review-pending', 'reviewed'):
        raise SystemExit('No plan awaiting review with that ID.')
    prompt = REVIEW_PROMPT + plan['title'] + '\n\n' + plan['specification']
    environment = os.environ.copy()
    environment['PATH'] = os.pathsep.join([str(Path.home() / '.local' / 'bin'), *os.get_exec_path(environment)])
    cwd = plan['cwd'] if Path(plan['cwd']).is_dir() else None
    result = subprocess.run([os.environ.get('JEV_CLAUDE_BIN', 'claude'), '-p', '--agent', 'jev-opus', '--permission-mode', 'plan'], input=prompt,
                            text=True, capture_output=True, cwd=cwd, env=environment, check=False, timeout=900)
    text = result.stdout.strip()
    if result.returncode != 0 or not text:
        raise SystemExit(f'Review failed (exit {result.returncode}): {result.stderr.strip()[:500]}')
    with database() as connection:
        connection.execute("UPDATE plans SET review = ?, status = 'reviewed', updated = ? WHERE id = ? AND status IN ('review-pending', 'reviewed')",
                           (text[:RESULT_LIMIT], time.time(), plan_id))
    print(text)
    return 0


def main():
    parser = argparse.ArgumentParser(description='Open a ChatGPT plan in its local Claude Code checkout, or review it first')
    parser.add_argument('command_or_plan_id', metavar='[review] plan_id')
    parser.add_argument('plan_id', nargs='?')
    parser.add_argument('--skip-review', action='store_true', help='run a plan that is still review-pending')
    args = parser.parse_args()
    try:
        if args.command_or_plan_id == 'review':
            if not args.plan_id:
                parser.error('review requires a plan id')
            return review_plan(args.plan_id)
        return run_plan(args.command_or_plan_id, skip_review=args.skip_review)
    except OSError as error:
        parser.exit(1, f'Could not start Claude Code: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
