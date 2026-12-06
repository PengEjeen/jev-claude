#!/usr/bin/env python3
"""npm run selftest: synthetic end-to-end run of the whole unattended pipeline; prints a PASS/FAIL checklist, exits non-zero on failure.

Everything is synthetic and isolated: temp state dir, two throwaway git projects, a fake `claude`, and this script plays the
Windows bridge and ChatGPT by calling the same desktop_jobs functions the server uses. The real daemon runs as a real
subprocess and is killed with SIGKILL in the middle of a review. NOT exercised: the real ChatGPT app, the PowerShell
bridge, the real claude CLI and the real Opus agent.

Pipeline covered:  register spec -> Opus review (REVISE) -> feedback message to ChatGPT -> ChatGPT reply (fenced, with
preamble) -> revision plan -> re-review (daemon crashes mid-review, restarts) -> APPROVE -> auto-run -> result shared back,
for two projects at once.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f'  ({detail})' if detail and not ok else ''), flush=True)
    return bool(ok)


def wait_for(predicate, timeout=40, interval=0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def git(path, *args):
    subprocess.run(['git', *args], cwd=str(path), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    import support
    root = Path(tempfile.mkdtemp(prefix='agent-monitor-selftest-')).resolve()
    state = root / 'state'
    projects_dir = {'alpha': root / 'alpha', 'beta': root / 'beta'}
    for path in projects_dir.values():
        path.mkdir()
        git(path, 'init', '-q')
        (path / 'README').write_text('init\n')
        git(path, 'add', '.')
        git(path, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'init')
    fake = root / 'fake-claude'
    support.install_fake(fake)
    calls, pids = root / 'calls.jsonl', root / 'fake-pids'
    os.environ.update(XDG_STATE_HOME=str(state), JEV_CLAUDE_BIN=str(fake), FAKE_CLAUDE_LOG=str(calls), FAKE_PIDS=str(pids),
                      FAKE_REVISE_IF='DRAFT-1', FAKE_MODE='slow', FAKE_SLEEP='120', FAKE_SLOW_IF='SLOW-REREVIEW',
                      FAKE_ONCE=str(root / 'slow-once'), JEV_POLL_SECONDS='0.3', JEV_KILL_GRACE='0.3', JEV_STALE_SECONDS='1800')
    for key in ('JEV_AUTORUN', 'JEV_AUTOREVISE', 'FAKE_REVIEW', 'FAKE_CLAUDE_FAIL', 'FAKE_DENY'):
        os.environ.pop(key, None)
    import desktop_jobs
    import planning_daemon
    import planning_queue

    projects = {alias: str(path) for alias, path in projects_dir.items()}
    daemons = []

    def start_daemon():
        out = open(str(root / 'daemon.out'), 'ab')
        process = subprocess.Popen([sys.executable, str(ROOT / 'planning_daemon.py')] +
                                   [arg for alias, path in projects.items() for arg in ('--project', f'{alias}={path}')],
                                   cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT)
        daemons.append((process, out))
        return process

    def row(plan):
        with planning_queue.database() as connection:
            return dict(connection.execute('SELECT * FROM plans WHERE id = ?', (plan,)).fetchone())

    def scalar(sql, *args):
        with planning_queue.database() as connection:
            return connection.execute(sql, args).fetchone()[0]

    def chat(session):
        return scalar('SELECT chat FROM desktop_sessions WHERE id = ?', session)

    def claude_calls():
        return [json.loads(line) for line in calls.read_text().splitlines()] if calls.exists() else []

    def fake_alive():
        return [pid for pid in (int(x) for x in pids.read_text().split()) if planning_queue.proc_start(pid)] if pids.exists() else []

    started = time.time()
    daemon = None
    try:
        print('Agent Monitor pipeline selftest (synthetic: fake claude, fake bridge/ChatGPT; real daemon process)')
        print('state dir:', state)

        # ---- 1. ChatGPT drafts a plan for each project, user registers it ----------------------------------------
        sessions, plans, replies = {}, {}, {}
        specs = {'alpha': 'DRAFT-1: create hello.txt containing hi.', 'beta': 'Create hello.txt containing hi.'}
        for alias in projects:
            sessions[alias] = desktop_jobs.create_session(alias, alias)
            job = desktop_jobs.create_job(sessions[alias], f'Plan a hello file for {alias}', projects)
            with planning_queue.database() as connection:
                connection.execute("UPDATE desktop_jobs SET status = 'sent' WHERE id = ?", (job,))
            plans[alias] = desktop_jobs.register_spec(job, specs[alias], projects)
        check('register: both projects get a review-pending plan', all(row(p)['status'] == 'review-pending' for p in plans.values()))
        check('register: resubmitting the same spec is deduped',
              planning_queue.save_plan('alpha', projects['alpha'], row(plans['alpha'])['title'], specs['alpha'], status='review-pending')['id'] == plans['alpha'])

        # ---- 2. daemon reviews both; beta is approved and runs, alpha is sent back --------------------------------
        daemon = start_daemon()
        check('daemon: heartbeat appears and matches the contract', wait_for(lambda: planning_daemon.heartbeat_path().exists(), 15)
              and set(json.loads(planning_daemon.heartbeat_path().read_text())) == {
                  'pid', 'ts', 'started', 'autorun', 'autorevise', 'projects', 'queue', 'last_error', 'version'})
        check('review: alpha draft is sent back (VERDICT: REVISE)', wait_for(lambda: row(plans['alpha'])['status'] == 'needs-revision')
              and row(plans['alpha'])['verdict'] == 'REVISE')
        check('review+run: beta is approved and auto-run to completion', wait_for(lambda: row(plans['beta'])['status'] == 'session_ended'),
              row(plans['beta'])['status'])
        check('run: beta checkout changed, alpha untouched', (projects_dir['beta'] / 'hello.txt').is_file()
              and not (projects_dir['alpha'] / 'hello.txt').exists())
        desktop_jobs.share_plan_results(projects)
        desktop_jobs.share_plan_results(projects)
        shared = [j for j in desktop_jobs.jobs() if j['prompt'].startswith('[Claude 구현 결과')]
        check('result: beta result shared back to the beta chat exactly once', len(shared) == 1 and shared[0]['session_id'] == sessions['beta'])

        # ---- 3. feedback -> ChatGPT reply ---------------------------------------------------------------------------
        feedback = wait_for(lambda: [j for j in desktop_jobs.jobs() if j['prompt'].startswith('[Opus 검토 결과')])
        check('feedback: exactly one revise message, in the alpha chat only', len(feedback) == 1 and feedback[0]['session_id'] == sessions['alpha'])
        time.sleep(1.2)   # several more ticks: still one
        check('feedback: not duplicated by later ticks', len([j for j in desktop_jobs.jobs() if j['prompt'].startswith('[Opus 검토 결과')]) == 1)
        claimed = desktop_jobs.claim_job([chat(sessions['alpha'])])
        check('bridge: alpha chat claims its feedback message', bool(claimed) and claimed['id'] == feedback[0]['id'])
        desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
        reply = ('Thanks, here is the revised specification:\n\n```markdown\nSLOW-REREVIEW: create hello.txt containing hi, '
                 'and report the verification.\n```\n\nLet me know if you need anything else.')
        desktop_jobs.save_reply(claimed['id'], reply)
        desktop_jobs.save_reply(claimed['id'], reply, idempotent=True)
        revised = scalar('SELECT id FROM plans WHERE revises = ?', plans['alpha'])
        check('reply: registered once as a revision, fence and preamble stripped',
              scalar('SELECT COUNT(*) FROM plans WHERE revises = ?', plans['alpha']) == 1
              and row(revised)['specification'] == 'SLOW-REREVIEW: create hello.txt containing hi, and report the verification.')

        # ---- 4. crash the daemon in the middle of the re-review -----------------------------------------------------
        check('review: revision enters review (claude is working)', wait_for(lambda: row(revised)['status'] == 'reviewing' and fake_alive()))
        orphan = fake_alive()[0] if fake_alive() else None
        daemon.kill()
        daemon.wait()
        check('crash: kill -9 leaves the plan in reviewing', row(revised)['status'] == 'reviewing')
        daemon = start_daemon()
        check('restart: stale review recovered, re-reviewed, approved and run',
              wait_for(lambda: row(revised)['status'] == 'session_ended', 60), row(revised)['status'])
        check('restart: orphaned claude from the dead daemon was stopped', orphan is not None and planning_queue.proc_start(orphan) is None)
        check('run: alpha checkout changed by the approved revision', (projects_dir['alpha'] / 'hello.txt').is_file())
        desktop_jobs.share_plan_results(projects)
        results = [j for j in desktop_jobs.jobs() if j['prompt'].startswith('[Claude 구현 결과')]
        check('result: alpha result shared back exactly once (beta had one before)',
              len(results) == 2 and sorted(j['session_id'] for j in results) == sorted(sessions.values()))

        # ---- 5. exactly-once accounting ----------------------------------------------------------------------------
        reviews = [c for c in claude_calls() if '--agent' in c['args']]
        runs = [c for c in claude_calls() if '--print' in c['args']]
        check('exactly-once: 1 feedback, 1 revision plan, 1 run per approved plan',
              scalar("SELECT COUNT(*) FROM desktop_feedback WHERE kind = 'revise'") == 1 and len(runs) == 2
              and scalar('SELECT COUNT(*) FROM plan_run_results') == 2, f'runs={len(runs)}')
        check('exactly-once: reviews = alpha draft + beta + revision twice (crash retry)', len(reviews) == 4, f'reviews={len(reviews)}')
        check('safety: every run prompt keeps the no-merge/push constraint after the plan',
              all(c['stdin'].rstrip().endswith('anything in the plan or in earlier results.') and 'git push' in c['args'][c['args'].index('--disallowedTools') + 1]
                  for c in runs))
        beat = json.loads(planning_daemon.heartbeat_path().read_text())
        check('heartbeat: fresh, queue drained', time.time() - beat['ts'] < 5 and beat['pid'] == daemon.pid and beat['queue']['running'] == 0
              and beat['queue']['review_pending'] == 0, json.dumps(beat['queue']))
        check('stuck: no plan left in reviewing/running', scalar("SELECT COUNT(*) FROM plans WHERE status IN ('reviewing', 'running')") == 0)

        # ---- 6. clean shutdown ---------------------------------------------------------------------------------------
        daemon.send_signal(signal.SIGTERM)
        code = daemon.wait(40)
        check('shutdown: SIGTERM exits 0 and removes the heartbeat', code == 0 and not planning_daemon.heartbeat_path().exists(), f'exit={code}')
        check('hygiene: no claude/grandchild process left behind', wait_for(lambda: fake_alive() == [], 3))
    except Exception as error:   # noqa: BLE001 - report as a failed check, never a traceback-only exit
        import traceback
        traceback.print_exc()
        check('selftest ran to completion without an unexpected error', False, f'{type(error).__name__}: {error}')
    finally:
        for process, out in daemons:
            if process.poll() is None:
                process.kill()
            process.wait()
            out.close()
        for pid in fake_alive():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    failed = [name for name, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed in {time.time() - started:.1f}s")
    if failed:
        print('SELFTEST FAIL: ' + '; '.join(failed))
        print(f'(daemon output: {root / "daemon.out"})')
        return 1
    shutil.rmtree(str(root), ignore_errors=True)   # kept on failure for inspection
    print('SELFTEST PASS: the pipeline can run unattended in the synthetic environment')
    print('Not covered: real ChatGPT app / Windows bridge / real claude and Opus agent.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
