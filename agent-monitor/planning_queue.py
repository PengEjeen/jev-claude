import argparse
import hashlib
import json
import os
import re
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
        columns = {row[1] for row in connection.execute('PRAGMA table_info(plans)')}
        for column, kind in (('verdict', 'TEXT'), ('revises', 'TEXT'), ('started', 'REAL')):
            if column not in columns:
                connection.execute(f'ALTER TABLE plans ADD COLUMN {column} {kind}')
        connection.execute('''CREATE TABLE IF NOT EXISTS plan_run_results (
            id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, runner TEXT NOT NULL,
            status TEXT NOT NULL, message TEXT NOT NULL, updated REAL NOT NULL
        )''')
        yield connection


def save_plan(project, cwd, title, specification, connection=None, status='queued', revises=None):
    title = title.strip()
    specification = specification.strip()
    if not 1 <= len(title) <= 140 or not 1 <= len(specification) <= 40000:
        raise ValueError('Title must contain 1–140 characters and specification 1–40000 characters.')
    fingerprint_input = [cwd, title, specification] + ([revises] if revises else [])
    fingerprint = hashlib.sha256(json.dumps(fingerprint_input).encode()).hexdigest()
    plan_id = str(uuid.uuid4())
    now = time.time()
    with (database() if connection is None else nullcontext(connection)) as connection:
        if revises and not connection.execute('SELECT 1 FROM plans WHERE id = ? AND cwd = ?', (revises, cwd)).fetchone():
            raise ValueError('revises must be the ID of an earlier plan for the same project.')
        connection.execute('''INSERT INTO plans (id, project, cwd, title, specification, fingerprint, status, created, updated, revises)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(fingerprint) DO NOTHING''',
            (plan_id, project, cwd, title, specification, fingerprint, status, now, now, revises or None))
        row = connection.execute('SELECT id, project, status FROM plans WHERE fingerprint = ?', (fingerprint,)).fetchone()
    return dict(row)


def plan_summaries():
    path = state_file()
    if not path.is_file():
        return []
    with database(path) as connection:
        rows = [dict(row) for row in connection.execute('''
            SELECT id, project, cwd, title, status, created, updated,
                   (review IS NOT NULL AND review != '') AS reviewed, verdict, started FROM plans
            ORDER BY created DESC LIMIT 100
        ''')]
    for row in rows:
        row['reviewed'] = bool(row['reviewed'])
        logs = [log for log in (path.with_name(f"{row['id']}-{runner}.log") for runner in RUNNER_LABELS) if log.is_file()]
        row['log'] = str(max(logs, key=lambda log: log.stat().st_mtime)) if logs else ''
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


def permission_denials(path):
    try:
        with path.open(encoding='utf-8') as stream:
            payload = json.loads(stream.read(2 * 1024 * 1024))
        denied = payload.get('permission_denials') if isinstance(payload, dict) else None
        return denied if isinstance(denied, list) else []
    except (OSError, ValueError):
        return []


# Headless runs cannot answer permission prompts. Allow file edits and local verification only; never push or merge.
HEADLESS_ALLOWED = ['Bash(python3:*)', 'Bash(python:*)', 'Bash(pytest:*)', 'Bash(npm test:*)', 'Bash(npm run:*)',
                    'Bash(node:*)', 'Bash(git status:*)', 'Bash(git diff:*)', 'Bash(git log:*)', 'Bash(ls:*)', 'Bash(cat:*)',
                    'Bash(head:*)', 'Bash(wc:*)', 'Bash(od:*)', 'Bash(echo:*)', 'Bash(grep:*)', 'Bash(pwd:*)']
HEADLESS_DENIED = ['Bash(git push:*)', 'Bash(git merge:*)', 'Bash(git reset:*)', 'Bash(gh pr:*)', 'Bash(gh release:*)',
                   'Bash(rm:*)', 'Bash(curl:*)', 'Bash(wget:*)']


def tree_state(cwd):
    """Fingerprint of the checkout (HEAD, status, diff) to tell whether a run changed anything; None if not a git repo."""
    try:
        parts = [subprocess.run(['git', *args], cwd=cwd, capture_output=True, timeout=60, check=False)
                 for args in (['rev-parse', 'HEAD'], ['status', '--porcelain'], ['diff', 'HEAD'])]
    except (OSError, subprocess.SubprocessError):
        return None
    if parts[0].returncode != 0:
        return None
    return hashlib.sha256(b'\0'.join(part.stdout for part in parts)).hexdigest()


