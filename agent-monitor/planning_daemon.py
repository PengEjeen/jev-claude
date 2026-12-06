"""Autonomous planning loop: review-pending -> Opus review -> reviewed -> automatic run.

Never merges, pushes or deploys; run_plan is called with the same permission behavior as the dashboard.
Set JEV_AUTORUN=0 to review only and leave approved plans for a human.
"""
import argparse
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import desktop_jobs
import planning_queue

POLL_SECONDS = planning_queue.env_number('JEV_POLL_SECONDS', 5)
HEARTBEAT_SECONDS = 2   # daemon.heartbeat.json is rewritten at least this often, independent of the (possibly slow) poll
MAX_ATTEMPTS = 3
GLOBAL_CAP = 3          # concurrent jobs overall; at most one per project
RETRY_DELAY = 30        # first retry delay; doubles per attempt, capped at RETRY_CAP
RETRY_CAP = 900
HOUSEKEEPING_SECONDS = 3600
HEARTBEAT_VERSION = 1
ERROR_VISIBLE_SECONDS = 600


def log(message):
    print(f"{datetime.now().isoformat(timespec='seconds')} {message}", flush=True)


def stale_seconds():
    try:
        return float(os.environ.get('JEV_STALE_SECONDS', 30 * 60))
    except ValueError:
        return 30 * 60


def autorun_enabled():
    return os.environ.get('JEV_AUTORUN', '1') != '0'


def acquire_lock():
    path = planning_queue.state_file().with_name('daemon.lock')
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        return None
    os.ftruncate(descriptor, 0)
    os.write(descriptor, f'{os.getpid()}\n'.encode())
    return descriptor


def recover_stale(current=(), now=None):
    """Return plans stuck in an in-progress state to a safe state: the owning process is dead, or nothing touched the row
    for JEV_STALE_SECONDS (running jobs heartbeat the row, so that means the owner is gone). An orphaned runner is killed."""
    now = time.time() if now is None else now
    cutoff = now - stale_seconds()
    me = planning_queue.process_ref()
    recovered = []
    with planning_queue.database() as connection:
        connection.execute('BEGIN IMMEDIATE')
        rows = connection.execute("SELECT id, status, updated, owner, runner_ref FROM plans WHERE status IN ('reviewing', 'running')").fetchall()
        for row in rows:
            if row['id'] in current:
                continue
            # Owner known: it is dead, or it is this very daemon with no thread working on the plan (a job thread that died
            # after claiming). A live owner is never second-guessed by the clock (laptop sleep / clock jumps must not kill runs).
            # No owner recorded (rows from older versions): fall back to "nothing touched it for JEV_STALE_SECONDS".
            owner_dead = bool(row['owner']) and (row['owner'] == me or not planning_queue.ref_alive(row['owner']))
            if not (owner_dead or (not row['owner'] and row['updated'] < cutoff)):
                continue
            if row['runner_ref']:
                planning_queue.kill_orphan(row['runner_ref'])
            if row['status'] == 'reviewing':
                connection.execute("UPDATE plans SET status = 'review-pending', updated = ?, owner = NULL, runner_ref = NULL "
                                   "WHERE id = ? AND status = 'reviewing'", (now, row['id']))
                recovered.append((row['id'], 'reviewing', 'review-pending'))
            else:
                # A half-finished implementation must not be silently re-run: mark failed with a reason.
                reason = ('Run interrupted: the process running it died; marked failed. Check the checkout for partial changes.' if owner_dead else
                          f'Run stuck in running for over {int(stale_seconds() // 60)} min (daemon or runner died); marked failed.')
                connection.execute("UPDATE plans SET status = 'failed', updated = ?, owner = NULL, runner_ref = NULL "
                                   "WHERE id = ? AND status = 'running'", (now, row['id']))
                connection.execute('INSERT INTO plan_run_results VALUES (?, ?, ?, ?, ?, ?)',
                                   (os.urandom(16).hex(), row['id'], 'claude', 'failed', reason, now))
                recovered.append((row['id'], 'running', 'failed'))
    return recovered


