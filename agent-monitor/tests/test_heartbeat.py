"""Probe 8: daemon.heartbeat.json contract (documented in PLANNING.md; the UI reads it)."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

import support
import planning_daemon
import planning_queue
from test_crash_restart import DaemonProcessCase, wait_for

planning_daemon.log = lambda message: None
KEYS = {'pid', 'ts', 'started', 'autorun', 'autorevise', 'projects', 'queue', 'last_error', 'version'}
QUEUE_KEYS = {'review_pending', 'reviewed', 'running', 'needs_revision', 'failed_last_24h'}


def read():
    return json.loads(planning_daemon.heartbeat_path().read_text())


class HeartbeatContract(support.StateCase):
    def check_shape(self, beat):
        self.assertEqual(set(beat), KEYS)
        self.assertIsInstance(beat['pid'], int)
        self.assertIsInstance(beat['ts'], float)
        self.assertIsInstance(beat['started'], (int, float))
        self.assertIs(type(beat['autorun']), bool)
        self.assertIs(type(beat['autorevise']), bool)
        self.assertIsInstance(beat['projects'], list)
        self.assertEqual(set(beat['queue']), QUEUE_KEYS)
        self.assertTrue(all(type(value) is int for value in beat['queue'].values()))
        self.assertTrue(beat['last_error'] is None or isinstance(beat['last_error'], str))
        self.assertEqual(beat['version'], 1)

    def test_shape_location_and_values(self):
        os.environ.update(JEV_AUTORUN='0', JEV_AUTOREVISE='0')
        self.addCleanup(os.environ.pop, 'JEV_AUTORUN', None)
        self.addCleanup(os.environ.pop, 'JEV_AUTOREVISE', None)
        daemon = planning_daemon.Daemon({'p': str(self.project), 'q': str(self.other)})
        daemon.run_once()
        daemon.heartbeat()
        self.assertEqual(planning_daemon.heartbeat_path(), planning_queue.state_file().parent / 'daemon.heartbeat.json')
        beat = read()
        self.check_shape(beat)
        self.assertEqual((beat['pid'], beat['projects'], beat['autorun'], beat['autorevise']), (os.getpid(), ['p', 'q'], False, False))
        self.assertLess(abs(beat['ts'] - time.time()), 5)
        self.assertEqual(list(planning_daemon.heartbeat_path().parent.glob('*.tmp')), [])

    def test_queue_counts(self):
        self.plan(title='a')
        self.plan(title='b', status='reviewed')
        self.plan(title='c', status='running', cwd=self.other)
        sent_back = self.plan(title='d', status='needs-revision')
        answered = self.plan(title='e', status='needs-revision')
        planning_queue.save_plan('p', str(self.project), 'e2', 'revised', status='review-pending', revises=answered)
        failed_new, failed_old = self.plan(title='f', status='failed'), self.plan(title='g', status='failed')
        with planning_queue.database() as connection:
            connection.execute('UPDATE plans SET updated = ? WHERE id = ?', (time.time() - 3 * 86400, failed_old))
        counts = planning_daemon.queue_counts()
        self.assertEqual(counts, {'review_pending': 2, 'reviewed': 1, 'running': 1, 'needs_revision': 1, 'failed_last_24h': 1})
        self.assertTrue(sent_back and failed_new)

    def test_write_is_atomic_for_concurrent_readers(self):
        daemon = planning_daemon.Daemon({'p': str(self.project)})
        daemon.heartbeat()
        stop, bad = threading.Event(), []

        def reader():
            while not stop.is_set():
                try:
                    json.loads(planning_daemon.heartbeat_path().read_text())
                except (ValueError, OSError) as error:
                    bad.append(repr(error))
        threads = [threading.Thread(target=reader) for _ in range(3)]
        for thread in threads:
            thread.start()
        for _ in range(400):
            daemon.heartbeat()
        stop.set()
        for thread in threads:
            thread.join()
        self.assertEqual(bad, [])

    def test_last_error_is_reported_then_expires(self):
        daemon = planning_daemon.Daemon({'p': str(self.project)})
        daemon.note_error('boom ' + 'x' * 1000)
        daemon.heartbeat()
        self.assertTrue(read()['last_error'].startswith('boom'))
        self.assertLessEqual(len(read()['last_error']), 500)
        daemon.last_error = (time.time() - planning_daemon.ERROR_VISIBLE_SECONDS - 1, 'old')
        daemon.heartbeat()
        self.assertIsNone(read()['last_error'])


class HeartbeatFromRealDaemon(DaemonProcessCase):
    def test_ticks_continue_while_a_job_runs_and_the_file_goes_away_on_stop(self):
        os.environ.update(FAKE_MODE='slow', FAKE_SLEEP='6')
        plan = self.plan()
        daemon = self.start_daemon()
        self.assertTrue(wait_for(lambda: self.status(plan) == 'reviewing'))
        stamps = []
        for _ in range(3):
            beat = read()
            self.assertEqual(beat['pid'], daemon.pid)
            stamps.append(beat['ts'])
            time.sleep(1.1)
        self.assertGreater(stamps[-1], stamps[0])
        self.assertTrue(all(b - a < 5 for a, b in zip(stamps, stamps[1:])))
        self.assertTrue(wait_for(lambda: read()['queue']['review_pending'] == 0, 5))
        daemon.send_signal(signal.SIGTERM)
        daemon.wait(30)
        self.assertFalse(planning_daemon.heartbeat_path().exists())


if __name__ == '__main__':
    unittest.main()
