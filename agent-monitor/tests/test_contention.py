"""Probe 1: server.py, the daemon and the MCP server all write the same SQLite file from separate processes."""
import multiprocessing
import os
import random
import signal
import sqlite3
import time
import unittest
import uuid

import support
import desktop_jobs
import planning_daemon
import planning_queue

planning_daemon.log = lambda message: None
CONTEXT = multiprocessing.get_context('fork')
DURATION = 2.5


def hammer(kind, seed, deadline, projects, session):
    """One competing process. Returns a list of unexpected error strings."""
    random.seed(seed)
    errors = []
    count = 0
    while time.time() < deadline:
        count += 1
        try:
            if kind == 'submit':   # MCP server: submit_plan + plan_status
                planning_queue.save_plan('p', projects['p'], 't%d' % random.randrange(10**9), 'spec %s' % uuid.uuid4(), status='review-pending')
                planning_queue.plan_status(str(uuid.uuid4()))
            elif kind == 'review':   # daemon: claim + review (fake claude) + feedback + recovery
                with planning_queue.database() as connection:
                    row = connection.execute("SELECT id FROM plans WHERE status = 'review-pending' ORDER BY RANDOM() LIMIT 1").fetchone()
                if row:
                    try:
                        planning_queue.do_review(row['id'])
                    except SystemExit:
                        pass   # lost the claim race: expected
                desktop_jobs.queue_revision_feedback(projects)
                planning_daemon.recover_stale()
                planning_daemon.queue_counts()
            elif kind == 'bridge':   # server.py in control mode: jobs(), claim, deliver, reply
                desktop_jobs.jobs()
                chat = _chat(session)
                claimed = desktop_jobs.claim_job([chat])
                if claimed:
                    desktop_jobs.finish_delivery(claimed['id'], 'sent', '')
                    desktop_jobs.save_reply(claimed['id'], 'revised spec %s' % uuid.uuid4())
                desktop_jobs.share_plan_results(projects)
            elif kind == 'plans':   # dashboard polling
                planning_queue.plan_summaries()
        except Exception as error:   # noqa: BLE001 - every exception here is a finding
            errors.append('%s: %s: %s' % (kind, type(error).__name__, error))
    return errors


def _chat(session):
    with planning_queue.database() as connection:
        return connection.execute('SELECT chat FROM desktop_sessions WHERE id = ?', (session,)).fetchone()['chat']


def _worker(args):
    return hammer(*args)


