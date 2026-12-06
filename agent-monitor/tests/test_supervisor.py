"""Probes 6 and 7: resource hygiene of start-monitor.sh and the watchdog (supervisor.py)."""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import support
import supervisor
import planning_queue

ROOT = Path(__file__).resolve().parents[1]


def wait_for(check, timeout=20, interval=0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if check():
            return True
        time.sleep(interval)
    return bool(check())


class SupervisorUnit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='supervisor-test-')
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name)
        saved = (supervisor.BACKOFF_BASE, supervisor.BACKOFF_CAP, supervisor.STABLE_SECONDS, supervisor.MAX_RAPID, supervisor.STOP_GRACE)
        self.addCleanup(lambda: (setattr(supervisor, 'BACKOFF_BASE', saved[0]), setattr(supervisor, 'BACKOFF_CAP', saved[1]),
                                 setattr(supervisor, 'STABLE_SECONDS', saved[2]), setattr(supervisor, 'MAX_RAPID', saved[3]),
                                 setattr(supervisor, 'STOP_GRACE', saved[4])))
        supervisor.BACKOFF_BASE, supervisor.BACKOFF_CAP, supervisor.STABLE_SECONDS, supervisor.MAX_RAPID, supervisor.STOP_GRACE = 0.05, 0.4, 30, 5, 3
        self.logs = []
        self._log = supervisor.log
        supervisor.log = lambda message, stream=None: self.logs.append(message)
        self.addCleanup(setattr, supervisor, 'log', self._log)

    def service(self, name, code):
        return supervisor.Service(name, [sys.executable, '-c', code], self.state)

    def test_crash_loop_backs_off_exponentially_then_gives_up_loudly(self):
        crasher = self.service('crasher', 'import sys; print("dying"); sys.exit(7)')
        stable = self.service('stable', 'import time; time.sleep(600)')
        sup = supervisor.Supervisor(self.state, [crasher, stable])
        # run() installs signal handlers (main thread only), so drive step() directly
        started = time.time()
        pids = []
        try:
            while time.time() - started < 15 and not crasher.gave_up:
                sup.step()
                if stable.process and stable.process.pid not in pids:
                    pids.append(stable.process.pid)
                time.sleep(0.05)
            self.assertTrue(crasher.gave_up)
            self.assertEqual(crasher.rapid, supervisor.MAX_RAPID)
            delays = [float(line.split('restart in ')[1].split('s')[0]) for line in self.logs if 'restart in' in line]
            self.assertEqual(len(delays), supervisor.MAX_RAPID - 1)
            self.assertEqual(delays, sorted(delays))                         # non-decreasing backoff
            self.assertLessEqual(max(delays), supervisor.BACKOFF_CAP + 1)    # capped
            self.assertTrue(any('ERROR' in line and 'NOT restarting' in line for line in self.logs))
            failed = json.loads((self.state / 'supervisor.failed').read_text())
            self.assertEqual(failed['crasher']['exit'], 7)
            self.assertEqual(pids, [stable.process.pid])                     # the healthy service was left alone
            self.assertIn(b'dying', (self.state / 'crasher.log').read_bytes())
            self.assertEqual(int((self.state / 'stable.pid').read_text()), stable.process.pid)
        finally:
            stable.terminate(2)
            crasher.log.close()
            stable.log.close()
        self.assertIsNotNone(stable.process.poll())

    def test_everything_given_up_ends_the_supervisor(self):
        sup = supervisor.Supervisor(self.state, [self.service('a', 'import sys; sys.exit(1)')])
        started = time.time()
        while sup.step() and time.time() - started < 15:
            time.sleep(0.05)
        self.assertTrue(sup.services[0].gave_up)
        self.assertFalse(sup.step())

    def test_healthy_run_resets_the_crash_counter(self):
        supervisor.STABLE_SECONDS = 0.3
        service = self.service('flaky', 'import time, sys; time.sleep(0.4); sys.exit(1)')
        sup = supervisor.Supervisor(self.state, [service])
        started = time.time()
        try:
            while time.time() - started < 3.5:
                sup.step()
                time.sleep(0.05)
            self.assertFalse(service.gave_up)      # each crash came after a "stable" period, so it never accumulates
            self.assertGreaterEqual(service.restarts, 2)
        finally:
            service.terminate(2)
            service.log.close()

    def test_log_is_rotated_and_bounded(self):
        log = supervisor.RotatingLog(self.state / 'x.log', limit=1000, keep=2)
        for _ in range(200):
            log.write(b'y' * 100)
        log.close()
        files = sorted(path.name for path in self.state.glob('x.log*'))
        self.assertEqual(files, ['x.log', 'x.log.1', 'x.log.2'])
        self.assertLessEqual(sum(path.stat().st_size for path in self.state.glob('x.log*')), 3 * 1100)

    def test_stop_terminates_a_term_ignoring_child_and_its_group(self):
        code = ('import signal, subprocess, time; signal.signal(signal.SIGTERM, signal.SIG_IGN);'
                'subprocess.Popen(["sleep", "300"]); time.sleep(300)')
        service = self.service('stubborn', code)
        service.spawn()
        time.sleep(0.5)
        group = service.process.pid
        supervisor.STOP_GRACE = 0.3
        service.terminate(0.3)
        self.assertIsNotNone(service.process.poll())
        self.assertFalse(planning_queue.group_alive(group))
        service.log.close()


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class ShellLauncher(unittest.TestCase):
    """The real start-monitor.sh with the real server.py and daemon, on a throwaway state dir and port."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='monitor-sh-test-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.fake = root / 'fake-claude'
        support.install_fake(self.fake)
        self.env = dict(os.environ, XDG_STATE_HOME=str(root / 'state'), JEV_MONITOR_PORT=str(free_port()), JEV_CLAUDE_BIN=str(self.fake),
                        FAKE_CLAUDE_LOG=str(root / 'calls'), JEV_SUP_BACKOFF_BASE='0.2', JEV_SUP_STOP_GRACE='20')
        self.state = root / 'state' / 'jev-agent-monitor'
        self.addCleanup(self.cleanup)

    def sh(self, *args, **kwargs):
        return subprocess.run(['bash', str(ROOT / 'start-monitor.sh'), *args], cwd='/', env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True, timeout=120, **kwargs)

    def pid(self, name):
        try:
            return int((self.state / f'{name}.pid').read_text())
        except (OSError, ValueError):
            return None

    def cleanup(self):   # only pids this test's launcher recorded
        for name in ('watchdog', 'server', 'daemon'):
            pid = self.pid(name)
            if pid and planning_queue.proc_start(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass

    def test_concurrent_up_stale_pidfile_crash_restart_and_down(self):
        self.state.mkdir(parents=True, mode=0o700)
        bystander = subprocess.Popen(['sleep', '120'])
        self.addCleanup(bystander.kill)
        (self.state / 'server.pid').write_text(f'{bystander.pid}\n')   # stale pidfile whose pid now belongs to something else
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.sh('up'))) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([r.returncode for r in results], [0, 0], [r.stdout for r in results])
        self.assertEqual(sum('watchdog started' in r.stdout for r in results), 1)      # exactly one watchdog
        self.assertEqual(sum('already running' in r.stdout for r in results), 1)
        self.assertIsNone(bystander.poll(), 'start-monitor.sh signalled a process that is not ours')
        watchdog, server, daemon = self.pid('watchdog'), self.pid('server'), self.pid('daemon')
        self.assertEqual(len({watchdog, server, daemon}), 3)
        self.assertIn('watchdog running', self.sh('status').stdout)

        os.kill(server, signal.SIGKILL)                     # crash: the watchdog brings it back
        self.assertTrue(wait_for(lambda: self.pid('server') not in (None, server) and planning_queue.proc_start(self.pid('server'))))
        os.kill(daemon, signal.SIGKILL)
        self.assertTrue(wait_for(lambda: self.pid('daemon') not in (None, daemon) and planning_queue.proc_start(self.pid('daemon'))))
        self.assertTrue(wait_for(lambda: (self.state / 'daemon.heartbeat.json').exists()))

        server, daemon = self.pid('server'), self.pid('daemon')
        started = time.time()
        down = self.sh('down')
        self.assertEqual(down.returncode, 0, down.stdout)
        self.assertLess(time.time() - started, 60)
        for pid in (watchdog, server, daemon):
            self.assertFalse(planning_queue.proc_start(pid), f'pid {pid} survived down')
        self.assertIsNone(bystander.poll())
        self.assertEqual([self.pid(n) for n in ('watchdog', 'server', 'daemon')], [None] * 3)
        self.assertIn('watchdog stopped', self.sh('status').stdout)

    def test_down_while_up_is_starting_leaves_nothing_behind(self):
        up = subprocess.Popen(['bash', str(ROOT / 'start-monitor.sh'), 'up'], cwd='/', env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True)
        time.sleep(0.05)
        down = self.sh('down')
        up.communicate(timeout=60)
        self.assertEqual(down.returncode, 0, down.stdout)
        # whichever won the lock first, the end state is consistent: either never started, or fully stopped by down
        if self.sh('status').stdout.count('running'):   # up ran after down: it is a clean, complete start; stop it
            self.assertEqual(self.sh('down').returncode, 0)
        self.assertNotIn('running', self.sh('status').stdout)

    def test_supervisor_failure_is_loud_in_status(self):
        self.state.mkdir(parents=True, mode=0o700)
        env = dict(self.env, JEV_MONITOR_PORT=str(free_port()), JEV_SUP_MAX_RAPID='2', JEV_SUP_BACKOFF_BASE='0.05', JEV_UP_WAIT='3')
        # occupy the port so server.py cannot bind: it crashes at once, repeatedly
        blocker = socket.socket()
        blocker.bind(('127.0.0.1', int(env['JEV_MONITOR_PORT'])))
        blocker.listen(1)
        self.addCleanup(blocker.close)
        self.env = env
        self.sh('up')
        self.assertTrue(wait_for(lambda: (self.state / 'supervisor.failed').exists(), 30))
        self.assertIn('GAVE UP', self.sh('status').stdout)
        self.assertEqual(self.sh('down').returncode, 0)


if __name__ == '__main__':
    unittest.main()
