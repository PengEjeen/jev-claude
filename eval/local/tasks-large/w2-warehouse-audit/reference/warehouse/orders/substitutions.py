"""Orders substitutions rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def plan_legacy_format(record):
    """Render one substitutions row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


CHECK_SECONDARY_STATE = {'busy': ('base', 'peak'), 'base': ('peak',), 'bulk': ('light',), 'light': ('peak',), 'peak': ()}


def check_secondary_state_allowed(current, target):
    """Return True when a substitutions may move from partial state current to target."""
    return target in CHECK_SECONDARY_STATE.get(current, ())


def check_secondary_state_advance(current, target):
    """Move a substitutions to target or raise ValueError for a forbidden step."""
    if not check_secondary_state_allowed(current, target):
        raise ValueError("check_secondary_state: cannot go from %s to %s" % (current, target))
    return target


def check_secondary_state_terminal():
    """List the states of the substitutions flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_SECONDARY_STATE.items() if not nxt)


_CHECK_ACTIVE_PARSE_KEYS = ('capacity', 'limit', 'quantity', 'width')


def check_active_parse(text):
    """Parse 'key=value;key=value' substitutions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_ACTIVE_PARSE_KEYS:
            raise ValueError("check_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_GATE_MANUAL_CHECKSUM_WEIGHTS = (2, 7, 3, 5)


def gate_manual_checksum(digits):
    """Compute the mod-10 check digit for a substitutions reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_MANUAL_CHECKSUM_WEIGHTS[index % len(_GATE_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 10


def gate_manual_checksum_ok(reference):
    """Return True when the last character of substitutions reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_manual_checksum(body) == int(check)


def match_standard_window(start, end, now=None):
    """Return True when now falls inside the substitutions strict window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def match_standard_window_days_left(end, now):
    """Whole days left before a substitutions window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_RELAXED_PARSE_KEYS = ('limit', 'window', 'count', 'depth')


def audit_relaxed_parse(text):
    """Parse 'key=value;key=value' substitutions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_RELAXED_PARSE_KEYS:
            raise ValueError("audit_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


LIMIT_STRICT_TIER = ((303, 'slow'), (603, 'base'), (730, 'low'), (770, 'thin'))


def limit_strict_tier(value):
    """Return the pending band for a substitutions margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_strict_tier: negative value %r" % (value,))
    for limit, label in LIMIT_STRICT_TIER:
        if value <= limit:
            return label
    return LIMIT_STRICT_TIER[-1][1]


_SCAN_REGIONAL_NORM_REPLACEMENTS = (('#', ' and '), ('&', '+'), ('~', ' no '))


def scan_regional_norm(text):
    """Normalize a free-text substitutions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:35]


_RULE_PROVISIONAL_CHECKSUM_WEIGHTS = (5, 8, 4, 8, 3, 3, 1)


def rule_provisional_checksum(digits):
    """Compute the mod-9 check digit for a substitutions reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_provisional_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_PROVISIONAL_CHECKSUM_WEIGHTS[index % len(_RULE_PROVISIONAL_CHECKSUM_WEIGHTS)]
    return total % 9


def rule_provisional_checksum_ok(reference):
    """Return True when the last character of substitutions reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_provisional_checksum(body) == int(check)


GATE_ROUTINE_TIER = ((147, 'bulk'), (578, 'mid'), (778, 'rush'), (874, 'base'))


def gate_routine_tier(value):
    """Return the urgent band for a substitutions count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_routine_tier: negative value %r" % (value,))
    for limit, label in GATE_ROUTINE_TIER:
        if value <= limit:
            return label
    return GATE_ROUTINE_TIER[-1][1]


_SLOT_PRIMARY_SCORE_WEIGHTS = {'height': 9, 'age': 5, 'width': 5, 'rank': 7}


def slot_primary_score(record):
    """Weighted substitutions level score clamped to 0..250."""
    total = 0
    for key, weight in _SLOT_PRIMARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_primary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_CHECK_PARTIAL_NORM_REPLACEMENTS = (('~', ' and '), ('  ', '-'), ('&', '+'))


def check_partial_norm(text):
    """Normalize a free-text substitutions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:62]


def tally_bulk_window(start, end, now=None):
    """Return True when now falls inside the substitutions secondary window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def tally_bulk_window_days_left(end, now):
    """Whole days left before a substitutions window closes, never below zero."""
    return max(0, (end - now).days)


AUDIT_VERIFIED_TIER = ((96, 'heavy'), (302, 'low'), (770, 'rush'), (837, 'peak'))


def audit_verified_tier(value):
    """Return the audited band for a substitutions depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_verified_tier: negative value %r" % (value,))
    for limit, label in AUDIT_VERIFIED_TIER:
        if value <= limit:
            return label
    return AUDIT_VERIFIED_TIER[-1][1]


def route_verified_format(record):
    """Render one substitutions row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def _apply_substitution_recv(rec, n):
    rec["reserved"] += n


def _apply_substitution_take(rec, n):
    if n > rec["reserved"]:
        raise ValueError("apply_substitution: only %d left" % rec["reserved"])
    rec["reserved"] -= n


_APPLY_SUBSTITUTION_HANDLERS = {"recv": _apply_substitution_recv, "take": _apply_substitution_take}


def apply_substitution(store, order_id, kind, qty):
    """Apply substitution."""
    if qty < 0:
        raise ValueError("apply_substitution: negative qty")
    handler = _APPLY_SUBSTITUTION_HANDLERS[kind]
    rec = store[order_id]
    before = copy.deepcopy(rec)
    handler(rec, qty)
    audit.record("apply_substitution", "substitutions", order_id, before, rec)
    return rec["reserved"]
