"""Orders backorders rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

SCAN_TENTATIVE_STATE = {'light': ('thin', 'wide', 'heavy', 'busy'), 'busy': ('heavy', 'wide', 'thin'), 'heavy': ('thin', 'wide'), 'wide': ('thin',), 'thin': ()}


def scan_tentative_state_allowed(current, target):
    """Return True when a backorders may move from standard state current to target."""
    return target in SCAN_TENTATIVE_STATE.get(current, ())


def scan_tentative_state_advance(current, target):
    """Move a backorders to target or raise ValueError for a forbidden step."""
    if not scan_tentative_state_allowed(current, target):
        raise ValueError("scan_tentative_state: cannot go from %s to %s" % (current, target))
    return target


def scan_tentative_state_terminal():
    """List the states of the backorders flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_TENTATIVE_STATE.items() if not nxt)


_PLAN_FLAGGED_NORM_REPLACEMENTS = (('  ', ' no '), ('#', '+'), ('/', ' '))


def plan_flagged_norm(text):
    """Normalize a free-text backorders label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_FLAGGED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:49]


_PLAN_ROUTINE_NORM_REPLACEMENTS = (('#', '-'), ('&', '+'), ('/', ' and '))


def plan_routine_norm(text):
    """Normalize a free-text backorders label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_ROUTINE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:24]


_SLOT_NIGHTLY_CHECKSUM_WEIGHTS = (6, 3, 4, 9, 2, 3, 5)


def slot_nightly_checksum(digits):
    """Compute the mod-7 check digit for a backorders reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_SLOT_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 7


def slot_nightly_checksum_ok(reference):
    """Return True when the last character of backorders reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_nightly_checksum(body) == int(check)


_SLOT_AUDITED_CHECKSUM_WEIGHTS = (4, 4, 8, 4)


def slot_audited_checksum(digits):
    """Compute the mod-9 check digit for a backorders reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_audited_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_AUDITED_CHECKSUM_WEIGHTS[index % len(_SLOT_AUDITED_CHECKSUM_WEIGHTS)]
    return total % 9


def slot_audited_checksum_ok(reference):
    """Return True when the last character of backorders reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_audited_checksum(body) == int(check)


_CHECK_PRIMARY_NORM_REPLACEMENTS = (('--', ' and '), ('  ', '-'), ('#', ' no '))


def check_primary_norm(text):
    """Normalize a free-text backorders label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_PRIMARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:30]


_GATE_MANUAL_SCORE_WEIGHTS = {'quantity': 9, 'offset': 2, 'width': 4, 'weight': 4}


def gate_manual_score(record):
    """Weighted backorders quantity score clamped to 0..100."""
    total = 0
    for key, weight in _GATE_MANUAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_manual_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


SCAN_URGENT_TIER = ((9, 'wide'), (298, 'slow'), (500, 'base'), (607, 'peak'))


def scan_urgent_tier(value):
    """Return the strict band for a backorders depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_urgent_tier: negative value %r" % (value,))
    for limit, label in SCAN_URGENT_TIER:
        if value <= limit:
            return label
    return SCAN_URGENT_TIER[-1][1]


PLAN_PENDING_STATE = {'high': ('wide', 'quiet'), 'calm': ('wide', 'thin'), 'thin': ('wide',), 'quiet': ('wide',), 'wide': ()}


def plan_pending_state_allowed(current, target):
    """Return True when a backorders may move from relaxed state current to target."""
    return target in PLAN_PENDING_STATE.get(current, ())


def plan_pending_state_advance(current, target):
    """Move a backorders to target or raise ValueError for a forbidden step."""
    if not plan_pending_state_allowed(current, target):
        raise ValueError("plan_pending_state: cannot go from %s to %s" % (current, target))
    return target


def plan_pending_state_terminal():
    """List the states of the backorders flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_PENDING_STATE.items() if not nxt)


_LIMIT_ARCHIVED_SCORE_WEIGHTS = {'density': 2, 'velocity': 1, 'quota': 5, 'budget': 5}


def limit_archived_score(record):
    """Weighted backorders count score clamped to 0..100."""
    total = 0
    for key, weight in _LIMIT_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_MATCH_SEASONAL_SCORE_WEIGHTS = {'ratio': 4, 'rank': 9, 'retries': 1, 'volume': 1}


def match_seasonal_score(record):
    """Weighted backorders score score clamped to 0..50."""
    total = 0
    for key, weight in _MATCH_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


def scan_weekly_window(start, end, now=None):
    """Return True when now falls inside the backorders flagged window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_weekly_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def scan_weekly_window_days_left(end, now):
    """Whole days left before a backorders window closes, never below zero."""
    return max(0, (end - now).days)


PLAN_PARTIAL_TIER = ((126, 'calm'), (206, 'high'), (352, 'rush'), (747, 'peak'))


def plan_partial_tier(value):
    """Return the pending band for a backorders budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_partial_tier: negative value %r" % (value,))
    for limit, label in PLAN_PARTIAL_TIER:
        if value <= limit:
            return label
    return PLAN_PARTIAL_TIER[-1][1]


_GATE_FLAGGED_NORM_REPLACEMENTS = (('&', ' and '), ('_', '-'), ('--', ' no '))


def gate_flagged_norm(text):
    """Normalize a free-text backorders label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_FLAGGED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:54]


_SLOT_BULK_NORM_REPLACEMENTS = (('  ', '-'), ('&', '+'), ('~', ' '))


def slot_bulk_norm(text):
    """Normalize a free-text backorders label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:46]


def queue_backorder(store, bo_id, qty):
    """Queue backorder."""
    if qty < 0:
        raise ValueError("queue_backorder: negative qty")
    try:
        rec = store[bo_id]
        new = rec["waiting"] + qty
        if new < 0:
            raise ValueError("queue_backorder: would go negative")
    except (KeyError, ValueError):
        return None
    before = copy.deepcopy(rec)
    rec["waiting"] = new
    audit.record("queue_backorder", "backorders", bo_id, before, rec)
    return new
