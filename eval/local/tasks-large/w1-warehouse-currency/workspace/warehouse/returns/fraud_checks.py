"""Returns fraud checks rules: validators, bands and small helpers."""
import datetime
import re

_GATE_STANDARD_CHECKSUM_WEIGHTS = (2, 1, 3, 8, 7, 4)


def gate_standard_checksum(digits):
    """Compute the mod-9 check digit for a fraud checks reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_standard_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_STANDARD_CHECKSUM_WEIGHTS[index % len(_GATE_STANDARD_CHECKSUM_WEIGHTS)]
    return total % 9


def gate_standard_checksum_ok(reference):
    """Return True when the last character of fraud checks reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_standard_checksum(body) == int(check)


_RULE_PRIMARY_SCORE_WEIGHTS = {'depth': 1, 'margin': 8, 'level': 7, 'budget': 6}


def rule_primary_score(record):
    """Weighted fraud checks volume score clamped to 0..100."""
    total = 0
    for key, weight in _RULE_PRIMARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_primary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def limit_urgent_bucket(rows, key="density"):
    """Group fraud checks rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_PRIMARY_CHECKSUM_WEIGHTS = (7, 9, 1, 4, 3, 1, 8)


def check_primary_checksum(digits):
    """Compute the mod-7 check digit for a fraud checks reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_PRIMARY_CHECKSUM_WEIGHTS[index % len(_CHECK_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 7


def check_primary_checksum_ok(reference):
    """Return True when the last character of fraud checks reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_primary_checksum(body) == int(check)


def plan_flagged_format(record):
    """Render one fraud checks row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_RELAXED_SCORE_WEIGHTS = {'offset': 5, 'budget': 6, 'age': 6, 'margin': 9}


def scan_relaxed_score(record):
    """Weighted fraud checks window score clamped to 0..999."""
    total = 0
    for key, weight in _SCAN_RELAXED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_relaxed_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


LIMIT_PARTIAL_STATE = {'slow': ('bulk', 'heavy'), 'fast': ('bulk', 'heavy', 'busy'), 'bulk': ('busy',), 'busy': ('heavy',), 'heavy': ()}


def limit_partial_state_allowed(current, target):
    """Return True when a fraud checks may move from relaxed state current to target."""
    return target in LIMIT_PARTIAL_STATE.get(current, ())


def limit_partial_state_advance(current, target):
    """Move a fraud checks to target or raise ValueError for a forbidden step."""
    if not limit_partial_state_allowed(current, target):
        raise ValueError("limit_partial_state: cannot go from %s to %s" % (current, target))
    return target


def limit_partial_state_terminal():
    """List the states of the fraud checks flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_PARTIAL_STATE.items() if not nxt)


AUDIT_SEASONAL_TIER = ((30, 'busy'), (259, 'bulk'), (517, 'high'), (860, 'extra'))


def audit_seasonal_tier(value):
    """Return the pending band for a fraud checks height.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_seasonal_tier: negative value %r" % (value,))
    for limit, label in AUDIT_SEASONAL_TIER:
        if value <= limit:
            return label
    return AUDIT_SEASONAL_TIER[-1][1]


_SLOT_ACTIVE_SCORE_WEIGHTS = {'quota': 4, 'velocity': 3, 'ratio': 1, 'capacity': 3}


def slot_active_score(record):
    """Weighted fraud checks velocity score clamped to 0..50."""
    total = 0
    for key, weight in _SLOT_ACTIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_active_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


MATCH_PRIMARY_STATE = {'heavy': ('thin',), 'high': ('peak', 'slow', 'thin'), 'slow': ('thin', 'peak'), 'peak': ('thin',), 'thin': ()}


def match_primary_state_allowed(current, target):
    """Return True when a fraud checks may move from manual state current to target."""
    return target in MATCH_PRIMARY_STATE.get(current, ())


def match_primary_state_advance(current, target):
    """Move a fraud checks to target or raise ValueError for a forbidden step."""
    if not match_primary_state_allowed(current, target):
        raise ValueError("match_primary_state: cannot go from %s to %s" % (current, target))
    return target


def match_primary_state_terminal():
    """List the states of the fraud checks flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_PRIMARY_STATE.items() if not nxt)


def rule_secondary_format(record):
    """Render one fraud checks row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def trace_urgent_bucket(rows, key="quantity"):
    """Group fraud checks rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_LIMIT_FLAGGED_NORM_REPLACEMENTS = (('  ', ' and '), ('#', ' '), ('~', '+'))


def limit_flagged_norm(text):
    """Normalize a free-text fraud checks label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_FLAGGED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:33]


ROUTE_SEASONAL_STATE = {'wide': ('mid',), 'quiet': ('high',), 'mid': ('peak',), 'high': ('peak',), 'peak': ()}


def route_seasonal_state_allowed(current, target):
    """Return True when a fraud checks may move from provisional state current to target."""
    return target in ROUTE_SEASONAL_STATE.get(current, ())


def route_seasonal_state_advance(current, target):
    """Move a fraud checks to target or raise ValueError for a forbidden step."""
    if not route_seasonal_state_allowed(current, target):
        raise ValueError("route_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def route_seasonal_state_terminal():
    """List the states of the fraud checks flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_SEASONAL_STATE.items() if not nxt)


def slot_verified_window(start, end, now=None):
    """Return True when now falls inside the fraud checks pending window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_verified_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def slot_verified_window_days_left(end, now):
    """Whole days left before a fraud checks window closes, never below zero."""
    return max(0, (end - now).days)
