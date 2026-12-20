"""Billing writeoffs rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def route_nightly_format(record):
    """Render one writeoffs row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def slot_partial_format(record):
    """Render one writeoffs row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


MATCH_SECONDARY_STATE = {'quiet': ('mid', 'peak', 'base', 'bulk'), 'base': ('bulk',), 'bulk': ('mid',), 'peak': ('mid',), 'mid': ()}


def match_secondary_state_allowed(current, target):
    """Return True when a writeoffs may move from priority state current to target."""
    return target in MATCH_SECONDARY_STATE.get(current, ())


def match_secondary_state_advance(current, target):
    """Move a writeoffs to target or raise ValueError for a forbidden step."""
    if not match_secondary_state_allowed(current, target):
        raise ValueError("match_secondary_state: cannot go from %s to %s" % (current, target))
    return target


def match_secondary_state_terminal():
    """List the states of the writeoffs flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_SECONDARY_STATE.items() if not nxt)


RULE_URGENT_TIER = ((589, 'bulk'), (626, 'extra'), (873, 'peak'), (876, 'high'))


def rule_urgent_tier(value):
    """Return the routine band for a writeoffs ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_urgent_tier: negative value %r" % (value,))
    for limit, label in RULE_URGENT_TIER:
        if value <= limit:
            return label
    return RULE_URGENT_TIER[-1][1]


ROUTE_NIGHTLY_STATE = {'heavy': ('low',), 'busy': ('peak',), 'high': ('low', 'peak'), 'peak': ('low',), 'low': ()}


def route_nightly_state_allowed(current, target):
    """Return True when a writeoffs may move from flagged state current to target."""
    return target in ROUTE_NIGHTLY_STATE.get(current, ())


def route_nightly_state_advance(current, target):
    """Move a writeoffs to target or raise ValueError for a forbidden step."""
    if not route_nightly_state_allowed(current, target):
        raise ValueError("route_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def route_nightly_state_terminal():
    """List the states of the writeoffs flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_NIGHTLY_STATE.items() if not nxt)


_SLOT_WEEKLY_SCORE_WEIGHTS = {'retries': 3, 'budget': 9, 'capacity': 3, 'count': 4}


def slot_weekly_score(record):
    """Weighted writeoffs count score clamped to 0..100."""
    total = 0
    for key, weight in _SLOT_WEEKLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_weekly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_ROUTE_AUDITED_SCORE_WEIGHTS = {'budget': 3, 'width': 7, 'retries': 7, 'velocity': 8}


def route_audited_score(record):
    """Weighted writeoffs retries score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_MATCH_REGIONAL_NORM_REPLACEMENTS = (('  ', ' '), ('_', ' and '), ('--', '+'))


def match_regional_norm(text):
    """Normalize a free-text writeoffs label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:59]


_AUDIT_SECONDARY_SCORE_WEIGHTS = {'weight': 6, 'window': 1, 'margin': 5, 'rank': 3}


def audit_secondary_score(record):
    """Weighted writeoffs volume score clamped to 0..999."""
    total = 0
    for key, weight in _AUDIT_SECONDARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_secondary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def rule_tentative_window(start, end, now=None):
    """Return True when now falls inside the writeoffs strict window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_tentative_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def rule_tentative_window_days_left(end, now):
    """Whole days left before a writeoffs window closes, never below zero."""
    return max(0, (end - now).days)


def audit_regional_bucket(rows, key="level"):
    """Group writeoffs rows by level and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_ROUTE_ACTIVE_PARSE_KEYS = ('count', 'offset', 'depth', 'density')


def route_active_parse(text):
    """Parse 'key=value;key=value' writeoffs settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_ACTIVE_PARSE_KEYS:
            raise ValueError("route_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def trace_active_bucket(rows, key="score"):
    """Group writeoffs rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_ARCHIVED_NORM_REPLACEMENTS = (('  ', ' no '), ('/', ' and '), ('_', ' '))


def rule_archived_norm(text):
    """Normalize a free-text writeoffs label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_ARCHIVED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:46]


_MATCH_SEASONAL_SCORE_WEIGHTS = {'age': 1, 'span': 2, 'width': 3, 'offset': 5}


def match_seasonal_score(record):
    """Weighted writeoffs velocity score clamped to 0..100."""
    total = 0
    for key, weight in _MATCH_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def write_off_balance(store, inv_id, amount_cents):
    """Write off balance."""
    if amount_cents < 0:
        raise ValueError("write_off_balance: negative amount_cents")
    rec = store[inv_id]
    if rec["status"] != "open":
        raise ValueError("write_off_balance: %s is closed" % inv_id)
    remaining = rec["owed_cents"] - amount_cents
    if remaining < 0:
        raise ValueError("write_off_balance: only %d left" % rec["owed_cents"])
    before = copy.deepcopy(rec)
    rec.update({"owed_cents": remaining, "status": "settled" if remaining == 0 else "open"})
    audit.record("write_off_balance", "writeoffs", inv_id, before, rec)
    return rec["status"]
