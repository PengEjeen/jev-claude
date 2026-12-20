"""Inventory adjustments rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_AUDIT_ARCHIVED_REGEX_RE = re.compile(r"^BB-[A-F0-9]{5,10}$")


def audit_archived_regex(code):
    """Validate a adjustments strict code (BB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("audit_archived_regex: malformed code %r" % (code,))
    return cleaned


_GATE_PENDING_NORM_REPLACEMENTS = (('#', '+'), ('_', ' '), ('--', ' and '))


def gate_pending_norm(text):
    """Normalize a free-text adjustments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_PENDING_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:35]


MATCH_PRIMARY_STATE = {'fast': ('mid', 'base', 'rush'), 'rush': ('quiet',), 'mid': ('quiet', 'base'), 'quiet': ('base',), 'base': ()}


def match_primary_state_allowed(current, target):
    """Return True when a adjustments may move from priority state current to target."""
    return target in MATCH_PRIMARY_STATE.get(current, ())


def match_primary_state_advance(current, target):
    """Move a adjustments to target or raise ValueError for a forbidden step."""
    if not match_primary_state_allowed(current, target):
        raise ValueError("match_primary_state: cannot go from %s to %s" % (current, target))
    return target


def match_primary_state_terminal():
    """List the states of the adjustments flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_PRIMARY_STATE.items() if not nxt)


def gate_active_bucket(rows, key="capacity"):
    """Group adjustments rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_RELAXED_PARSE_KEYS = ('offset', 'rank', 'velocity', 'window')


def rule_relaxed_parse(text):
    """Parse 'key=value;key=value' adjustments settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_RELAXED_PARSE_KEYS:
            raise ValueError("rule_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SCAN_AUDITED_TIER = ((23, 'bulk'), (192, 'light'), (596, 'peak'), (890, 'mid'))


def scan_audited_tier(value):
    """Return the relaxed band for a adjustments quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_audited_tier: negative value %r" % (value,))
    for limit, label in SCAN_AUDITED_TIER:
        if value <= limit:
            return label
    return SCAN_AUDITED_TIER[-1][1]


def check_flagged_bucket(rows, key="depth"):
    """Group adjustments rows by depth and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


SCAN_RELAXED_TIER = ((417, 'bulk'), (605, 'quiet'), (675, 'calm'), (724, 'high'))


def scan_relaxed_tier(value):
    """Return the routine band for a adjustments quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_relaxed_tier: negative value %r" % (value,))
    for limit, label in SCAN_RELAXED_TIER:
        if value <= limit:
            return label
    return SCAN_RELAXED_TIER[-1][1]


def audit_seasonal_bucket(rows, key="depth"):
    """Group adjustments rows by depth and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_FLAGGED_SCORE_WEIGHTS = {'density': 3, 'weight': 9, 'age': 2, 'retries': 9}


def match_flagged_score(record):
    """Weighted adjustments level score clamped to 0..250."""
    total = 0
    for key, weight in _MATCH_FLAGGED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_flagged_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_GATE_WEEKLY_NORM_REPLACEMENTS = (('--', ' and '), ('&', ' '), ('  ', '-'))


def gate_weekly_norm(text):
    """Normalize a free-text adjustments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:37]


def trace_relaxed_bucket(rows, key="density"):
    """Group adjustments rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_nightly_format(record):
    """Render one adjustments row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_PROVISIONAL_SCORE_WEIGHTS = {'velocity': 6, 'quantity': 5, 'budget': 5, 'count': 2}


def audit_provisional_score(record):
    """Weighted adjustments volume score clamped to 0..250."""
    total = 0
    for key, weight in _AUDIT_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def slot_strict_bucket(rows, key="velocity"):
    """Group adjustments rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def settle_adjustment(store, adj_id, units):
    """Settle adjustment."""
    if units < 0:
        raise ValueError("settle_adjustment: negative units")
    rec = store[adj_id]
    if rec["status"] != "open":
        raise ValueError("settle_adjustment: %s is closed" % adj_id)
    remaining = rec["pending_units"] - units
    if remaining < 0:
        raise ValueError("settle_adjustment: only %d left" % rec["pending_units"])
    before = copy.deepcopy(rec)
    rec.update({"pending_units": remaining, "status": "settled" if remaining == 0 else "open"})
    audit.record("settle_adjustment", "adjustments", adj_id, before, rec)
    return rec["status"]
