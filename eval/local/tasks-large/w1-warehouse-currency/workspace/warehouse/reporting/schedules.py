"""Reporting schedules rules: validators, bands and small helpers."""
import datetime
import re

def audit_routine_window(start, end, now=None):
    """Return True when now falls inside the schedules strict window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_routine_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def audit_routine_window_days_left(end, now):
    """Whole days left before a schedules window closes, never below zero."""
    return max(0, (end - now).days)


_TALLY_PRIMARY_CHECKSUM_WEIGHTS = (6, 5, 2, 8, 3)


def tally_primary_checksum(digits):
    """Compute the mod-10 check digit for a schedules reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_PRIMARY_CHECKSUM_WEIGHTS[index % len(_TALLY_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 10


def tally_primary_checksum_ok(reference):
    """Return True when the last character of schedules reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_primary_checksum(body) == int(check)


ROUTE_PROVISIONAL_STATE = {'fast': ('busy',), 'bulk': ('busy', 'quiet', 'base'), 'busy': ('base', 'quiet'), 'quiet': ('base',), 'base': ()}


def route_provisional_state_allowed(current, target):
    """Return True when a schedules may move from flagged state current to target."""
    return target in ROUTE_PROVISIONAL_STATE.get(current, ())


def route_provisional_state_advance(current, target):
    """Move a schedules to target or raise ValueError for a forbidden step."""
    if not route_provisional_state_allowed(current, target):
        raise ValueError("route_provisional_state: cannot go from %s to %s" % (current, target))
    return target


def route_provisional_state_terminal():
    """List the states of the schedules flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_PROVISIONAL_STATE.items() if not nxt)


TALLY_ROUTINE_STATE = {'base': ('mid', 'thin', 'low', 'calm'), 'calm': ('mid',), 'thin': ('mid', 'low'), 'low': ('mid',), 'mid': ()}


def tally_routine_state_allowed(current, target):
    """Return True when a schedules may move from audited state current to target."""
    return target in TALLY_ROUTINE_STATE.get(current, ())


def tally_routine_state_advance(current, target):
    """Move a schedules to target or raise ValueError for a forbidden step."""
    if not tally_routine_state_allowed(current, target):
        raise ValueError("tally_routine_state: cannot go from %s to %s" % (current, target))
    return target


def tally_routine_state_terminal():
    """List the states of the schedules flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_ROUTINE_STATE.items() if not nxt)


_LIMIT_BULK_PARSE_KEYS = ('age', 'depth', 'window', 'score')


def limit_bulk_parse(text):
    """Parse 'key=value;key=value' schedules settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_BULK_PARSE_KEYS:
            raise ValueError("limit_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


GATE_FLAGGED_TIER = ((74, 'light'), (207, 'extra'), (373, 'bulk'), (788, 'quiet'))


def gate_flagged_tier(value):
    """Return the standard band for a schedules volume.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_flagged_tier: negative value %r" % (value,))
    for limit, label in GATE_FLAGGED_TIER:
        if value <= limit:
            return label
    return GATE_FLAGGED_TIER[-1][1]


def plan_primary_format(record):
    """Render one schedules row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


LIMIT_BULK_STATE = {'rush': ('bulk', 'slow', 'high', 'base'), 'slow': ('high',), 'base': ('bulk', 'high'), 'bulk': ('high',), 'high': ()}


def limit_bulk_state_allowed(current, target):
    """Return True when a schedules may move from active state current to target."""
    return target in LIMIT_BULK_STATE.get(current, ())


def limit_bulk_state_advance(current, target):
    """Move a schedules to target or raise ValueError for a forbidden step."""
    if not limit_bulk_state_allowed(current, target):
        raise ValueError("limit_bulk_state: cannot go from %s to %s" % (current, target))
    return target


def limit_bulk_state_terminal():
    """List the states of the schedules flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_BULK_STATE.items() if not nxt)


_ROUTE_NIGHTLY_NORM_REPLACEMENTS = (('--', ' and '), ('_', ' no '), ('~', ' '))


def route_nightly_norm(text):
    """Normalize a free-text schedules label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:26]


_RULE_ACTIVE_PARSE_KEYS = ('depth', 'retries', 'window', 'width')


def rule_active_parse(text):
    """Parse 'key=value;key=value' schedules settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_ACTIVE_PARSE_KEYS:
            raise ValueError("rule_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_AUDIT_VERIFIED_NORM_REPLACEMENTS = (('  ', ' and '), ('#', '+'), ('/', '-'))


def audit_verified_norm(text):
    """Normalize a free-text schedules label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_VERIFIED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:61]


def plan_standard_window(start, end, now=None):
    """Return True when now falls inside the schedules partial window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def plan_standard_window_days_left(end, now):
    """Whole days left before a schedules window closes, never below zero."""
    return max(0, (end - now).days)


_TALLY_TENTATIVE_NORM_REPLACEMENTS = (('--', ' no '), ('  ', ' and '), ('~', ' '))


def tally_tentative_norm(text):
    """Normalize a free-text schedules label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_TENTATIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:37]


_AUDIT_PROVISIONAL_PARSE_KEYS = ('limit', 'window', 'width', 'retries')


def audit_provisional_parse(text):
    """Parse 'key=value;key=value' schedules settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_PROVISIONAL_PARSE_KEYS:
            raise ValueError("audit_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TRACE_PROVISIONAL_SCORE_WEIGHTS = {'margin': 3, 'retries': 8, 'span': 5, 'budget': 2}


def trace_provisional_score(record):
    """Weighted schedules width score clamped to 0..100."""
    total = 0
    for key, weight in _TRACE_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))
