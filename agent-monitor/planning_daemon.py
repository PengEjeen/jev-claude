"""Autonomous planning loop: review-pending -> Opus review -> reviewed -> automatic run.

Never merges, pushes or deploys; run_plan is called with the same permission behavior as the dashboard.
Set JEV_AUTORUN=0 to review only and leave approved plans for a human.
"""
import argparse
import fcntl
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import desktop_jobs
import planning_queue

POLL_SECONDS = 5
MAX_ATTEMPTS = 3
GLOBAL_CAP = 3          # concurrent jobs overall; at most one per project
RETRY_DELAY = 30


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
    """Return plans stuck in an in-progress state beyond the threshold to a safe state."""
    now = time.time() if now is None else now
    cutoff = now - stale_seconds()
    recovered = []
    with planning_queue.database() as connection:
        rows = connection.execute("SELECT id, status FROM plans WHERE status IN ('reviewing', 'running') AND updated < ?",
                                  (cutoff,)).fetchall()
        for row in rows:
            if row['id'] in current:
                continue
            if row['status'] == 'reviewing':
                connection.execute("UPDATE plans SET status = 'review-pending', updated = ? WHERE id = ? AND status = 'reviewing'",
                                   (now, row['id']))
                recovered.append((row['id'], 'reviewing', 'review-pending'))
            else:
                # A half-finished implementation must not be silently re-run: mark failed with a reason.
                reason = f'Run stuck in running for over {int(stale_seconds() // 60)} min (daemon or runner died); marked failed.'
                connection.execute("UPDATE plans SET status = 'failed', updated = ? WHERE id = ? AND status = 'running'",
                                   (now, row['id']))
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
        connection.execute("UPDATE plans SET status = 'failed', updated = ?, review = COALESCE(NULLIF(review, ''), ?) "
                           "WHERE id = ? AND status IN ('review-pending', 'reviewed')", (now, reason[:2000], plan_id))
        connection.execute('INSERT INTO plan_run_results VALUES (?, ?, ?, ?, ?, ?)',
                           (os.urandom(16).hex(), plan_id, 'claude', 'failed', reason[:2000], now))


def child_pids():
    me = str(os.getpid())
    found = []
    for entry in Path('/proc').iterdir():
        if entry.name.isdigit():
            try:
                if entry.joinpath('stat').read_text().rsplit(')', 1)[1].split()[1] == me:
                    found.append(int(entry.name))
            except (OSError, IndexError):
                pass
    return found


class Daemon:
    def __init__(self, projects):
        self.projects = projects
        self.stop = threading.Event()
        self.attempts = {}   # (kind, plan_id) -> [count, retry_after]
        self.lock = threading.Lock()
        self.inflight = {}   # cwd -> (thread, plan_id)

    def on_signal(self, signum, _frame):
        log(f'signal {signum}: shutting down')
        self.stop.set()

    def backoff(self):
        now = time.time()
        return {key[1] for key, (_, retry) in self.attempts.items() if retry > now}

    def failure(self, kind, plan_id, reason):
        count = self.attempts.get((kind, plan_id), [0, 0])[0] + 1
        self.attempts[(kind, plan_id)] = [count, time.time() + RETRY_DELAY]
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
                if self.stop.is_set() and code != 0:
                    with planning_queue.database() as connection:
                        connection.execute("UPDATE plans SET status = 'stopped' WHERE id = ? AND status = 'failed'", (plan_id,))
                log(f"[{plan['project']}] run {plan_id} exit={code}")
        except (OSError, SystemExit, ValueError, subprocess.SubprocessError) as error:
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
            thread = threading.Thread(target=self.job, args=(plan,), name=plan['id'])
            self.inflight[cwd] = (thread, plan['id'])
            thread.start()

    def serve(self):
        signal.signal(signal.SIGTERM, self.on_signal)
        signal.signal(signal.SIGINT, self.on_signal)
        log(f'daemon started pid={os.getpid()} autorun={"on" if autorun_enabled() else "off"} cap={GLOBAL_CAP} '
            f'projects={",".join(f"{a}={p}" for a, p in self.projects.items())} state={planning_queue.state_file().parent}')
        while not self.stop.is_set():
            try:
                self.run_once()
            except Exception as error:   # keep polling through transient DB errors
                log(f'poll error: {type(error).__name__}: {error}')
            self.stop.wait(POLL_SECONDS)
        for _, (thread, _) in list(self.inflight.items()):
            thread.join(0.2)
        for pid in child_pids():   # stop in-flight claude processes; their jobs record failed/stopped and restore state
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        for _, (thread, _) in list(self.inflight.items()):
            thread.join(30)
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
