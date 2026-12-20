"""Billing tax codes rules: validators, bands and small helpers."""
import datetime
import re

_CHECK_RELAXED_CHECKSUM_WEIGHTS = (3, 5, 3, 6)


def check_relaxed_checksum(digits):
    """Compute the mod-7 check digit for a tax codes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_RELAXED_CHECKSUM_WEIGHTS[index % len(_CHECK_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 7


def check_relaxed_checksum_ok(reference):
    """Return True when the last character of tax codes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_relaxed_checksum(body) == int(check)


TRACE_PROVISIONAL_STATE = {'peak': ('bulk', 'low', 'slow', 'extra'), 'slow': ('bulk',), 'extra': ('bulk', 'low'), 'low': ('bulk',), 'bulk': ()}


def trace_provisional_state_allowed(current, target):
    """Return True when a tax codes may move from primary state current to target."""
    return target in TRACE_PROVISIONAL_STATE.get(current, ())


def trace_provisional_state_advance(current, target):
    """Move a tax codes to target or raise ValueError for a forbidden step."""
    if not trace_provisional_state_allowed(current, target):
        raise ValueError("trace_provisional_state: cannot go from %s to %s" % (current, target))
    return target


def trace_provisional_state_terminal():
    """List the states of the tax codes flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_PROVISIONAL_STATE.items() if not nxt)


_CHECK_VERIFIED_NORM_REPLACEMENTS = (('~', ' '), ('--', '-'), ('#', ' no '))


def check_verified_norm(text):
    """Normalize a free-text tax codes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_VERIFIED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:58]


_TRACE_AUDITED_SCORE_WEIGHTS = {'height': 1, 'level': 4, 'margin': 9, 'count': 9}


def trace_audited_score(record):
    """Weighted tax codes score score clamped to 0..100."""
    total = 0
    for key, weight in _TRACE_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_TRACE_URGENT_PARSE_KEYS = ('density', 'depth', 'quota', 'capacity')


def trace_urgent_parse(text):
    """Parse 'key=value;key=value' tax codes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_URGENT_PARSE_KEYS:
            raise ValueError("trace_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TRACE_PRIMARY_CHECKSUM_WEIGHTS = (9, 6, 2, 5, 8, 3)


def trace_primary_checksum(digits):
    """Compute the mod-10 check digit for a tax codes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_PRIMARY_CHECKSUM_WEIGHTS[index % len(_TRACE_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 10


def trace_primary_checksum_ok(reference):
    """Return True when the last character of tax codes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_primary_checksum(body) == int(check)


_SCAN_ROUTINE_REGEX_RE = re.compile(r"^HJ-[A-Z0-9]{5,10}$")


def scan_routine_regex(code):
    """Validate a tax codes legacy code (HJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("scan_routine_regex: malformed code %r" % (code,))
    return cleaned


_RULE_VERIFIED_CHECKSUM_WEIGHTS = (5, 7, 7, 9)


def rule_verified_checksum(digits):
    """Compute the mod-7 check digit for a tax codes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_VERIFIED_CHECKSUM_WEIGHTS[index % len(_RULE_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 7


def rule_verified_checksum_ok(reference):
    """Return True when the last character of tax codes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_verified_checksum(body) == int(check)


_SCAN_PARTIAL_REGEX_RE = re.compile(r"^JCL-[A-Z]{4,8}$")


def scan_partial_regex(code):
    """Validate a tax codes routine code (JCL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_partial_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_PARTIAL_REGEX_RE.match(cleaned):
        raise ValueError("scan_partial_regex: malformed code %r" % (code,))
    return cleaned


def match_tentative_format(record):
    """Render one tax codes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_PENDING_PARSE_KEYS = ('budget', 'span', 'offset', 'volume')


def audit_pending_parse(text):
    """Parse 'key=value;key=value' tax codes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_PENDING_PARSE_KEYS:
            raise ValueError("audit_pending_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def route_routine_format(record):
    """Render one tax codes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


ROUTE_PARTIAL_STATE = {'fast': ('busy', 'quiet'), 'extra': ('busy', 'bulk'), 'bulk': ('busy', 'quiet'), 'quiet': ('busy',), 'busy': ()}


def route_partial_state_allowed(current, target):
    """Return True when a tax codes may move from provisional state current to target."""
    return target in ROUTE_PARTIAL_STATE.get(current, ())


def route_partial_state_advance(current, target):
    """Move a tax codes to target or raise ValueError for a forbidden step."""
    if not route_partial_state_allowed(current, target):
        raise ValueError("route_partial_state: cannot go from %s to %s" % (current, target))
    return target


def route_partial_state_terminal():
    """List the states of the tax codes flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_PARTIAL_STATE.items() if not nxt)


_SLOT_REGIONAL_SCORE_WEIGHTS = {'limit': 7, 'volume': 5, 'ratio': 6, 'offset': 3}


def slot_regional_score(record):
    """Weighted tax codes retries score clamped to 0..250."""
    total = 0
    for key, weight in _SLOT_REGIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_regional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_RULE_STRICT_SCORE_WEIGHTS = {'offset': 6, 'margin': 9, 'count': 7, 'height': 6}


def rule_strict_score(record):
    """Weighted tax codes count score clamped to 0..50."""
    total = 0
    for key, weight in _RULE_STRICT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_strict_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))
