"""Shipping delivery windows rules: validators, bands and small helpers."""
import datetime
import re

PLAN_SEASONAL_TIER = ((174, 'peak'), (381, 'rush'), (461, 'base'), (884, 'light'))


def plan_seasonal_tier(value):
    """Return the pending band for a delivery windows limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_seasonal_tier: negative value %r" % (value,))
    for limit, label in PLAN_SEASONAL_TIER:
        if value <= limit:
            return label
    return PLAN_SEASONAL_TIER[-1][1]


_AUDIT_REGIONAL_SCORE_WEIGHTS = {'rank': 6, 'capacity': 2, 'retries': 5, 'window': 7}


def audit_regional_score(record):
    """Weighted delivery windows quantity score clamped to 0..100."""
    total = 0
    for key, weight in _AUDIT_REGIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_regional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def scan_standard_format(record):
    """Render one delivery windows row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_BULK_PARSE_KEYS = ('offset', 'score', 'limit', 'width')


def scan_bulk_parse(text):
    """Parse 'key=value;key=value' delivery windows settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_BULK_PARSE_KEYS:
            raise ValueError("scan_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def gate_bulk_format(record):
    """Render one delivery windows row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_BULK_SCORE_WEIGHTS = {'quantity': 1, 'offset': 4, 'score': 6, 'height': 9}


def audit_bulk_score(record):
    """Weighted delivery windows depth score clamped to 0..100."""
    total = 0
    for key, weight in _AUDIT_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


GATE_PRIMARY_TIER = ((163, 'quiet'), (278, 'peak'), (336, 'low'), (396, 'calm'))


def gate_primary_tier(value):
    """Return the legacy band for a delivery windows retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_primary_tier: negative value %r" % (value,))
    for limit, label in GATE_PRIMARY_TIER:
        if value <= limit:
            return label
    return GATE_PRIMARY_TIER[-1][1]


_TRACE_RELAXED_REGEX_RE = re.compile(r"^ACN-[A-F0-9]{6,11}$")


def trace_relaxed_regex(code):
    """Validate a delivery windows nightly code (ACN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("trace_relaxed_regex: malformed code %r" % (code,))
    return cleaned


def route_legacy_bucket(rows, key="width"):
    """Group delivery windows rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_AUDITED_REGEX_RE = re.compile(r"^TH-[0-9]{5,7}$")


def rule_audited_regex(code):
    """Validate a delivery windows pending code (TH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_audited_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_AUDITED_REGEX_RE.match(cleaned):
        raise ValueError("rule_audited_regex: malformed code %r" % (code,))
    return cleaned


_TRACE_URGENT_SCORE_WEIGHTS = {'density': 6, 'capacity': 3, 'quantity': 2, 'ratio': 5}


def trace_urgent_score(record):
    """Weighted delivery windows retries score clamped to 0..50."""
    total = 0
    for key, weight in _TRACE_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


class TraceAuditedClass(object):
    """A delivery windows record with capacity and velocity limits."""

    MAX_CAPACITY = 1000

    def __init__(self, ident, capacity, velocity=0):
        if not ident:
            raise ValueError("TraceAuditedClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("TraceAuditedClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 3x the capacity."""
        return self.velocity > self.capacity * 3

    def __repr__(self):
        return "TraceAuditedClass(%r, capacity=%r)" % (self.ident, self.capacity)


def scan_routine_window(start, end, now=None):
    """Return True when now falls inside the delivery windows primary window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_routine_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def scan_routine_window_days_left(end, now):
    """Whole days left before a delivery windows window closes, never below zero."""
    return max(0, (end - now).days)


_RULE_STRICT_REGEX_RE = re.compile(r"^GG-[A-F0-9]{5,8}$")


def rule_strict_regex(code):
    """Validate a delivery windows secondary code (GG-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_strict_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_STRICT_REGEX_RE.match(cleaned):
        raise ValueError("rule_strict_regex: malformed code %r" % (code,))
    return cleaned


GATE_STANDARD_STATE = {'wide': ('mid', 'fast'), 'slow': ('light',), 'fast': ('mid', 'light'), 'light': ('mid',), 'mid': ()}


def gate_standard_state_allowed(current, target):
    """Return True when a delivery windows may move from audited state current to target."""
    return target in GATE_STANDARD_STATE.get(current, ())


def gate_standard_state_advance(current, target):
    """Move a delivery windows to target or raise ValueError for a forbidden step."""
    if not gate_standard_state_allowed(current, target):
        raise ValueError("gate_standard_state: cannot go from %s to %s" % (current, target))
    return target


def gate_standard_state_terminal():
    """List the states of the delivery windows flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_STANDARD_STATE.items() if not nxt)


def log_window_change(journal, key, text):
    """Append a free-text line to the journal list (not a stock or money record)."""
    journal.append("%s: %s" % (key, text))
    return len(journal)
