"""Shared fixtures: isolated XDG_STATE_HOME, a throwaway git repo and a fake `claude` executable."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import planning_queue  # noqa: E402

FAKE_SOURCE = Path(__file__).with_name('fake_claude.py')


def install_fake(path):
    path.write_text('#!%s\n' % sys.executable + FAKE_SOURCE.read_text())
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class StateCase(unittest.TestCase):
    """Fresh state dir, fresh git project and fake claude for every test; real state is never touched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='agent-monitor-test-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.project = root / 'project'
        self.other = root / 'other'
        for path in (self.project, self.other):
            path.mkdir()
            self.git(path, 'init', '-q')
            (path / 'README').write_text('init\n')
            self.git(path, 'add', '.')
            self.git(path, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'init')
        self.fake = root / 'fake-claude'
        install_fake(self.fake)
        self.calls = root / 'calls.jsonl'
        self.pids = root / 'fake-pids'
        env = {'XDG_STATE_HOME': str(root / 'state'), 'JEV_CLAUDE_BIN': str(self.fake), 'FAKE_CLAUDE_LOG': str(self.calls), 'JEV_KILL_GRACE': '0.3',
               'FAKE_PIDS': str(self.pids)}
        saved = {key: os.environ.get(key) for key in list(env) + [
            'JEV_AUTORUN', 'JEV_STALE_SECONDS', 'FAKE_REVIEW', 'FAKE_CLAUDE_FAIL', 'FAKE_WRITE', 'FAKE_DENY', 'FAKE_MODE',
            'FAKE_SLEEP', 'FAKE_SLOW_IF', 'FAKE_REVISE_IF', 'JEV_REVIEW_TIMEOUT', 'JEV_RUN_TIMEOUT', 'JEV_MAX_OUTPUT_MB',
            'JEV_POLL_SECONDS', 'JEV_AUTOREVISE', 'JEV_KILL_GRACE', 'FAKE_ONCE']}
        for key in saved:
            os.environ.pop(key, None)
        os.environ.update(env)
        self.addCleanup(self.restore, saved)

    @staticmethod
    def restore(saved):
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    @staticmethod
    def git(cwd, *args):
        subprocess.run(['git', *args], cwd=str(cwd), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def plan(self, status='review-pending', project='p', cwd=None, title='Add hello', spec='Create hello.txt containing hi.'):
        return planning_queue.save_plan(project, str(cwd or self.project), title, spec, status=status)['id']

    def row(self, plan_id):
        with planning_queue.database() as connection:
            return dict(connection.execute('SELECT * FROM plans WHERE id = ?', (plan_id,)).fetchone())

    def results(self, plan_id):
        with planning_queue.database() as connection:
            return [dict(r) for r in connection.execute('SELECT * FROM plan_run_results WHERE plan_id = ? ORDER BY updated', (plan_id,))]

    def claude_calls(self):
        if not self.calls.is_file():
            return []
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    @staticmethod
    def drain(daemon):
        for thread, _ in list(daemon.inflight.values()):
            thread.join(60)
        daemon.finish_threads()
