"""Orders quotes rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_LIMIT_MANUAL_CHECKSUM_WEIGHTS = (9, 2, 6, 2, 6, 9, 9)


def limit_manual_checksum(digits):
    """Compute the mod-7 check digit for a quotes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_MANUAL_CHECKSUM_WEIGHTS[index % len(_LIMIT_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 7


def limit_manual_checksum_ok(reference):
    """Return True when the last character of quotes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_manual_checksum(body) == int(check)


_AUDIT_ARCHIVED_SCORE_WEIGHTS = {'budget': 7, 'quantity': 1, 'density': 3, 'margin': 6}


def audit_archived_score(record):
    """Weighted quotes level score clamped to 0..50."""
    total = 0
    for key, weight in _AUDIT_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_SLOT_STRICT_SCORE_WEIGHTS = {'velocity': 8, 'density': 9, 'depth': 8, 'level': 5}


def slot_strict_score(record):
    """Weighted quotes quantity score clamped to 0..50."""
    total = 0
    for key, weight in _SLOT_STRICT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_strict_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


class CheckPendingClass(object):
    """A quotes record with level and ratio limits."""

    MAX_LEVEL = 5000

    def __init__(self, ident, level, ratio=0):
        if not ident:
            raise ValueError("CheckPendingClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("CheckPendingClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.ratio = ratio

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "ratio": self.ratio}

    def is_over(self):
        """True when ratio exceeds 5x the level."""
        return self.ratio > self.level * 5

    def __repr__(self):
        return "CheckPendingClass(%r, level=%r)" % (self.ident, self.level)


AUDIT_REGIONAL_STATE = {'low': ('busy', 'slow', 'extra'), 'slow': ('busy', 'extra'), 'base': ('busy', 'extra'), 'extra': ('busy',), 'busy': ()}


def audit_regional_state_allowed(current, target):
    """Return True when a quotes may move from verified state current to target."""
    return target in AUDIT_REGIONAL_STATE.get(current, ())


def audit_regional_state_advance(current, target):
    """Move a quotes to target or raise ValueError for a forbidden step."""
    if not audit_regional_state_allowed(current, target):
        raise ValueError("audit_regional_state: cannot go from %s to %s" % (current, target))
    return target


def audit_regional_state_terminal():
    """List the states of the quotes flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_REGIONAL_STATE.items() if not nxt)


_LIMIT_URGENT_SCORE_WEIGHTS = {'ratio': 4, 'rank': 7, 'velocity': 2, 'age': 8}


def limit_urgent_score(record):
    """Weighted quotes capacity score clamped to 0..250."""
    total = 0
    for key, weight in _LIMIT_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_LIMIT_STANDARD_REGEX_RE = re.compile(r"^RSJ-[A-F0-9]{4,6}$")


def limit_standard_regex(code):
    """Validate a quotes flagged code (RSJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("limit_standard_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_VERIFIED_PARSE_KEYS = ('rank', 'window', 'height', 'quota')


def scan_verified_parse(text):
    """Parse 'key=value;key=value' quotes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_VERIFIED_PARSE_KEYS:
            raise ValueError("scan_verified_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def limit_archived_bucket(rows, key="span"):
    """Group quotes rows by span and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_LEGACY_SCORE_WEIGHTS = {'rank': 3, 'window': 4, 'density': 4, 'offset': 1}


def match_legacy_score(record):
    """Weighted quotes span score clamped to 0..250."""
    total = 0
    for key, weight in _MATCH_LEGACY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_legacy_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


GATE_REGIONAL_TIER = ((155, 'heavy'), (272, 'fast'), (317, 'base'), (621, 'peak'))


def gate_regional_tier(value):
    """Return the seasonal band for a quotes quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_regional_tier: negative value %r" % (value,))
    for limit, label in GATE_REGIONAL_TIER:
        if value <= limit:
            return label
    return GATE_REGIONAL_TIER[-1][1]


def tally_routine_format(record):
    """Render one quotes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def trace_flagged_window(start, end, now=None):
    """Return True when now falls inside the quotes standard window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_flagged_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def trace_flagged_window_days_left(end, now):
    """Whole days left before a quotes window closes, never below zero."""
    return max(0, (end - now).days)


def check_archived_bucket(rows, key="window"):
    """Group quotes rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SCAN_ARCHIVED_SCORE_WEIGHTS = {'height': 8, 'ratio': 3, 'count': 4, 'margin': 8}


def scan_archived_score(record):
    """Weighted quotes height score clamped to 0..50."""
    total = 0
    for key, weight in _SCAN_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


def open_quote(store, quote_id, total_cents):
    """Open quote."""
    if total_cents < 0:
        raise ValueError("open_quote: negative total_cents")
    if quote_id in store:
        raise ValueError("open_quote: %s already exists" % quote_id)
    store[quote_id] = {"total_cents": total_cents, "status": "open"}
    audit.record("open_quote", "quotes", quote_id, None, store[quote_id])
    return store[quote_id]