def parse_projects(values, default_root):
    """ALIAS=PATH list -> {alias: resolved path}. Without arguments, only the repository itself is registered."""
    projects = {}
    for value in values or [f'jev-claude={default_root}']:
        alias, separator, location = value.partition('=')
        path = Path(location).expanduser().resolve() if location else None
        if not separator or not alias.strip() or alias in projects or not path or not path.is_dir():
            raise ValueError(f'--project must be a unique ALIAS=EXISTING_DIRECTORY, got {value!r}')
        projects[alias] = str(path)
    return projects


def refusal(plan, projects):
    """Reason a plan may not be processed by this daemon, or None."""
    if projects.get(plan['project']) != plan['cwd']:
        return f"project {plan['project']!r} with cwd {plan['cwd']!r} is not registered with the daemon"
    if not Path(plan['cwd']).is_dir():
        return f"project directory {plan['cwd']!r} does not exist"
    return None


def candidates(autorun, skip=()):
    """Oldest actionable plan per project directory: {cwd: row}. Reviews wait their turn like runs (FIFO per project)."""
    statuses = ('review-pending', 'reviewed') if autorun else ('review-pending',)
    found = {}
    with planning_queue.database() as connection:
        busy = {row[0] for row in connection.execute("SELECT cwd FROM plans WHERE status = 'running'")}
        for row in connection.execute(f"SELECT * FROM plans WHERE status IN ({','.join('?' * len(statuses))}) ORDER BY created", statuses):
            if row['id'] in skip or row['cwd'] in found:
                continue
            if row['status'] == 'reviewed' and row['cwd'] in busy:
                continue   # another run (e.g. from the dashboard) owns this project right now
            found[row['cwd']] = dict(row)
    return found


def mark_failed(plan_id, reason):
    now = time.time()
    with planning_queue.database() as connection:
        changed = connection.execute("UPDATE plans SET status = 'failed', updated = ?, review = COALESCE(NULLIF(review, ''), ?) "
                                     "WHERE id = ? AND status IN ('review-pending', 'reviewed')", (now, reason[:2000], plan_id)).rowcount
        if changed:   # only report a failure that actually happened to this plan
            connection.execute('INSERT INTO plan_run_results VALUES (?, ?, ?, ?, ?, ?)',
                               (os.urandom(16).hex(), plan_id, 'claude', 'failed', reason[:2000], now))


def queue_counts(now=None):
    now = time.time() if now is None else now
    with planning_queue.database() as connection:
        counts = {row['status']: row['n'] for row in connection.execute('SELECT status, COUNT(*) AS n FROM plans GROUP BY status')}
        # needs_revision: sent back and not yet answered by a newer revision (superseded plans are history, not queue)
        waiting = connection.execute("SELECT COUNT(*) FROM plans p WHERE p.status = 'needs-revision' "
                                     "AND NOT EXISTS (SELECT 1 FROM plans c WHERE c.revises = p.id)").fetchone()[0]
        failed = connection.execute("SELECT COUNT(*) FROM plans WHERE status = 'failed' AND updated > ?", (now - 86400,)).fetchone()[0]
    return {'review_pending': int(counts.get('review-pending', 0)), 'reviewed': int(counts.get('reviewed', 0)),
            'running': int(counts.get('running', 0)), 'needs_revision': int(waiting), 'failed_last_24h': int(failed)}


def heartbeat_path():
    return planning_queue.state_file().with_name('daemon.heartbeat.json')


def retry_delay(count):
    return min(RETRY_DELAY * 2 ** max(count - 1, 0), RETRY_CAP)


PLAN_LOG = re.compile(r'^[0-9a-f-]{36}-(?:claude|fix|verify)\.log$')


def housekeeping(now=None):
    """Bound disk use: drop plan logs past JEV_LOG_RETENTION_DAYS, leftover runner temp dirs, and truncate the WAL."""
    now = time.time() if now is None else now
    directory = planning_queue.state_file().parent
    cutoff = now - planning_queue.env_number('JEV_LOG_RETENTION_DAYS', 30) * 86400
    removed = 0
    for entry in directory.iterdir():
        try:
            if (PLAN_LOG.match(entry.name) and entry.stat().st_mtime < cutoff) or \
                    (entry.name.startswith('daemon.heartbeat.json.') and entry.name.endswith('.tmp') and entry.stat().st_mtime < now - 3600):
                entry.unlink()
                removed += 1
            elif entry.name.startswith('agent-result-') and entry.is_dir() and entry.stat().st_mtime < now - 3 * 3600:
                shutil.rmtree(str(entry), ignore_errors=True)
                removed += 1
        except OSError:
            pass
    try:
        with planning_queue.database() as connection:
            connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    except Exception:
        pass
    return removed


