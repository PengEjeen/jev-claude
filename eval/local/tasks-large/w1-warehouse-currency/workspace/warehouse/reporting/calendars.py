"""Reporting calendars rules: validators, bands and small helpers."""
import datetime
import re

TALLY_FLAGGED_TIER = ((475, 'busy'), (529, 'peak'), (621, 'light'), (840, 'extra'))


def tally_flagged_tier(value):
    """Return the partial band for a calendars offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_flagged_tier: negative value %r" % (value,))
    for limit, label in TALLY_FLAGGED_TIER:
        if value <= limit:
            return label
    return TALLY_FLAGGED_TIER[-1][1]


_LIMIT_STANDARD_REGEX_RE = re.compile(r"^RR-[A-Z0-9]{6,10}$")


def limit_standard_regex(code):
    """Validate a calendars seasonal code (RR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("limit_standard_regex: malformed code %r" % (code,))
    return cleaned


_ROUTE_SECONDARY_NORM_REPLACEMENTS = (('  ', '-'), ('&', ' no '), ('/', ' '))


def route_secondary_norm(text):
    """Normalize a free-text calendars label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:50]


_SCAN_LEGACY_SCORE_WEIGHTS = {'count': 7, 'limit': 3, 'age': 8, 'score': 5}


def scan_legacy_score(record):
    """Weighted calendars budget score clamped to 0..50."""
    total = 0
    for key, weight in _SCAN_LEGACY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_legacy_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_CHECK_PRIORITY_NORM_REPLACEMENTS = (('&', '-'), ('#', ' no '), ('/', ' '))


def check_priority_norm(text):
    """Normalize a free-text calendars label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_PRIORITY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:29]


_ROUTE_ARCHIVED_CHECKSUM_WEIGHTS = (7, 9, 4, 7, 1, 8, 1)


def route_archived_checksum(digits):
    """Compute the mod-9 check digit for a calendars reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_archived_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_ARCHIVED_CHECKSUM_WEIGHTS[index % len(_ROUTE_ARCHIVED_CHECKSUM_WEIGHTS)]
    return total % 9


def route_archived_checksum_ok(reference):
    """Return True when the last character of calendars reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_archived_checksum(body) == int(check)


_LIMIT_PENDING_REGEX_RE = re.compile(r"^MF-[A-Z]{4,8}$")


def limit_pending_regex(code):
    """Validate a calendars priority code (MF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_pending_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_PENDING_REGEX_RE.match(cleaned):
        raise ValueError("limit_pending_regex: malformed code %r" % (code,))
    return cleaned


def limit_priority_format(record):
    """Render one calendars row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class GateWeeklyClass(object):
    """A calendars record with height and span limits."""

    MAX_HEIGHT = 5000

    def __init__(self, ident, height, span=0):
        if not ident:
            raise ValueError("GateWeeklyClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("GateWeeklyClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "span": self.span}

    def is_over(self):
        """True when span exceeds 4x the height."""
        return self.span > self.height * 4

    def __repr__(self):
        return "GateWeeklyClass(%r, height=%r)" % (self.ident, self.height)


CHECK_WEEKLY_STATE = {'low': ('slow', 'bulk'), 'slow': ('bulk', 'high', 'fast'), 'fast': ('high',), 'bulk': ('high',), 'high': ()}


def check_weekly_state_allowed(current, target):
    """Return True when a calendars may move from primary state current to target."""
    return target in CHECK_WEEKLY_STATE.get(current, ())


def check_weekly_state_advance(current, target):
    """Move a calendars to target or raise ValueError for a forbidden step."""
    if not check_weekly_state_allowed(current, target):
        raise ValueError("check_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def check_weekly_state_terminal():
    """List the states of the calendars flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_WEEKLY_STATE.items() if not nxt)


_TRACE_SECONDARY_PARSE_KEYS = ('score', 'margin', 'velocity', 'rank')


def trace_secondary_parse(text):
    """Parse 'key=value;key=value' calendars settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_SECONDARY_PARSE_KEYS:
            raise ValueError("trace_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_STANDARD_CHECKSUM_WEIGHTS = (8, 3, 3, 7, 9, 2)


def route_standard_checksum(digits):
    """Compute the mod-10 check digit for a calendars reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_standard_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_STANDARD_CHECKSUM_WEIGHTS[index % len(_ROUTE_STANDARD_CHECKSUM_WEIGHTS)]
    return total % 10


def route_standard_checksum_ok(reference):
    """Return True when the last character of calendars reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_standard_checksum(body) == int(check)


_MATCH_REGIONAL_NORM_REPLACEMENTS = (('#', ' '), ('_', '-'), ('&', ' no '))


def match_regional_norm(text):
    """Normalize a free-text calendars label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:46]


_SCAN_ROUTINE_SCORE_WEIGHTS = {'depth': 8, 'capacity': 4, 'window': 6, 'quantity': 6}


def scan_routine_score(record):
    """Weighted calendars quota score clamped to 0..100."""
    total = 0
    for key, weight in _SCAN_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def tally_strict_format(record):
    """Render one calendars row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")
