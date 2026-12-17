"""Runs a command and, on TERM, INT or HUP, stops everything it started. Used by codex-task.sh.

This process is a "child subreaper": a descendant whose parent exits is handed to it, not to
init. So walking its descendants finds every process the command started, whatever that process
did to its environment, process group or session. It stays in the caller's process group, so a
caller that kills the group still reaches it and the command.

Limits (Linux only): if this process is itself killed with SIGKILL, only processes still in the
killed group die with it. Work handed to an existing daemon (docker, systemd-run) is not a
descendant. Background processes left by a command that exits normally are not stopped.
"""
import ctypes
import os
import signal
import subprocess
import sys
import time

PR_SET_CHILD_SUBREAPER = 36
TERM_GRACE, KILL_GRACE = 3, 2   # together below the callers' own escalation to SIGKILL


def descendants():
    children = {}
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            with open(f'/proc/{name}/stat', 'rb') as stat:
                state, parent = stat.read().rsplit(b')', 1)[1].split()[:2]
        except OSError:
            continue   # it exited while we were looking
        if state != b'Z':
            children.setdefault(int(parent), []).append(int(name))
    found, pending = [], [os.getpid()]
    while pending:
        for pid in children.get(pending.pop(), []):
            found.append(pid)
            pending.append(pid)
    return found


def send(pids, signum):
    for pid in pids:
        try:
            os.kill(pid, signum)
        except (ProcessLookupError, PermissionError):
            pass


def reap():
    try:
        while os.waitpid(-1, os.WNOHANG)[0]:
            pass
    except ChildProcessError:
        pass


def stop():
    send(descendants(), signal.SIGTERM)
    deadline = time.monotonic() + TERM_GRACE
    while descendants() and time.monotonic() < deadline:
        reap()
        time.sleep(0.05)
    # Look again on every pass: a process can start another while it is shutting down.
    deadline = time.monotonic() + KILL_GRACE
    while time.monotonic() < deadline:
        left = descendants()
        if not left:
            break
        send(left, signal.SIGKILL)
        time.sleep(0.05)
        reap()


def main():
    ctypes.CDLL(None).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)
    requested = []
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, lambda *_: requested.append(True))
    command = subprocess.Popen(sys.argv[1:])
    while not requested:
        pid, status = os.waitpid(-1, os.WNOHANG)
        if pid == command.pid:
            return 128 + os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)
        if not pid:
            time.sleep(0.05)
    stop()
    return 128 + signal.SIGTERM


if __name__ == '__main__':
    sys.exit(main())
