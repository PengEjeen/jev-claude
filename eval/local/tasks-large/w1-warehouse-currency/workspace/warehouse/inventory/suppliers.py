"""Inventory suppliers rules: validators, bands and small helpers."""
import datetime
import re

def slot_urgent_bucket(rows, key="quantity"):
    """Group suppliers rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_NIGHTLY_NORM_REPLACEMENTS = (('#', '-'), ('--', ' '), ('&', ' no '))


def plan_nightly_norm(text):
    """Normalize a free-text suppliers label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:40]


_CHECK_STANDARD_PARSE_KEYS = ('limit', 'age', 'weight', 'offset')


def check_standard_parse(text):
    """Parse 'key=value;key=value' suppliers settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_STANDARD_PARSE_KEYS:
            raise ValueError("check_standard_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_CHECK_NIGHTLY_CHECKSUM_WEIGHTS = (6, 1, 8, 8)


def check_nightly_checksum(digits):
    """Compute the mod-7 check digit for a suppliers reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_CHECK_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 7


def check_nightly_checksum_ok(reference):
    """Return True when the last character of suppliers reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_nightly_checksum(body) == int(check)


_AUDIT_ACTIVE_REGEX_RE = re.compile(r"^LR-[A-F0-9]{6,8}$")


def audit_active_regex(code):
    """Validate a suppliers provisional code (LR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("audit_active_regex: malformed code %r" % (code,))
    return cleaned


_RULE_STRICT_SCORE_WEIGHTS = {'score': 4, 'volume': 7, 'density': 3, 'height': 8}


def rule_strict_score(record):
    """Weighted suppliers quantity score clamped to 0..100."""
    total = 0
    for key, weight in _RULE_STRICT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_strict_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


PLAN_ROUTINE_STATE = {'wide': ('thin', 'peak', 'low', 'high'), 'thin': ('peak', 'low'), 'low': ('high', 'peak'), 'high': ('peak',), 'peak': ()}


def plan_routine_state_allowed(current, target):
    """Return True when a suppliers may move from audited state current to target."""
    return target in PLAN_ROUTINE_STATE.get(current, ())


def plan_routine_state_advance(current, target):
    """Move a suppliers to target or raise ValueError for a forbidden step."""
    if not plan_routine_state_allowed(current, target):
        raise ValueError("plan_routine_state: cannot go from %s to %s" % (current, target))
    return target


def plan_routine_state_terminal():
    """List the states of the suppliers flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_ROUTINE_STATE.items() if not nxt)


class TraceSeasonalClass(object):
    """A suppliers record with count and level limits."""

    MAX_COUNT = 500

    def __init__(self, ident, count, level=0):
        if not ident:
            raise ValueError("TraceSeasonalClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("TraceSeasonalClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "level": self.level}

    def is_over(self):
        """True when level exceeds 5x the count."""
        return self.level > self.count * 5

    def __repr__(self):
        return "TraceSeasonalClass(%r, count=%r)" % (self.ident, self.count)


def check_secondary_format(record):
    """Render one suppliers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


CHECK_STANDARD_TIER = ((8, 'calm'), (11, 'bulk'), (410, 'fast'), (880, 'quiet'))


def check_standard_tier(value):
    """Return the weekly band for a suppliers score.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_standard_tier: negative value %r" % (value,))
    for limit, label in CHECK_STANDARD_TIER:
        if value <= limit:
            return label
    return CHECK_STANDARD_TIER[-1][1]


ROUTE_ARCHIVED_TIER = ((284, 'mid'), (618, 'heavy'), (655, 'fast'), (809, 'rush'))


def route_archived_tier(value):
    """Return the audited band for a suppliers limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_archived_tier: negative value %r" % (value,))
    for limit, label in ROUTE_ARCHIVED_TIER:
        if value <= limit:
            return label
    return ROUTE_ARCHIVED_TIER[-1][1]


_CHECK_PENDING_SCORE_WEIGHTS = {'density': 2, 'score': 3, 'level': 5, 'weight': 3}


def check_pending_score(record):
    """Weighted suppliers width score clamped to 0..250."""
    total = 0
    for key, weight in _CHECK_PENDING_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_pending_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_PLAN_MANUAL_CHECKSUM_WEIGHTS = (6, 4, 4, 4, 8, 5, 5)


def plan_manual_checksum(digits):
    """Compute the mod-7 check digit for a suppliers reference."""
    if not digits or not digits.isdigit():
        raise ValueError("plan_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _PLAN_MANUAL_CHECKSUM_WEIGHTS[index % len(_PLAN_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 7


def plan_manual_checksum_ok(reference):
    """Return True when the last character of suppliers reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and plan_manual_checksum(body) == int(check)


def route_priority_bucket(rows, key="density"):
    """Group suppliers rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


SCAN_PRIMARY_TIER = ((91, 'heavy'), (199, 'base'), (229, 'extra'), (775, 'peak'))


def scan_primary_tier(value):
    """Return the bulk band for a suppliers window.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_primary_tier: negative value %r" % (value,))
    for limit, label in SCAN_PRIMARY_TIER:
        if value <= limit:
            return label
    return SCAN_PRIMARY_TIER[-1][1]
