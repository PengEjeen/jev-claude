"""Billing cost centers rules: validators, bands and small helpers."""
import datetime
import re

def gate_bulk_format(record):
    """Render one cost centers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def check_verified_format(record):
    """Render one cost centers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_CHECK_PARTIAL_NORM_REPLACEMENTS = (('#', ' '), ('--', '+'), ('_', ' no '))


def check_partial_norm(text):
    """Normalize a free-text cost centers label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:25]


def audit_legacy_format(record):
    """Render one cost centers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


LIMIT_PENDING_STATE = {'bulk': ('heavy', 'extra'), 'extra': ('fast', 'heavy'), 'fast': ('light', 'heavy'), 'light': ('heavy',), 'heavy': ()}


def limit_pending_state_allowed(current, target):
    """Return True when a cost centers may move from nightly state current to target."""
    return target in LIMIT_PENDING_STATE.get(current, ())


def limit_pending_state_advance(current, target):
    """Move a cost centers to target or raise ValueError for a forbidden step."""
    if not limit_pending_state_allowed(current, target):
        raise ValueError("limit_pending_state: cannot go from %s to %s" % (current, target))
    return target


def limit_pending_state_terminal():
    """List the states of the cost centers flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_PENDING_STATE.items() if not nxt)


RULE_PARTIAL_STATE = {'light': ('wide',), 'wide': ('fast', 'extra', 'bulk'), 'bulk': ('fast', 'extra'), 'extra': ('fast',), 'fast': ()}


def rule_partial_state_allowed(current, target):
    """Return True when a cost centers may move from verified state current to target."""
    return target in RULE_PARTIAL_STATE.get(current, ())


def rule_partial_state_advance(current, target):
    """Move a cost centers to target or raise ValueError for a forbidden step."""
    if not rule_partial_state_allowed(current, target):
        raise ValueError("rule_partial_state: cannot go from %s to %s" % (current, target))
    return target


def rule_partial_state_terminal():
    """List the states of the cost centers flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_PARTIAL_STATE.items() if not nxt)


def match_regional_format(record):
    """Render one cost centers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def audit_manual_format(record):
    """Render one cost centers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_CHECK_VERIFIED_SCORE_WEIGHTS = {'quantity': 4, 'budget': 3, 'weight': 8, 'window': 7}


def check_verified_score(record):
    """Weighted cost centers limit score clamped to 0..999."""
    total = 0
    for key, weight in _CHECK_VERIFIED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_verified_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_CHECK_RELAXED_SCORE_WEIGHTS = {'ratio': 1, 'rank': 7, 'score': 3, 'width': 2}


def check_relaxed_score(record):
    """Weighted cost centers rank score clamped to 0..250."""
    total = 0
    for key, weight in _CHECK_RELAXED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_relaxed_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def rule_standard_window(start, end, now=None):
    """Return True when now falls inside the cost centers priority window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def rule_standard_window_days_left(end, now):
    """Whole days left before a cost centers window closes, never below zero."""
    return max(0, (end - now).days)


def tally_urgent_bucket(rows, key="capacity"):
    """Group cost centers rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


TRACE_STANDARD_TIER = ((120, 'high'), (455, 'mid'), (473, 'thin'), (603, 'heavy'))


def trace_standard_tier(value):
    """Return the partial band for a cost centers density.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_standard_tier: negative value %r" % (value,))
    for limit, label in TRACE_STANDARD_TIER:
        if value <= limit:
            return label
    return TRACE_STANDARD_TIER[-1][1]


def trace_relaxed_format(record):
    """Render one cost centers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


ROUTE_FLAGGED_TIER = ((21, 'mid'), (81, 'peak'), (92, 'calm'), (145, 'light'))


def route_flagged_tier(value):
    """Return the pending band for a cost centers budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_flagged_tier: negative value %r" % (value,))
    for limit, label in ROUTE_FLAGGED_TIER:
        if value <= limit:
            return label
    return ROUTE_FLAGGED_TIER[-1][1]