class Contention(support.StateCase):
    def test_four_process_roles_hammering_one_database(self):
        os.environ['JEV_POLL_SECONDS'] = '1'
        projects = {'p': str(self.project)}
        session = desktop_jobs.create_session('p', 'p')
        # seed desktop plans that Opus will send back so the feedback/reply path is exercised under load
        os.environ['FAKE_REVISE_IF'] = 'DRAFT'
        for number in range(6):
            job = desktop_jobs.create_job(session, 'plan %d' % number, projects)
            with planning_queue.database() as connection:
                connection.execute("UPDATE desktop_jobs SET status = 'sent' WHERE id = ?", (job,))
            desktop_jobs.register_spec(job, 'DRAFT spec %d' % number, projects)
        deadline = time.time() + DURATION
        roles = ['submit', 'submit', 'review', 'review', 'bridge', 'bridge', 'plans']
        with CONTEXT.Pool(len(roles)) as pool:
            results = pool.map(_worker, [(role, index, deadline, projects, session) for index, role in enumerate(roles)])
        errors = [error for result in results for error in result]
        self.assertEqual(errors, [], errors[:5])

        # quiescence: drain what is left, then check invariants
        daemon = planning_daemon.Daemon(projects)
        for _ in range(6):
            daemon.run_once()
            self.drain(daemon)
        with planning_queue.database() as connection:
            rows = [dict(row) for row in connection.execute('SELECT * FROM plans')]
            attempts = {row['plan_id']: row['count'] for row in connection.execute("SELECT * FROM plan_attempts WHERE kind = 'review'")}
        self.assertGreater(len(rows), 20)
        self.assertEqual([r['id'] for r in rows if r['status'] in ('reviewing', 'running')], [], 'stuck in-progress plans')
        review_calls = [c for c in self.claude_calls() if '--agent' in c['args']]
        self.assertEqual(sum(attempts.values()), len(review_calls), 'a claim without a claude call or the reverse (torn/duplicated)')
        self.assertTrue(all(count == 1 for count in attempts.values()), 'a plan was claimed more than once')
        for row in rows:   # state is consistent: a verdict implies a review text, owners are cleared
            if row['status'] in ('reviewed', 'needs-revision'):
                self.assertTrue(row['review'] and row['verdict'], row['id'])
            self.assertIsNone(row['owner'], row['id'])
        with planning_queue.database() as connection:
            fed = connection.execute('SELECT COUNT(*) FROM desktop_feedback WHERE kind = ?', ('revise',)).fetchone()[0]
            jobs = connection.execute('SELECT COUNT(*) FROM desktop_feedback f JOIN desktop_jobs j ON j.id = f.job_id').fetchone()[0]
        self.assertEqual(fed, jobs)

    def test_only_one_process_wins_a_claim(self):
        os.environ.update(FAKE_MODE='slow', FAKE_SLEEP='1')
        plan = self.plan()
        with CONTEXT.Pool(5) as pool:
            outcomes = pool.map(_claim, [plan] * 5)
        self.assertEqual(sorted(outcomes), ['APPROVE'] + ['lost'] * 4)
        self.assertEqual(len([c for c in self.claude_calls() if '--agent' in c['args']]), 1)
        self.assertEqual(planning_queue.attempt_info(plan, 'review')[0], 1)

    def test_first_start_schema_race_on_an_old_database(self):
        path = planning_queue.state_file()
        path.parent.mkdir(parents=True, mode=0o700)
        connection = sqlite3.connect(str(path))   # the schema as shipped before reviews existed
        connection.execute('''CREATE TABLE plans (id TEXT PRIMARY KEY, project TEXT NOT NULL, cwd TEXT NOT NULL, title TEXT NOT NULL,
            specification TEXT NOT NULL, fingerprint TEXT UNIQUE NOT NULL, status TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL)''')
        connection.execute("INSERT INTO plans VALUES ('old', 'p', '/x', 't', 's', 'f', 'queued', 1, 1)")
        connection.commit()
        connection.close()
        with CONTEXT.Pool(8) as pool:
            results = pool.map(_first_touch, range(8))
        self.assertEqual(results, [None] * 8)
        connection = sqlite3.connect(str(path))
        columns = [row[1] for row in connection.execute('PRAGMA table_info(plans)')]
        self.assertEqual(len(columns), len(set(columns)))
        self.assertIn('owner', columns)
        self.assertEqual(connection.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
        self.assertEqual(connection.execute("SELECT status FROM plans WHERE id = 'old'").fetchone()[0], 'queued')
        connection.close()

    def test_killed_writer_leaves_no_torn_state_and_releases_the_lock(self):
        self.plan()   # create the database
        ready = CONTEXT.Event()
        child = CONTEXT.Process(target=_die_mid_transaction, args=(ready, str(self.project)))
        child.start()
        self.assertTrue(ready.wait(10))
        os.kill(child.pid, signal.SIGKILL)
        child.join(10)
        started = time.time()
        planning_queue.save_plan('p', str(self.project), 'after', 'spec after', status='review-pending')
        self.assertLess(time.time() - started, 5)
        with planning_queue.database() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM plans WHERE title = 'torn'").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM plan_attempts WHERE plan_id = 'torn'").fetchone()[0], 0)

    def test_busy_timeout_is_set_on_every_connection(self):
        with planning_queue.database() as connection:
            self.assertGreaterEqual(connection.execute('PRAGMA busy_timeout').fetchone()[0], 30000)
            self.assertEqual(connection.execute('PRAGMA journal_mode').fetchone()[0], 'wal')


def _claim(plan):
    try:
        return planning_queue.do_review(plan)[0]
    except SystemExit:
        return 'lost'


def _first_touch(_):
    try:
        planning_queue.save_plan('p', '/x', 'new', 'spec', status='review-pending')
    except Exception as error:   # noqa: BLE001
        return repr(error)
    return None


def _die_mid_transaction(ready, cwd):
    with planning_queue.database() as connection:
        connection.execute('BEGIN IMMEDIATE')
        connection.execute("INSERT INTO plans (id, project, cwd, title, specification, fingerprint, status, created, updated) "
                           "VALUES ('torn', 'p', ?, 'torn', 's', 'torn-fp', 'review-pending', 1, 1)", (cwd,))
        planning_queue.bump_attempt(connection, 'torn', 'review')
        ready.set()
        time.sleep(60)


if __name__ == '__main__':
    unittest.main()
