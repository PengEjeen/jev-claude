import re

from .records import Record

_DURATION = re.compile(r"(\d+(?:\.\d+)?)(ms|s)")


def parse_duration(token):
    """'250ms' -> 250.0, '2s' -> 2000.0 (milliseconds)."""
    m = _DURATION.fullmatch(token)
    if not m:
        raise ValueError("bad duration %r" % token)
    amount = float(m.group(1))
    return amount if m.group(2) == "ms" else amount * 1000.0


def parse_line(line):
    parts = line.split()
    if len(parts) != 5:
        raise ValueError("expected 5 fields, got %d" % len(parts))
    ts, method, path, status, duration = parts
    return Record(ts, method, path, int(status), parse_duration(duration))


def parse_log(text):
    return [parse_line(l) for l in text.splitlines() if l.strip()]