class Daemon:
    def __init__(self, projects):
        self.projects = projects
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.inflight = {}   # cwd -> (thread, plan_id)
        self.started = time.time()
        self.counts = {'review_pending': 0, 'reviewed': 0, 'running': 0, 'needs_revision': 0, 'failed_last_24h': 0}
        self.last_error = None   # (timestamp, message)
        self.next_housekeeping = 0

    def on_signal(self, signum, _frame):
        log(f'signal {signum}: shutting down')
        self.stop.set()
        planning_queue.ABORT.set()   # stop in-flight claude process groups now; their jobs restore/record state

    def note_error(self, message):
        self.last_error = (time.time(), str(message)[:500])

    def heartbeat(self):
        """Atomically write daemon.heartbeat.json (see PLANNING.md for the contract)."""
        error = self.last_error
        payload = {'pid': os.getpid(), 'ts': time.time(), 'started': self.started, 'autorun': autorun_enabled(),
                   'autorevise': desktop_jobs.autorevise_enabled(), 'projects': list(self.projects), 'queue': dict(self.counts),
                   'last_error': error[1] if error and time.time() - error[0] < ERROR_VISIBLE_SECONDS else None,
                   'version': HEARTBEAT_VERSION}
        path = heartbeat_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_name(f'{path.name}.{os.getpid()}.tmp')
        with open(str(temporary), 'w', encoding='utf-8') as stream:
            json.dump(payload, stream)
            stream.flush()
        os.replace(str(temporary), str(path))

    def heartbeat_loop(self):
        while not self.stop.wait(HEARTBEAT_SECONDS):
            try:
                self.heartbeat()
            except OSError as error:
                log(f'heartbeat error: {error}')

    def backoff(self):
        with planning_queue.database() as connection:
            return {row[0] for row in connection.execute('SELECT plan_id FROM plan_attempts WHERE retry_after > ?', (time.time(),))}

    def failure(self, kind, plan_id, reason):
        count = max(planning_queue.attempt_info(plan_id, kind)[0], 1)
        planning_queue.set_retry_after(plan_id, kind, time.time() + retry_delay(count))
        self.note_error(f'{kind} {plan_id[:8]}: {reason}')
        log(f'{kind} {plan_id} failed ({count}/{MAX_ATTEMPTS}): {reason}')
        if count >= MAX_ATTEMPTS:
            mark_failed(plan_id, f'{kind} failed {count} times: {reason}')
            log(f'{kind} {plan_id} marked failed')

    def job(self, plan):
        plan_id = plan['id']
        kind = 'review' if plan['status'] == 'review-pending' else 'run'
        try:
            if kind == 'review':
                log(f"[{plan['project']}] review {plan_id} start")
                verdict, _ = planning_queue.do_review(plan_id)
                log(f"[{plan['project']}] review {plan_id} verdict={verdict} -> " + ('reviewed' if verdict == 'APPROVE' else 'needs-revision'))
            else:
                log(f"[{plan['project']}] run {plan_id} start")
                code = planning_queue.run_plan(plan_id, headless=True, autonomous=True)
                if code != 0:
                    self.note_error(f'run {plan_id[:8]} exited {code}')
                log(f"[{plan['project']}] run {plan_id} exit={code}")
        except (OSError, SystemExit, ValueError, subprocess.SubprocessError) as error:
            if self.stop.is_set():
                log(f'{kind} {plan_id} interrupted by shutdown: {error}')
            else:
                self.failure(kind, plan_id, str(error) or type(error).__name__)
        except Exception as error:   # one project's bug must not take down the others
            self.failure(kind, plan_id, f'{type(error).__name__}: {error}')

    def finish_threads(self):
        for cwd in [cwd for cwd, (thread, _) in self.inflight.items() if not thread.is_alive()]:
            del self.inflight[cwd]

    def run_once(self):
        """One poll tick: start at most one job per project, GLOBAL_CAP overall."""
        for plan_id, before, after in recover_stale({plan_id for _, plan_id in self.inflight.values()}):
            log(f'recovered stale plan {plan_id}: {before} -> {after}')
        self.finish_threads()
        try:
            for plan_id, job_id in desktop_jobs.queue_revision_feedback(self.projects):
                log(f'plan {plan_id}: ' + (f'revision request queued for ChatGPT (job {job_id})' if job_id
                                           else 'revision limit reached; left needs-revision for a human'))
        except Exception as error:   # feedback is best effort and must not stop reviews or runs
            log(f'revision feedback error: {type(error).__name__}: {error}')
            self.note_error(f'revision feedback: {error}')
        for cwd, plan in candidates(autorun_enabled(), self.backoff()).items():
            if len(self.inflight) >= GLOBAL_CAP:
                break
            if cwd in self.inflight:
                continue
            reason = refusal(plan, self.projects)
            if reason:
                log(f"refusing plan {plan['id']}: {reason}")
                mark_failed(plan['id'], f'Refused: {reason}.')
                continue
            kind = 'review' if plan['status'] == 'review-pending' else 'run'
            used = planning_queue.attempt_info(plan['id'], kind)[0]
            if used >= MAX_ATTEMPTS:   # earlier attempts crashed or failed (the count survives restarts)
                mark_failed(plan['id'], f'{kind} was attempted {used} times without finishing (crash or error); giving up.')
                log(f"plan {plan['id']}: {kind} attempted {used} times; marked failed")
                continue
            thread = threading.Thread(target=self.job, args=(plan,), name=plan['id'])
            self.inflight[cwd] = (thread, plan['id'])
            thread.start()
        self.counts = queue_counts()
        if time.time() >= self.next_housekeeping:
            self.next_housekeeping = time.time() + HOUSEKEEPING_SECONDS
            removed = housekeeping()
            if removed:
                log(f'housekeeping removed {removed} old file(s)')

    def serve(self):
        signal.signal(signal.SIGTERM, self.on_signal)
        signal.signal(signal.SIGINT, self.on_signal)
        log(f'daemon started pid={os.getpid()} autorun={"on" if autorun_enabled() else "off"} cap={GLOBAL_CAP} '
            f'projects={",".join(f"{a}={p}" for a, p in self.projects.items())} state={planning_queue.state_file().parent}')
        try:
            self.counts = queue_counts()
        except Exception as error:
            self.note_error(error)
        try:
            self.heartbeat()
        except OSError as error:
            log(f'heartbeat error: {error}')
        beat = threading.Thread(target=self.heartbeat_loop, name='heartbeat', daemon=True)
        beat.start()
        while not self.stop.is_set():
            try:
                self.run_once()
            except Exception as error:   # keep polling through transient DB errors
                log(f'poll error: {type(error).__name__}: {error}')
                self.note_error(f'poll: {type(error).__name__}: {error}')
            self.stop.wait(POLL_SECONDS)
        for _, (thread, _) in list(self.inflight.items()):
            thread.join(40)
        try:
            heartbeat_path().unlink()   # a missing heartbeat means "not running"; a stale one means "crashed"
        except OSError:
            pass
        log('daemon stopped')


def main():
    parser = argparse.ArgumentParser(description='Autonomous ChatGPT -> Opus review -> Claude Code run loop. '
                                                 'JEV_AUTORUN=0 reviews only.')
    parser.add_argument('--project', action='append', metavar='ALIAS=PATH',
                        help='registered project (repeatable); default: jev-claude=<this repository>')
    args = parser.parse_args()
    try:
        projects = parse_projects(args.project, Path(__file__).resolve().parents[1])
    except ValueError as error:
        parser.error(str(error))
    lock = acquire_lock()
    if lock is None:
        print('Another planning daemon is already running.', file=sys.stderr)
        return 1
    Daemon(projects).serve()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
