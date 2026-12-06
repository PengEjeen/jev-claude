"""Tiny watchdog for the Agent Monitor: keeps server.py and planning_daemon.py running (stdlib only, pidfile based).

Started by `start-monitor.sh up`. A crashed service is restarted with exponential backoff (1 s, 2 s, ... capped at 60 s).
A service that keeps dying right after it starts (MAX_RAPID times in a row) is given up on loudly: an ERROR in
supervisor.log, a supervisor.failed file and a non-zero exit when nothing is left to supervise. Child output goes through
a size-capped rotating log (no unbounded server.log/daemon.log). `down` sends SIGTERM to this process, which stops both
children (SIGTERM, then SIGKILL after a grace period) and removes its pidfiles. Never uses pkill; only pids it spawned.
"""
import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKOFF_BASE = float(os.environ.get('JEV_SUP_BACKOFF_BASE', 1))
BACKOFF_CAP = float(os.environ.get('JEV_SUP_BACKOFF_CAP', 60))
STABLE_SECONDS = float(os.environ.get('JEV_SUP_STABLE_SECONDS', 120))   # ran this long => the crash counter resets
MAX_RAPID = int(os.environ.get('JEV_SUP_MAX_RAPID', 6))
STOP_GRACE = float(os.environ.get('JEV_SUP_STOP_GRACE', 45))
LOG_BYTES = int(os.environ.get('JEV_SUP_LOG_BYTES', 5 * 1024 * 1024))
LOG_KEEP = 3


def log(message, stream=None):
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} supervisor {message}\n"
    (stream or sys.stdout).write(line)
    (stream or sys.stdout).flush()


class RotatingLog:
    """Append-only byte log that rotates name -> name.1 -> name.2 ... at LOG_BYTES, keeping LOG_KEEP old files."""

    def __init__(self, path, limit=LOG_BYTES, keep=LOG_KEEP):
        self.path, self.limit, self.keep = Path(path), limit, keep
        self.lock = threading.Lock()
        self.stream = open(str(self.path), 'ab')
        self.size = self.stream.tell()

    def rotate(self):
        self.stream.close()
        for index in range(self.keep, 0, -1):
            source = self.path if index == 1 else self.path.with_name(f'{self.path.name}.{index - 1}')
            if source.exists():
                os.replace(str(source), str(self.path.with_name(f'{self.path.name}.{index}')))
        self.stream = open(str(self.path), 'ab')
        self.size = 0

    def write(self, data):
        with self.lock:
            if self.size and self.size + len(data) > self.limit:
                self.rotate()
            self.stream.write(data)
            self.stream.flush()
            self.size += len(data)

    def close(self):
        with self.lock:
            self.stream.close()


class Service:
    def __init__(self, name, argv, state_dir, cwd=HERE):
        self.name, self.argv, self.cwd = name, argv, str(cwd)
        self.pidfile = state_dir / f'{name}.pid'
        self.log = RotatingLog(state_dir / f'{name}.log')
        self.process = None
        self.started = 0.0
        self.rapid = 0
        self.next_start = 0.0
        self.gave_up = False
        self.restarts = 0

    def spawn(self):
        self.process = subprocess.Popen(self.argv, cwd=self.cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, start_new_session=True)
        self.started = time.monotonic()
        self.pidfile.write_text(f'{self.process.pid}\n')
        threading.Thread(target=self.pump, args=(self.process,), daemon=True).start()
        log(f'{self.name} started pid={self.process.pid}')

    def pump(self, process):
        try:
            while True:
                chunk = process.stdout.read1(65536)
                if not chunk:
                    break
                self.log.write(chunk)
        finally:
            process.stdout.close()   # one pipe per (re)start: never leak the read end

    def terminate(self, grace):
        process = self.process
        if process is None or process.poll() is not None:
            return
        for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 5)):
            try:
                os.killpg(process.pid, sig)
            except OSError:
                break
            try:
                process.wait(wait)
                break
            except subprocess.TimeoutExpired:
                continue
        try:
            os.killpg(process.pid, signal.SIGKILL)   # stragglers in the group
        except OSError:
            pass
        process.wait()


