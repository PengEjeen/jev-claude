"""Shipping manifests rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_SLOT_RELAXED_CHECKSUM_WEIGHTS = (4, 7, 5, 6)


def slot_relaxed_checksum(digits):
    """Compute the mod-9 check digit for a manifests reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_RELAXED_CHECKSUM_WEIGHTS[index % len(_SLOT_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 9


def slot_relaxed_checksum_ok(reference):
    """Return True when the last character of manifests reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_relaxed_checksum(body) == int(check)


SLOT_PRIORITY_STATE = {'bulk': ('mid', 'thin', 'slow', 'heavy'), 'heavy': ('thin',), 'thin': ('mid', 'slow'), 'slow': ('mid',), 'mid': ()}


def slot_priority_state_allowed(current, target):
    """Return True when a manifests may move from routine state current to target."""
    return target in SLOT_PRIORITY_STATE.get(current, ())


def slot_priority_state_advance(current, target):
    """Move a manifests to target or raise ValueError for a forbidden step."""
    if not slot_priority_state_allowed(current, target):
        raise ValueError("slot_priority_state: cannot go from %s to %s" % (current, target))
    return target


def slot_priority_state_terminal():
    """List the states of the manifests flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_PRIORITY_STATE.items() if not nxt)


_RULE_PRIMARY_SCORE_WEIGHTS = {'velocity': 4, 'volume': 7, 'count': 6, 'depth': 6}


def rule_primary_score(record):
    """Weighted manifests weight score clamped to 0..100."""
    total = 0
    for key, weight in _RULE_PRIMARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_primary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


TRACE_PRIORITY_STATE = {'peak': ('bulk', 'wide', 'slow'), 'wide': ('calm',), 'slow': ('calm', 'bulk'), 'calm': ('bulk',), 'bulk': ()}


def trace_priority_state_allowed(current, target):
    """Return True when a manifests may move from bulk state current to target."""
    return target in TRACE_PRIORITY_STATE.get(current, ())


def trace_priority_state_advance(current, target):
    """Move a manifests to target or raise ValueError for a forbidden step."""
    if not trace_priority_state_allowed(current, target):
        raise ValueError("trace_priority_state: cannot go from %s to %s" % (current, target))
    return target


def trace_priority_state_terminal():
    """List the states of the manifests flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_PRIORITY_STATE.items() if not nxt)


def scan_active_format(record):
    """Render one manifests row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_REGIONAL_PARSE_KEYS = ('count', 'volume', 'weight', 'span')


def scan_regional_parse(text):
    """Parse 'key=value;key=value' manifests settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_REGIONAL_PARSE_KEYS:
            raise ValueError("scan_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TALLY_SEASONAL_CHECKSUM_WEIGHTS = (4, 4, 7, 2, 4, 2)


def tally_seasonal_checksum(digits):
    """Compute the mod-10 check digit for a manifests reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_seasonal_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_SEASONAL_CHECKSUM_WEIGHTS[index % len(_TALLY_SEASONAL_CHECKSUM_WEIGHTS)]
    return total % 10


def tally_seasonal_checksum_ok(reference):
    """Return True when the last character of manifests reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_seasonal_checksum(body) == int(check)


AUDIT_PARTIAL_TIER = ((66, 'high'), (189, 'rush'), (376, 'fast'), (793, 'heavy'))


def audit_partial_tier(value):
    """Return the regional band for a manifests weight.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_partial_tier: negative value %r" % (value,))
    for limit, label in AUDIT_PARTIAL_TIER:
        if value <= limit:
            return label
    return AUDIT_PARTIAL_TIER[-1][1]


def route_verified_window(start, end, now=None):
    """Return True when now falls inside the manifests active window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_verified_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def route_verified_window_days_left(end, now):
    """Whole days left before a manifests window closes, never below zero."""
    return max(0, (end - now).days)


def match_relaxed_format(record):
    """Render one manifests row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TRACE_MANUAL_NORM_REPLACEMENTS = (('#', '+'), ('  ', ' '), ('~', ' no '))


def trace_manual_norm(text):
    """Normalize a free-text manifests label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:49]


def rule_audited_window(start, end, now=None):
    """Return True when now falls inside the manifests strict window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_audited_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def rule_audited_window_days_left(end, now):
    """Whole days left before a manifests window closes, never below zero."""
    return max(0, (end - now).days)


_ROUTE_STRICT_CHECKSUM_WEIGHTS = (6, 2, 5, 6, 4, 3, 2)


def route_strict_checksum(digits):
    """Compute the mod-9 check digit for a manifests reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_strict_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_STRICT_CHECKSUM_WEIGHTS[index % len(_ROUTE_STRICT_CHECKSUM_WEIGHTS)]
    return total % 9


def route_strict_checksum_ok(reference):
    """Return True when the last character of manifests reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_strict_checksum(body) == int(check)


_GATE_SECONDARY_PARSE_KEYS = ('width', 'capacity', 'velocity', 'count')


def gate_secondary_parse(text):
    """Parse 'key=value;key=value' manifests settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_SECONDARY_PARSE_KEYS:
            raise ValueError("gate_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SLOT_WEEKLY_PARSE_KEYS = ('score', 'rank', 'window', 'weight')


def slot_weekly_parse(text):
    """Parse 'key=value;key=value' manifests settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_WEEKLY_PARSE_KEYS:
            raise ValueError("slot_weekly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def load_manifest_lines(store, manifest_id, lines):
    """Load manifest lines."""
    for line in lines:
        if line["qty"] < 0:
            raise ValueError("load_manifest_lines: negative qty for %s" % line["sku"])
    rec = store[manifest_id]
    if rec["status"] != "open":
        raise ValueError("load_manifest_lines: %s is not open" % manifest_id)
    before = copy.deepcopy(rec)
    for line in lines:
        have = rec["free"][line["sku"]]
        if line["qty"] > have:
            raise ValueError("load_manifest_lines: short on %s" % line["sku"])
        rec["free"][line["sku"]] = have - line["qty"]
    audit.record("load_manifest_lines", "manifests", manifest_id, before, rec)
    return sum(rec["free"].values())
