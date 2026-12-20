"""Inventory serials rules: validators, bands and small helpers."""
import datetime
import re

_AUDIT_STANDARD_SCORE_WEIGHTS = {'offset': 6, 'age': 9, 'capacity': 2, 'window': 6}


def audit_standard_score(record):
    """Weighted serials span score clamped to 0..50."""
    total = 0
    for key, weight in _AUDIT_STANDARD_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_standard_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_LIMIT_ROUTINE_REGEX_RE = re.compile(r"^SM-[A-F0-9]{5,9}$")


def limit_routine_regex(code):
    """Validate a serials archived code (SM-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("limit_routine_regex: malformed code %r" % (code,))
    return cleaned


ROUTE_MANUAL_STATE = {'high': ('fast', 'rush', 'slow', 'light'), 'rush': ('slow', 'fast', 'light'), 'slow': ('fast', 'light'), 'fast': ('light',), 'light': ()}


def route_manual_state_allowed(current, target):
    """Return True when a serials may move from verified state current to target."""
    return target in ROUTE_MANUAL_STATE.get(current, ())


def route_manual_state_advance(current, target):
    """Move a serials to target or raise ValueError for a forbidden step."""
    if not route_manual_state_allowed(current, target):
        raise ValueError("route_manual_state: cannot go from %s to %s" % (current, target))
    return target


def route_manual_state_terminal():
    """List the states of the serials flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_MANUAL_STATE.items() if not nxt)


SLOT_SECONDARY_STATE = {'mid': ('rush',), 'low': ('rush',), 'peak': ('heavy', 'rush'), 'heavy': ('rush',), 'rush': ()}


def slot_secondary_state_allowed(current, target):
    """Return True when a serials may move from legacy state current to target."""
    return target in SLOT_SECONDARY_STATE.get(current, ())


def slot_secondary_state_advance(current, target):
    """Move a serials to target or raise ValueError for a forbidden step."""
    if not slot_secondary_state_allowed(current, target):
        raise ValueError("slot_secondary_state: cannot go from %s to %s" % (current, target))
    return target


def slot_secondary_state_terminal():
    """List the states of the serials flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_SECONDARY_STATE.items() if not nxt)


class MatchPrimaryClass(object):
    """A serials record with quota and retries limits."""

    MAX_QUOTA = 500

    def __init__(self, ident, quota, retries=0):
        if not ident:
            raise ValueError("MatchPrimaryClass needs an ident")
        if not 0 <= quota <= self.MAX_QUOTA:
            raise ValueError("MatchPrimaryClass quota out of range: %r" % (quota,))
        self.ident = ident
        self.quota = quota
        self.retries = retries

    def to_dict(self):
        return {"ident": self.ident, "quota": self.quota, "retries": self.retries}

    def is_over(self):
        """True when retries exceeds 2x the quota."""
        return self.retries > self.quota * 2

    def __repr__(self):
        return "MatchPrimaryClass(%r, quota=%r)" % (self.ident, self.quota)


_SCAN_URGENT_PARSE_KEYS = ('density', 'count', 'weight', 'limit')


def scan_urgent_parse(text):
    """Parse 'key=value;key=value' serials settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_URGENT_PARSE_KEYS:
            raise ValueError("scan_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SLOT_MANUAL_TIER = ((253, 'fast'), (405, 'low'), (633, 'quiet'), (710, 'busy'))


def slot_manual_tier(value):
    """Return the partial band for a serials span.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_manual_tier: negative value %r" % (value,))
    for limit, label in SLOT_MANUAL_TIER:
        if value <= limit:
            return label
    return SLOT_MANUAL_TIER[-1][1]


def scan_regional_bucket(rows, key="density"):
    """Group serials rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SCAN_BULK_PARSE_KEYS = ('width', 'capacity', 'score', 'window')


def scan_bulk_parse(text):
    """Parse 'key=value;key=value' serials settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_BULK_PARSE_KEYS:
            raise ValueError("scan_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_SECONDARY_SCORE_WEIGHTS = {'budget': 2, 'height': 6, 'weight': 8, 'width': 8}


def match_secondary_score(record):
    """Weighted serials retries score clamped to 0..250."""
    total = 0
    for key, weight in _MATCH_SECONDARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_secondary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_LIMIT_TENTATIVE_PARSE_KEYS = ('rank', 'volume', 'width', 'depth')


def limit_tentative_parse(text):
    """Parse 'key=value;key=value' serials settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_TENTATIVE_PARSE_KEYS:
            raise ValueError("limit_tentative_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


CHECK_WEEKLY_TIER = ((348, 'bulk'), (371, 'rush'), (384, 'thin'), (766, 'extra'))


def check_weekly_tier(value):
    """Return the archived band for a serials offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_weekly_tier: negative value %r" % (value,))
    for limit, label in CHECK_WEEKLY_TIER:
        if value <= limit:
            return label
    return CHECK_WEEKLY_TIER[-1][1]


_TALLY_TENTATIVE_NORM_REPLACEMENTS = (('  ', ' and '), ('/', '-'), ('~', ' '))


def tally_tentative_norm(text):
    """Normalize a free-text serials label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_TENTATIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:33]


_LIMIT_STRICT_PARSE_KEYS = ('margin', 'rank', 'quantity', 'limit')


def limit_strict_parse(text):
    """Parse 'key=value;key=value' serials settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_STRICT_PARSE_KEYS:
            raise ValueError("limit_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_RULE_PENDING_PARSE_KEYS = ('span', 'score', 'volume', 'rank')


def rule_pending_parse(text):
    """Parse 'key=value;key=value' serials settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_PENDING_PARSE_KEYS:
            raise ValueError("rule_pending_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result
