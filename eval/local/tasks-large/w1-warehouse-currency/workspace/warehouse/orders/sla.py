"""Orders sla rules: validators, bands and small helpers."""
import datetime
import re

def match_nightly_format(record):
    """Render one sla row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_ROUTE_ROUTINE_CHECKSUM_WEIGHTS = (3, 5, 7, 5)


def route_routine_checksum(digits):
    """Compute the mod-10 check digit for a sla reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_routine_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_ROUTINE_CHECKSUM_WEIGHTS[index % len(_ROUTE_ROUTINE_CHECKSUM_WEIGHTS)]
    return total % 10


def route_routine_checksum_ok(reference):
    """Return True when the last character of sla reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_routine_checksum(body) == int(check)


def gate_provisional_bucket(rows, key="margin"):
    """Group sla rows by margin and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def plan_legacy_format(record):
    """Render one sla row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def tally_seasonal_bucket(rows, key="quota"):
    """Group sla rows by quota and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_AUDITED_PARSE_KEYS = ('window', 'ratio', 'velocity', 'score')


def plan_audited_parse(text):
    """Parse 'key=value;key=value' sla settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_AUDITED_PARSE_KEYS:
            raise ValueError("plan_audited_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


ROUTE_SEASONAL_STATE = {'base': ('busy', 'low', 'fast', 'heavy'), 'busy': ('fast',), 'heavy': ('fast', 'low'), 'fast': ('low',), 'low': ()}


def route_seasonal_state_allowed(current, target):
    """Return True when a sla may move from weekly state current to target."""
    return target in ROUTE_SEASONAL_STATE.get(current, ())


def route_seasonal_state_advance(current, target):
    """Move a sla to target or raise ValueError for a forbidden step."""
    if not route_seasonal_state_allowed(current, target):
        raise ValueError("route_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def route_seasonal_state_terminal():
    """List the states of the sla flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_SEASONAL_STATE.items() if not nxt)


TRACE_AUDITED_STATE = {'bulk': ('thin', 'mid'), 'mid': ('rush', 'base'), 'base': ('rush', 'thin'), 'thin': ('rush',), 'rush': ()}


def trace_audited_state_allowed(current, target):
    """Return True when a sla may move from relaxed state current to target."""
    return target in TRACE_AUDITED_STATE.get(current, ())


def trace_audited_state_advance(current, target):
    """Move a sla to target or raise ValueError for a forbidden step."""
    if not trace_audited_state_allowed(current, target):
        raise ValueError("trace_audited_state: cannot go from %s to %s" % (current, target))
    return target


def trace_audited_state_terminal():
    """List the states of the sla flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_AUDITED_STATE.items() if not nxt)


CHECK_PRIMARY_TIER = ((39, 'mid'), (516, 'quiet'), (573, 'rush'), (770, 'high'))


def check_primary_tier(value):
    """Return the relaxed band for a sla limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_primary_tier: negative value %r" % (value,))
    for limit, label in CHECK_PRIMARY_TIER:
        if value <= limit:
            return label
    return CHECK_PRIMARY_TIER[-1][1]


_CHECK_NIGHTLY_PARSE_KEYS = ('quantity', 'velocity', 'weight', 'limit')


def check_nightly_parse(text):
    """Parse 'key=value;key=value' sla settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_NIGHTLY_PARSE_KEYS:
            raise ValueError("check_nightly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def slot_priority_format(record):
    """Render one sla row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_ROUTE_PRIORITY_NORM_REPLACEMENTS = (('&', ' '), ('#', '-'), ('~', '+'))


def route_priority_norm(text):
    """Normalize a free-text sla label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_PRIORITY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:28]


_PLAN_PROVISIONAL_PARSE_KEYS = ('weight', 'offset', 'height', 'quota')


def plan_provisional_parse(text):
    """Parse 'key=value;key=value' sla settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_PROVISIONAL_PARSE_KEYS:
            raise ValueError("plan_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_RULE_RELAXED_CHECKSUM_WEIGHTS = (4, 7, 5, 8, 9)


def rule_relaxed_checksum(digits):
    """Compute the mod-10 check digit for a sla reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_RELAXED_CHECKSUM_WEIGHTS[index % len(_RULE_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 10


def rule_relaxed_checksum_ok(reference):
    """Return True when the last character of sla reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_relaxed_checksum(body) == int(check)


_LIMIT_PROVISIONAL_SCORE_WEIGHTS = {'level': 8, 'quantity': 9, 'density': 3, 'margin': 7}


def limit_provisional_score(record):
    """Weighted sla span score clamped to 0..250."""
    total = 0
    for key, weight in _LIMIT_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))
