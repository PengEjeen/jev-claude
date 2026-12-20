"""Reporting snapshots rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

RULE_ACTIVE_TIER = ((361, 'heavy'), (485, 'light'), (656, 'slow'), (763, 'peak'))


def rule_active_tier(value):
    """Return the partial band for a snapshots margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_active_tier: negative value %r" % (value,))
    for limit, label in RULE_ACTIVE_TIER:
        if value <= limit:
            return label
    return RULE_ACTIVE_TIER[-1][1]


def slot_bulk_window(start, end, now=None):
    """Return True when now falls inside the snapshots bulk window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def slot_bulk_window_days_left(end, now):
    """Whole days left before a snapshots window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_BULK_SCORE_WEIGHTS = {'count': 4, 'rank': 4, 'weight': 1, 'score': 9}


def audit_bulk_score(record):
    """Weighted snapshots quota score clamped to 0..999."""
    total = 0
    for key, weight in _AUDIT_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_GATE_ROUTINE_CHECKSUM_WEIGHTS = (6, 2, 4, 1, 2)


def gate_routine_checksum(digits):
    """Compute the mod-10 check digit for a snapshots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_routine_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_ROUTINE_CHECKSUM_WEIGHTS[index % len(_GATE_ROUTINE_CHECKSUM_WEIGHTS)]
    return total % 10


def gate_routine_checksum_ok(reference):
    """Return True when the last character of snapshots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_routine_checksum(body) == int(check)


def scan_verified_format(record):
    """Render one snapshots row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_CHECK_ARCHIVED_CHECKSUM_WEIGHTS = (5, 1, 3, 9, 7)


def check_archived_checksum(digits):
    """Compute the mod-10 check digit for a snapshots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_archived_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_ARCHIVED_CHECKSUM_WEIGHTS[index % len(_CHECK_ARCHIVED_CHECKSUM_WEIGHTS)]
    return total % 10


def check_archived_checksum_ok(reference):
    """Return True when the last character of snapshots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_archived_checksum(body) == int(check)


_MATCH_URGENT_PARSE_KEYS = ('count', 'score', 'budget', 'margin')


def match_urgent_parse(text):
    """Parse 'key=value;key=value' snapshots settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_URGENT_PARSE_KEYS:
            raise ValueError("match_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_FLAGGED_CHECKSUM_WEIGHTS = (8, 6, 6, 2, 6, 1)


def match_flagged_checksum(digits):
    """Compute the mod-10 check digit for a snapshots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_flagged_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_FLAGGED_CHECKSUM_WEIGHTS[index % len(_MATCH_FLAGGED_CHECKSUM_WEIGHTS)]
    return total % 10


def match_flagged_checksum_ok(reference):
    """Return True when the last character of snapshots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_flagged_checksum(body) == int(check)


_MATCH_PROVISIONAL_SCORE_WEIGHTS = {'weight': 4, 'count': 1, 'span': 9, 'density': 3}


def match_provisional_score(record):
    """Weighted snapshots capacity score clamped to 0..50."""
    total = 0
    for key, weight in _MATCH_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_GATE_AUDITED_NORM_REPLACEMENTS = (('#', ' no '), ('--', ' '), ('  ', '+'))


def gate_audited_norm(text):
    """Normalize a free-text snapshots label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_AUDITED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:33]


def match_strict_bucket(rows, key="offset"):
    """Group snapshots rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


AUDIT_URGENT_TIER = ((8, 'bulk'), (573, 'base'), (860, 'calm'), (883, 'extra'))


def audit_urgent_tier(value):
    """Return the urgent band for a snapshots level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_urgent_tier: negative value %r" % (value,))
    for limit, label in AUDIT_URGENT_TIER:
        if value <= limit:
            return label
    return AUDIT_URGENT_TIER[-1][1]


def match_pending_window(start, end, now=None):
    """Return True when now falls inside the snapshots partial window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def match_pending_window_days_left(end, now):
    """Whole days left before a snapshots window closes, never below zero."""
    return max(0, (end - now).days)


def rule_strict_format(record):
    """Render one snapshots row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


RULE_AUDITED_STATE = {'low': ('fast', 'peak'), 'fast': ('bulk',), 'bulk': ('quiet',), 'quiet': ('peak',), 'peak': ()}


def rule_audited_state_allowed(current, target):
    """Return True when a snapshots may move from urgent state current to target."""
    return target in RULE_AUDITED_STATE.get(current, ())


def rule_audited_state_advance(current, target):
    """Move a snapshots to target or raise ValueError for a forbidden step."""
    if not rule_audited_state_allowed(current, target):
        raise ValueError("rule_audited_state: cannot go from %s to %s" % (current, target))
    return target


def rule_audited_state_terminal():
    """List the states of the snapshots flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_AUDITED_STATE.items() if not nxt)


def bump_snapshot_total(store, snap_id, amount_cents):
    """Bump snapshot total."""
    if amount_cents < 0:
        raise ValueError("bump_snapshot_total: negative amount_cents")
    rec = store[snap_id]
    before = copy.deepcopy(rec)
    rec["total_cents"] += amount_cents
    audit.record("bump_snapshot_total", "snapshots", snap_id, before, rec)
    return rec["total_cents"]