class Supervisor:
    def __init__(self, state_dir, services):
        self.state_dir = Path(state_dir)
        self.services = services
        self.stop = threading.Event()

    def write_status(self):
        payload = {'pid': os.getpid(), 'ts': time.time(), 'services': {
            s.name: {'pid': s.process.pid if s.process and s.process.poll() is None else None, 'restarts': s.restarts,
                     'rapid_crashes': s.rapid, 'gave_up': s.gave_up} for s in self.services}}
        temporary = self.state_dir / 'supervisor.status.json.tmp'
        temporary.write_text(json.dumps(payload))
        os.replace(str(temporary), str(self.state_dir / 'supervisor.status.json'))

    def give_up(self, service, code):
        service.gave_up = True
        message = (f'ERROR: {service.name} crashed {service.rapid} times in a row (last exit {code}); NOT restarting it again. '
                   f'Fix the cause (see {service.log.path}), then run `start-monitor.sh down && start-monitor.sh up`.')
        log(message)
        log(message, sys.stderr)
        marker = self.state_dir / 'supervisor.failed'
        try:
            existing = json.loads(marker.read_text()) if marker.exists() else {}
        except ValueError:
            existing = {}
        existing[service.name] = {'ts': time.time(), 'exit': code, 'crashes': service.rapid, 'log': str(service.log.path)}
        marker.write_text(json.dumps(existing))

    def step(self):
        """One supervision pass; returns False once nothing is left to supervise."""
        now = time.monotonic()
        live = False
        for service in self.services:
            if service.gave_up:
                continue
            live = True
            process = service.process
            if process is None:
                if now >= service.next_start:
                    service.spawn()
                continue
            code = process.poll()
            if code is None:
                if service.rapid and now - service.started >= STABLE_SECONDS:
                    service.rapid = 0   # it has been healthy for a while: forgive earlier crashes
                continue
            lifetime = now - service.started
            service.rapid = 1 if lifetime >= STABLE_SECONDS else service.rapid + 1
            service.process = None
            service.restarts += 1
            try:
                service.pidfile.unlink()
            except OSError:
                pass
            if service.rapid >= MAX_RAPID:
                self.give_up(service, code)
                continue
            delay = min(BACKOFF_BASE * 2 ** (service.rapid - 1), BACKOFF_CAP)
            service.next_start = now + delay
            log(f'{service.name} exited code={code} after {lifetime:.1f}s; restart in {delay:.0f}s (crash {service.rapid}/{MAX_RAPID})')
        self.write_status()
        return live

    def run(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: self.stop.set())
        log(f'started pid={os.getpid()} services={",".join(s.name for s in self.services)}')
        code = 0
        try:
            while not self.stop.is_set():
                if not self.step():
                    log('ERROR: every service was given up on; exiting', sys.stderr)
                    code = 3
                    break
                self.stop.wait(0.5)
        finally:
            log('stopping services')
            threads = [threading.Thread(target=service.terminate, args=(STOP_GRACE,)) for service in reversed(self.services)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            for service in self.services:
                try:
                    service.pidfile.unlink()
                except OSError:
                    pass
                service.log.close()
            try:
                (self.state_dir / 'supervisor.status.json').unlink()
            except OSError:
                pass
            log('stopped')
        return code


def acquire(state_dir):
    descriptor = os.open(str(state_dir / 'watchdog.lock'), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        return None
    (state_dir / 'watchdog.pid').write_text(f'{os.getpid()}\n')
    return descriptor


def main(argv=None):
    parser = argparse.ArgumentParser(description='Keep server.py and planning_daemon.py running.')
    parser.add_argument('--state-dir', required=True)
    parser.add_argument('--port', default='8765')
    parser.add_argument('daemon_args', nargs='*', help='extra arguments for planning_daemon.py (e.g. --project a=/path)')
    args = parser.parse_args(argv)
    state_dir = Path(args.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = acquire(state_dir)
    if lock is None:
        print('Another supervisor is already running.', file=sys.stderr)
        return 1
    try:
        (state_dir / 'supervisor.failed').unlink()
    except OSError:
        pass
    services = [Service('server', [sys.executable, 'server.py', '--port', args.port], state_dir),
                Service('daemon', [sys.executable, 'planning_daemon.py', *args.daemon_args], state_dir)]
    try:
        return Supervisor(state_dir, services).run()
    finally:
        try:
            (state_dir / 'watchdog.pid').unlink()
        except OSError:
            pass


if __name__ == '__main__':
    raise SystemExit(main())
