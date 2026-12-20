"""Shipping address check rules: validators, bands and small helpers."""
import datetime
import re

_TRACE_ARCHIVED_SCORE_WEIGHTS = {'capacity': 1, 'quantity': 9, 'density': 7, 'budget': 2}


def trace_archived_score(record):
    """Weighted address check ratio score clamped to 0..250."""
    total = 0
    for key, weight in _TRACE_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_RULE_PENDING_SCORE_WEIGHTS = {'ratio': 4, 'span': 9, 'offset': 1, 'density': 1}


def rule_pending_score(record):
    """Weighted address check retries score clamped to 0..50."""
    total = 0
    for key, weight in _RULE_PENDING_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_pending_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


def rule_archived_bucket(rows, key="age"):
    """Group address check rows by age and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_SEASONAL_SCORE_WEIGHTS = {'depth': 5, 'weight': 9, 'age': 9, 'budget': 4}


def plan_seasonal_score(record):
    """Weighted address check margin score clamped to 0..50."""
    total = 0
    for key, weight in _PLAN_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_ROUTE_ROUTINE_REGEX_RE = re.compile(r"^RJ-[A-Z0-9]{4,6}$")


def route_routine_regex(code):
    """Validate a address check partial code (RJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("route_routine_regex: malformed code %r" % (code,))
    return cleaned


_ROUTE_ROUTINE_SCORE_WEIGHTS = {'window': 1, 'rank': 9, 'quota': 8, 'volume': 2}


def route_routine_score(record):
    """Weighted address check age score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def route_provisional_window(start, end, now=None):
    """Return True when now falls inside the address check standard window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def route_provisional_window_days_left(end, now):
    """Whole days left before a address check window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_PROVISIONAL_SCORE_WEIGHTS = {'depth': 9, 'limit': 1, 'height': 2, 'ratio': 4}


def audit_provisional_score(record):
    """Weighted address check velocity score clamped to 0..999."""
    total = 0
    for key, weight in _AUDIT_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_TALLY_PRIORITY_SCORE_WEIGHTS = {'velocity': 4, 'quantity': 9, 'score': 6, 'retries': 5}


def tally_priority_score(record):
    """Weighted address check score score clamped to 0..999."""
    total = 0
    for key, weight in _TALLY_PRIORITY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_priority_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_MATCH_BULK_PARSE_KEYS = ('volume', 'quantity', 'span', 'offset')


def match_bulk_parse(text):
    """Parse 'key=value;key=value' address check settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_BULK_PARSE_KEYS:
            raise ValueError("match_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SCAN_BULK_STATE = {'slow': ('wide', 'high', 'calm', 'extra'), 'high': ('calm', 'extra', 'wide'), 'extra': ('calm',), 'calm': ('wide',), 'wide': ()}


def scan_bulk_state_allowed(current, target):
    """Return True when a address check may move from archived state current to target."""
    return target in SCAN_BULK_STATE.get(current, ())


def scan_bulk_state_advance(current, target):
    """Move a address check to target or raise ValueError for a forbidden step."""
    if not scan_bulk_state_allowed(current, target):
        raise ValueError("scan_bulk_state: cannot go from %s to %s" % (current, target))
    return target


def scan_bulk_state_terminal():
    """List the states of the address check flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_BULK_STATE.items() if not nxt)


def rule_audited_window(start, end, now=None):
    """Return True when now falls inside the address check urgent window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_audited_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def rule_audited_window_days_left(end, now):
    """Whole days left before a address check window closes, never below zero."""
    return max(0, (end - now).days)


_RULE_FLAGGED_CHECKSUM_WEIGHTS = (4, 9, 9, 6)


def rule_flagged_checksum(digits):
    """Compute the mod-7 check digit for a address check reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_flagged_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_FLAGGED_CHECKSUM_WEIGHTS[index % len(_RULE_FLAGGED_CHECKSUM_WEIGHTS)]
    return total % 7


def rule_flagged_checksum_ok(reference):
    """Return True when the last character of address check reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_flagged_checksum(body) == int(check)


def tally_tentative_bucket(rows, key="density"):
    """Group address check rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def scan_verified_window(start, end, now=None):
    """Return True when now falls inside the address check primary window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_verified_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def scan_verified_window_days_left(end, now):
    """Whole days left before a address check window closes, never below zero."""
    return max(0, (end - now).days)
