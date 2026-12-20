"""Reporting filters rules: validators, bands and small helpers."""
import datetime
import re

_SLOT_WEEKLY_REGEX_RE = re.compile(r"^CEW-[0-9]{3,5}$")


def slot_weekly_regex(code):
    """Validate a filters priority code (CEW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("slot_weekly_regex: malformed code %r" % (code,))
    return cleaned


def gate_manual_format(record):
    """Render one filters row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def check_primary_bucket(rows, key="height"):
    """Group filters rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def audit_standard_format(record):
    """Render one filters row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TRACE_SECONDARY_PARSE_KEYS = ('density', 'score', 'count', 'age')


def trace_secondary_parse(text):
    """Parse 'key=value;key=value' filters settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_SECONDARY_PARSE_KEYS:
            raise ValueError("trace_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def gate_priority_format(record):
    """Render one filters row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_ROUTE_SEASONAL_SCORE_WEIGHTS = {'density': 5, 'level': 3, 'margin': 9, 'height': 8}


def route_seasonal_score(record):
    """Weighted filters capacity score clamped to 0..999."""
    total = 0
    for key, weight in _ROUTE_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


class CheckWeeklyClass(object):
    """A filters record with quantity and velocity limits."""

    MAX_QUANTITY = 5000

    def __init__(self, ident, quantity, velocity=0):
        if not ident:
            raise ValueError("CheckWeeklyClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("CheckWeeklyClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 3x the quantity."""
        return self.velocity > self.quantity * 3

    def __repr__(self):
        return "CheckWeeklyClass(%r, quantity=%r)" % (self.ident, self.quantity)


def scan_priority_bucket(rows, key="volume"):
    """Group filters rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_PRIMARY_REGEX_RE = re.compile(r"^FKJ-[A-Z0-9]{4,8}$")


def plan_primary_regex(code):
    """Validate a filters pending code (FKJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("plan_primary_regex: malformed code %r" % (code,))
    return cleaned


_TALLY_ROUTINE_PARSE_KEYS = ('count', 'score', 'budget', 'volume')


def tally_routine_parse(text):
    """Parse 'key=value;key=value' filters settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_ROUTINE_PARSE_KEYS:
            raise ValueError("tally_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


CHECK_PROVISIONAL_TIER = ((114, 'busy'), (221, 'base'), (302, 'calm'), (559, 'wide'))


def check_provisional_tier(value):
    """Return the strict band for a filters age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_provisional_tier: negative value %r" % (value,))
    for limit, label in CHECK_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return CHECK_PROVISIONAL_TIER[-1][1]


_TALLY_WEEKLY_SCORE_WEIGHTS = {'age': 3, 'ratio': 8, 'offset': 6, 'rank': 2}


def tally_weekly_score(record):
    """Weighted filters limit score clamped to 0..100."""
    total = 0
    for key, weight in _TALLY_WEEKLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_weekly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_SCAN_BULK_CHECKSUM_WEIGHTS = (1, 4, 9, 8, 2, 7, 6)


def scan_bulk_checksum(digits):
    """Compute the mod-7 check digit for a filters reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_bulk_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_BULK_CHECKSUM_WEIGHTS[index % len(_SCAN_BULK_CHECKSUM_WEIGHTS)]
    return total % 7


def scan_bulk_checksum_ok(reference):
    """Return True when the last character of filters reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_bulk_checksum(body) == int(check)


_SLOT_NIGHTLY_NORM_REPLACEMENTS = (('#', '-'), ('~', ' and '), ('/', ' no '))


def slot_nightly_norm(text):
    """Normalize a free-text filters label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:40]
