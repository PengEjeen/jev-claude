"""Stand-in for the `claude` CLI (support.py installs it as an executable; tests and selftest drive it by environment).

FAKE_CLAUDE_LOG   jsonl file: one line per call (args, cwd, stdin)
FAKE_PIDS         file: every fake pid (and grandchild pid) is appended, so tests can prove nothing is left behind
FAKE_REVIEW       review reply (default approves);  FAKE_REVISE_IF: if this text is in the prompt, reply REVISE instead
FAKE_CLAUDE_FAIL  exit 3;  FAKE_WRITE=0 do not touch the checkout;  FAKE_DENY=1 report a permission denial
FAKE_MODE         hang | stubborn | huge | badutf8 | slow   (FAKE_SLEEP seconds for slow)
FAKE_SLOW_IF      only be slow/hang when this text is in the prompt
FAKE_ONCE         path of a flag file: misbehave on the first call only
"""
import json
import os
import signal
import subprocess
import sys
import time

args = sys.argv[1:]
stdin = sys.stdin.buffer.read().decode('utf-8', 'replace')
with open(os.environ['FAKE_CLAUDE_LOG'], 'a') as log:
    log.write(json.dumps({'args': args, 'cwd': os.getcwd(), 'stdin': stdin}) + '\n')
pids = os.environ.get('FAKE_PIDS')
if pids:
    with open(pids, 'a') as out:
        out.write('%d\n' % os.getpid())
if os.environ.get('FAKE_CLAUDE_FAIL'):
    sys.stderr.write('boom')
    sys.exit(3)

mode = os.environ.get('FAKE_MODE', '')
if os.environ.get('FAKE_SLOW_IF') and os.environ['FAKE_SLOW_IF'] not in stdin:
    mode = ''
once = os.environ.get('FAKE_ONCE')   # misbehave only on the first call that reaches this point (flag file marks it)
if once and mode:
    if os.path.exists(once):
        mode = ''
    else:
        open(once, 'w').close()
if mode in ('hang', 'stubborn'):
    if mode == 'stubborn':   # ignores SIGTERM and leaves a grandchild behind: only a group SIGKILL cleans this up
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        child = subprocess.Popen(['sleep', '300'])
        if pids:
            with open(pids, 'a') as out:
                out.write('%d\n' % child.pid)
    time.sleep(300)
if mode == 'huge':
    chunk = b'x' * 65535 + b'\n'
    try:
        for _ in range(900):   # ~59 MB
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()
    except OSError:
        pass
    time.sleep(300)
if mode == 'slow':
    time.sleep(float(os.environ.get('FAKE_SLEEP', '3')))

if '--agent' in args:
    reply = os.environ.get('FAKE_REVIEW', 'Looks fine.\nVERDICT: APPROVE')
    revise_if = os.environ.get('FAKE_REVISE_IF')
    if revise_if and revise_if in stdin:
        reply = 'Needs work: %s\nVERDICT: REVISE' % revise_if
    if mode == 'badutf8':
        sys.stdout.buffer.write(b'caf\xe9 \xff\xfe broken bytes \x80\n')
    sys.stdout.write(reply)
else:
    if os.environ.get('FAKE_WRITE', '1') == '1':
        with open('hello.txt', 'w') as out:
            out.write('hi\n')
    denials = [{'tool_name': 'Write'}] if os.environ.get('FAKE_DENY') else []
    if mode == 'badutf8':   # raw invalid UTF-8 inside an otherwise valid JSON document
        sys.stdout.buffer.write(b'{"type": "result", "is_error": false, "result": "caf\xe9 \xff done", "permission_denials": []}\n')
    else:
        print(json.dumps({'type': 'result', 'is_error': False, 'result': 'implemented', 'permission_denials': denials}))
