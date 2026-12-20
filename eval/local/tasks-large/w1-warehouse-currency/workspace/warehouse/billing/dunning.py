"""Billing dunning rules: validators, bands and small helpers."""
import datetime
import re

def rule_priority_bucket(rows, key="height"):
    """Group dunning rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def route_partial_format(record):
    """Render one dunning row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def rule_seasonal_window(start, end, now=None):
    """Return True when now falls inside the dunning priority window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_seasonal_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def rule_seasonal_window_days_left(end, now):
    """Whole days left before a dunning window closes, never below zero."""
    return max(0, (end - now).days)


_PLAN_PRIMARY_PARSE_KEYS = ('rank', 'limit', 'margin', 'volume')


def plan_primary_parse(text):
    """Parse 'key=value;key=value' dunning settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_PRIMARY_PARSE_KEYS:
            raise ValueError("plan_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


MATCH_STRICT_TIER = ((63, 'base'), (742, 'fast'), (820, 'mid'), (868, 'heavy'))


def match_strict_tier(value):
    """Return the secondary band for a dunning span.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_strict_tier: negative value %r" % (value,))
    for limit, label in MATCH_STRICT_TIER:
        if value <= limit:
            return label
    return MATCH_STRICT_TIER[-1][1]


_PLAN_STRICT_SCORE_WEIGHTS = {'width': 7, 'volume': 4, 'density': 9, 'ratio': 2}


def plan_strict_score(record):
    """Weighted dunning quota score clamped to 0..250."""
    total = 0
    for key, weight in _PLAN_STRICT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_strict_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


LIMIT_SEASONAL_TIER = ((194, 'wide'), (455, 'fast'), (781, 'low'), (850, 'light'))


def limit_seasonal_tier(value):
    """Return the relaxed band for a dunning offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_seasonal_tier: negative value %r" % (value,))
    for limit, label in LIMIT_SEASONAL_TIER:
        if value <= limit:
            return label
    return LIMIT_SEASONAL_TIER[-1][1]


GATE_STANDARD_TIER = ((54, 'mid'), (458, 'heavy'), (685, 'light'), (854, 'thin'))


def gate_standard_tier(value):
    """Return the active band for a dunning limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_standard_tier: negative value %r" % (value,))
    for limit, label in GATE_STANDARD_TIER:
        if value <= limit:
            return label
    return GATE_STANDARD_TIER[-1][1]


_CHECK_FLAGGED_NORM_REPLACEMENTS = (('/', '+'), ('#', '-'), ('--', ' no '))


def check_flagged_norm(text):
    """Normalize a free-text dunning label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_FLAGGED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:39]


def audit_primary_window(start, end, now=None):
    """Return True when now falls inside the dunning routine window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_primary_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def audit_primary_window_days_left(end, now):
    """Whole days left before a dunning window closes, never below zero."""
    return max(0, (end - now).days)


def gate_weekly_format(record):
    """Render one dunning row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def slot_audited_bucket(rows, key="quantity"):
    """Group dunning rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def rule_pending_bucket(rows, key="budget"):
    """Group dunning rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def plan_pending_window(start, end, now=None):
    """Return True when now falls inside the dunning priority window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def plan_pending_window_days_left(end, now):
    """Whole days left before a dunning window closes, never below zero."""
    return max(0, (end - now).days)


def limit_bulk_window(start, end, now=None):
    """Return True when now falls inside the dunning regional window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def limit_bulk_window_days_left(end, now):
    """Whole days left before a dunning window closes, never below zero."""
    return max(0, (end - now).days)