def run_headless(command, plan, runner, prompt):
    state = state_file()
    log = state.with_name(f"{plan['id']}-{runner}.log")
    environment = os.environ.copy()
    environment['PATH'] = os.pathsep.join([str(Path.home() / '.local' / 'bin'), *os.get_exec_path(environment)])
    before = tree_state(plan['cwd']) if runner == 'claude' else None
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
        message = final_message(response, runner) if code == 0 else ''
        denied = permission_denials(response) if runner == 'claude' and code == 0 else []
        if denied:
            names = ', '.join(sorted({str(item.get('tool_name', '?')) for item in denied if isinstance(item, dict)}))
            note = f'{len(denied)} tool call(s) were denied by permissions ({names}).'
            if before is not None and tree_state(plan['cwd']) == before:
                # Claude exits 0 even when every write was refused; a run that changed nothing is not a success.
                message = f'Run blocked: {note} The checkout was not changed.\n\n' + message
                code = 1
            else:
                message += f'\n\n[Note: {note}]'
        return code, message


def plan_status(plan_id):
    with database() as connection:
        row = connection.execute('SELECT id, status, verdict, review, revises, updated FROM plans WHERE id = ?', (plan_id,)).fetchone()
    return dict(row) if row else None


AUTONOMOUS_NOTE = ('Constraints: implement and verify locally only. Do not merge, push, open or merge pull requests, '
                   'or deploy anything; a human approves those steps.')


def run_plan(plan_id, runner='claude', headless=False, allowed_projects=None, skip_review=False, autonomous=False):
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
        connection.execute("UPDATE plans SET status = 'running', updated = ?, started = ? WHERE id = ?", (time.time(),) * 2 + (plan_id,))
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
    if autonomous:
        prompt_parts.extend(['', AUTONOMOUS_NOTE])
    prompt = '\n'.join(prompt_parts)
    status = 'failed'
    result_status = 'failed'
    message = ''
    completed = False
    try:
        if runner == 'claude':
            command = [os.environ.get('JEV_CLAUDE_BIN', 'claude'), '--session-id', plan_id]
            prompt = 'Implement the approved plan.\n\n' + prompt
            if headless:
                command += ['--print', '--output-format', 'json', '--permission-mode', 'acceptEdits',
                            '--allowedTools', ','.join(HEADLESS_ALLOWED), '--disallowedTools', ','.join(HEADLESS_DENIED)]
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
(4) whether the acceptance criteria are verifiable.
Your reply MUST end with a final line that is exactly `VERDICT: APPROVE` (the plan can be implemented as written)
or exactly `VERDICT: REVISE` (the plan needs changes first). Write nothing after that line.

'''
VERDICT_PATTERN = re.compile(r'VERDICT: (APPROVE|REVISE)')


def parse_verdict(text):
    """Return 'APPROVE' or 'REVISE' from the final non-empty line; anything else counts as 'REVISE'."""
    lines = [line.strip().strip('*`').strip() for line in (text or '').strip().splitlines() if line.strip()]
    match = VERDICT_PATTERN.fullmatch(lines[-1]) if lines else None
    return match.group(1) if match else 'REVISE'


def do_review(plan_id):
    """Claim a plan, run the Opus review and store the result. Returns (verdict, review text)."""
    with database() as connection:
        connection.execute('BEGIN IMMEDIATE')
        plan = connection.execute('SELECT * FROM plans WHERE id = ?', (plan_id,)).fetchone()
        if not plan or plan['status'] not in ('review-pending', 'reviewed'):
            raise SystemExit('No plan awaiting review with that ID.')
        connection.execute("UPDATE plans SET status = 'reviewing', updated = ?, started = ? WHERE id = ?", (time.time(),) * 2 + (plan_id,))
    prior = plan['status']
    stored = False
    try:
        prompt = REVIEW_PROMPT + plan['title'] + '\n\n' + plan['specification']
        environment = os.environ.copy()
        environment['PATH'] = os.pathsep.join([str(Path.home() / '.local' / 'bin'), *os.get_exec_path(environment)])
        cwd = plan['cwd'] if Path(plan['cwd']).is_dir() else None
        try:
            result = subprocess.run([os.environ.get('JEV_CLAUDE_BIN', 'claude'), '-p', '--agent', 'jev-opus', '--permission-mode', 'plan'],
                                    input=prompt, text=True, capture_output=True, cwd=cwd, env=environment, check=False, timeout=900)
        except subprocess.TimeoutExpired:
            raise SystemExit('Review failed: timed out after 900s.')
        text = result.stdout.strip()
        if result.returncode != 0 or not text:
            raise SystemExit(f'Review failed (exit {result.returncode}): {result.stderr.strip()[:500]}')
        verdict = parse_verdict(text)
        with database() as connection:
            connection.execute("UPDATE plans SET review = ?, verdict = ?, status = ?, updated = ? WHERE id = ? AND status = 'reviewing'",
                               (text[:RESULT_LIMIT], verdict, 'reviewed' if verdict == 'APPROVE' else 'needs-revision', time.time(), plan_id))
        stored = True
        return verdict, text
    finally:
        if not stored:
            with database() as connection:
                connection.execute("UPDATE plans SET status = ?, updated = ? WHERE id = ? AND status = 'reviewing'",
                                   (prior, time.time(), plan_id))


def review_plan(plan_id):
    print(do_review(plan_id)[1])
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
