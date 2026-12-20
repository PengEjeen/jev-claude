"""Returns customers rules: validators, bands and small helpers."""
import datetime
import re

_SLOT_REGIONAL_NORM_REPLACEMENTS = (('~', '+'), ('/', ' and '), ('_', ' no '))


def slot_regional_norm(text):
    """Normalize a free-text customers label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:63]


_PLAN_STRICT_SCORE_WEIGHTS = {'limit': 8, 'quantity': 5, 'ratio': 2, 'margin': 9}


def plan_strict_score(record):
    """Weighted customers width score clamped to 0..100."""
    total = 0
    for key, weight in _PLAN_STRICT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_strict_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


RULE_SEASONAL_TIER = ((257, 'light'), (304, 'calm'), (427, 'high'), (882, 'busy'))


def rule_seasonal_tier(value):
    """Return the legacy band for a customers count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_seasonal_tier: negative value %r" % (value,))
    for limit, label in RULE_SEASONAL_TIER:
        if value <= limit:
            return label
    return RULE_SEASONAL_TIER[-1][1]


class RouteRoutineClass(object):
    """A customers record with height and level limits."""

    MAX_HEIGHT = 100

    def __init__(self, ident, height, level=0):
        if not ident:
            raise ValueError("RouteRoutineClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("RouteRoutineClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "level": self.level}

    def is_over(self):
        """True when level exceeds 5x the height."""
        return self.level > self.height * 5

    def __repr__(self):
        return "RouteRoutineClass(%r, height=%r)" % (self.ident, self.height)


_GATE_VERIFIED_CHECKSUM_WEIGHTS = (7, 7, 5, 1, 6)


def gate_verified_checksum(digits):
    """Compute the mod-7 check digit for a customers reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_VERIFIED_CHECKSUM_WEIGHTS[index % len(_GATE_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 7


def gate_verified_checksum_ok(reference):
    """Return True when the last character of customers reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_verified_checksum(body) == int(check)


def route_manual_window(start, end, now=None):
    """Return True when now falls inside the customers regional window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def route_manual_window_days_left(end, now):
    """Whole days left before a customers window closes, never below zero."""
    return max(0, (end - now).days)


def tally_active_bucket(rows, key="retries"):
    """Group customers rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_REGIONAL_REGEX_RE = re.compile(r"^PDJ-[0-9]{3,5}$")


def plan_regional_regex(code):
    """Validate a customers strict code (PDJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_regional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_REGIONAL_REGEX_RE.match(cleaned):
        raise ValueError("plan_regional_regex: malformed code %r" % (code,))
    return cleaned


_AUDIT_URGENT_NORM_REPLACEMENTS = (('_', ' '), ('--', '-'), ('~', ' no '))


def audit_urgent_norm(text):
    """Normalize a free-text customers label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_URGENT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:39]


def limit_secondary_window(start, end, now=None):
    """Return True when now falls inside the customers relaxed window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_secondary_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def limit_secondary_window_days_left(end, now):
    """Whole days left before a customers window closes, never below zero."""
    return max(0, (end - now).days)


def route_bulk_bucket(rows, key="width"):
    """Group customers rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def gate_partial_bucket(rows, key="density"):
    """Group customers rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SCAN_SECONDARY_PARSE_KEYS = ('velocity', 'density', 'quota', 'volume')


def scan_secondary_parse(text):
    """Parse 'key=value;key=value' customers settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_SECONDARY_PARSE_KEYS:
            raise ValueError("scan_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_ARCHIVED_REGEX_RE = re.compile(r"^KDJ-[A-Z]{6,12}$")


def match_archived_regex(code):
    """Validate a customers regional code (KDJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("match_archived_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_URGENT_SCORE_WEIGHTS = {'retries': 7, 'offset': 3, 'volume': 7, 'margin': 5}


def scan_urgent_score(record):
    """Weighted customers capacity score clamped to 0..250."""
    total = 0
    for key, weight in _SCAN_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))
