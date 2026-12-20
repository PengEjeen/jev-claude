"""Reporting pivots rules: validators, bands and small helpers."""
import datetime
import re

_TALLY_MANUAL_CHECKSUM_WEIGHTS = (2, 6, 6, 4)


def tally_manual_checksum(digits):
    """Compute the mod-9 check digit for a pivots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_MANUAL_CHECKSUM_WEIGHTS[index % len(_TALLY_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 9


def tally_manual_checksum_ok(reference):
    """Return True when the last character of pivots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_manual_checksum(body) == int(check)


_TALLY_BULK_CHECKSUM_WEIGHTS = (7, 6, 8, 4)


def tally_bulk_checksum(digits):
    """Compute the mod-7 check digit for a pivots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_bulk_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_BULK_CHECKSUM_WEIGHTS[index % len(_TALLY_BULK_CHECKSUM_WEIGHTS)]
    return total % 7


def tally_bulk_checksum_ok(reference):
    """Return True when the last character of pivots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_bulk_checksum(body) == int(check)


_TRACE_REGIONAL_NORM_REPLACEMENTS = (('/', ' and '), ('~', ' '), ('--', '+'))


def trace_regional_norm(text):
    """Normalize a free-text pivots label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:61]


TALLY_RELAXED_STATE = {'mid': ('peak', 'wide'), 'high': ('wide',), 'wide': ('low', 'peak'), 'peak': ('low',), 'low': ()}


def tally_relaxed_state_allowed(current, target):
    """Return True when a pivots may move from flagged state current to target."""
    return target in TALLY_RELAXED_STATE.get(current, ())


def tally_relaxed_state_advance(current, target):
    """Move a pivots to target or raise ValueError for a forbidden step."""
    if not tally_relaxed_state_allowed(current, target):
        raise ValueError("tally_relaxed_state: cannot go from %s to %s" % (current, target))
    return target


def tally_relaxed_state_terminal():
    """List the states of the pivots flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_RELAXED_STATE.items() if not nxt)


SCAN_ACTIVE_TIER = ((264, 'calm'), (280, 'fast'), (519, 'busy'), (657, 'thin'))


def scan_active_tier(value):
    """Return the legacy band for a pivots age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_active_tier: negative value %r" % (value,))
    for limit, label in SCAN_ACTIVE_TIER:
        if value <= limit:
            return label
    return SCAN_ACTIVE_TIER[-1][1]


def plan_secondary_format(record):
    """Render one pivots row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_STRICT_CHECKSUM_WEIGHTS = (1, 1, 4, 3)


def audit_strict_checksum(digits):
    """Compute the mod-9 check digit for a pivots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("audit_strict_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _AUDIT_STRICT_CHECKSUM_WEIGHTS[index % len(_AUDIT_STRICT_CHECKSUM_WEIGHTS)]
    return total % 9


def audit_strict_checksum_ok(reference):
    """Return True when the last character of pivots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and audit_strict_checksum(body) == int(check)


_AUDIT_SECONDARY_NORM_REPLACEMENTS = (('_', ' no '), ('  ', ' and '), ('/', ' '))


def audit_secondary_norm(text):
    """Normalize a free-text pivots label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:48]


_LIMIT_RELAXED_PARSE_KEYS = ('quota', 'margin', 'level', 'density')


def limit_relaxed_parse(text):
    """Parse 'key=value;key=value' pivots settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_RELAXED_PARSE_KEYS:
            raise ValueError("limit_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def limit_primary_bucket(rows, key="height"):
    """Group pivots rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_LEGACY_NORM_REPLACEMENTS = (('_', ' '), ('--', ' no '), ('~', '-'))


def gate_legacy_norm(text):
    """Normalize a free-text pivots label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_LEGACY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:29]


_RULE_MANUAL_CHECKSUM_WEIGHTS = (1, 5, 4, 9, 3, 3)


def rule_manual_checksum(digits):
    """Compute the mod-7 check digit for a pivots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_MANUAL_CHECKSUM_WEIGHTS[index % len(_RULE_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 7


def rule_manual_checksum_ok(reference):
    """Return True when the last character of pivots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_manual_checksum(body) == int(check)


_SCAN_VERIFIED_CHECKSUM_WEIGHTS = (1, 4, 8, 3, 4, 9)


def scan_verified_checksum(digits):
    """Compute the mod-10 check digit for a pivots reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_VERIFIED_CHECKSUM_WEIGHTS[index % len(_SCAN_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 10


def scan_verified_checksum_ok(reference):
    """Return True when the last character of pivots reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_verified_checksum(body) == int(check)


def trace_routine_format(record):
    """Render one pivots row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def limit_archived_format(record):
    """Render one pivots row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")
