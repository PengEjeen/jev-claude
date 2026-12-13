import re

from .records import Record

_DURATION = re.compile(r"(\d+)(ms|s)\b")


def parse_duration(token):
    """'250ms' -> 250.0, '2s' -> 2000.0 (milliseconds)."""
    m = _DURATION.search(token)
    if not m:
        raise ValueError("bad duration %r" % token)
    amount = int(m.group(1))
    return float(amount) if m.group(2) == "ms" else amount * 1000.0


def parse_line(line):
    parts = line.split()
    if len(parts) != 5:
        raise ValueError("expected 5 fields, got %d" % len(parts))
    ts, method, path, status, duration = parts
    return Record(ts, method, path, int(status), parse_duration(duration))


def parse_log(text):
    return [parse_line(l) for l in text.splitlines() if l.strip()]
