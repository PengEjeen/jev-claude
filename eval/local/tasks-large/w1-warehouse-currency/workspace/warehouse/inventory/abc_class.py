"""Inventory abc class rules: validators, bands and small helpers."""
import datetime
import re

_SCAN_PENDING_PARSE_KEYS = ('level', 'ratio', 'retries', 'capacity')


def scan_pending_parse(text):
    """Parse 'key=value;key=value' abc class settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_PENDING_PARSE_KEYS:
            raise ValueError("scan_pending_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_GATE_MANUAL_NORM_REPLACEMENTS = (('/', '-'), ('&', ' '), ('_', ' and '))


def gate_manual_norm(text):
    """Normalize a free-text abc class label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:59]


_ROUTE_REGIONAL_PARSE_KEYS = ('margin', 'width', 'height', 'level')


def route_regional_parse(text):
    """Parse 'key=value;key=value' abc class settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_REGIONAL_PARSE_KEYS:
            raise ValueError("route_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def gate_strict_format(record):
    """Render one abc class row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_NIGHTLY_REGEX_RE = re.compile(r"^GP-[A-Z]{6,12}$")


def scan_nightly_regex(code):
    """Validate a abc class legacy code (GP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("scan_nightly_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_PRIMARY_REGEX_RE = re.compile(r"^PN-[A-Z0-9]{6,10}$")


def limit_primary_regex(code):
    """Validate a abc class regional code (PN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("limit_primary_regex: malformed code %r" % (code,))
    return cleaned


_PLAN_MANUAL_NORM_REPLACEMENTS = (('_', ' and '), ('&', '+'), ('~', ' no '))


def plan_manual_norm(text):
    """Normalize a free-text abc class label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:33]


LIMIT_LEGACY_TIER = ((385, 'wide'), (567, 'bulk'), (793, 'fast'), (871, 'high'))


def limit_legacy_tier(value):
    """Return the nightly band for a abc class capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_legacy_tier: negative value %r" % (value,))
    for limit, label in LIMIT_LEGACY_TIER:
        if value <= limit:
            return label
    return LIMIT_LEGACY_TIER[-1][1]


class LimitStrictClass(object):
    """A abc class record with level and rank limits."""

    MAX_LEVEL = 1000

    def __init__(self, ident, level, rank=0):
        if not ident:
            raise ValueError("LimitStrictClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("LimitStrictClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 3x the level."""
        return self.rank > self.level * 3

    def __repr__(self):
        return "LimitStrictClass(%r, level=%r)" % (self.ident, self.level)


_SCAN_ARCHIVED_REGEX_RE = re.compile(r"^GAJ-[A-F0-9]{6,12}$")


def scan_archived_regex(code):
    """Validate a abc class standard code (GAJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("scan_archived_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_ACTIVE_PARSE_KEYS = ('quantity', 'width', 'capacity', 'window')


def match_active_parse(text):
    """Parse 'key=value;key=value' abc class settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_ACTIVE_PARSE_KEYS:
            raise ValueError("match_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TRACE_RELAXED_PARSE_KEYS = ('retries', 'capacity', 'margin', 'weight')


def trace_relaxed_parse(text):
    """Parse 'key=value;key=value' abc class settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_RELAXED_PARSE_KEYS:
            raise ValueError("trace_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class ScanNightlyClass(object):
    """A abc class record with quota and density limits."""

    MAX_QUOTA = 500

    def __init__(self, ident, quota, density=0):
        if not ident:
            raise ValueError("ScanNightlyClass needs an ident")
        if not 0 <= quota <= self.MAX_QUOTA:
            raise ValueError("ScanNightlyClass quota out of range: %r" % (quota,))
        self.ident = ident
        self.quota = quota
        self.density = density

    def to_dict(self):
        return {"ident": self.ident, "quota": self.quota, "density": self.density}

    def is_over(self):
        """True when density exceeds 5x the quota."""
        return self.density > self.quota * 5

    def __repr__(self):
        return "ScanNightlyClass(%r, quota=%r)" % (self.ident, self.quota)


_SLOT_REGIONAL_SCORE_WEIGHTS = {'age': 6, 'count': 7, 'level': 3, 'depth': 3}


def slot_regional_score(record):
    """Weighted abc class volume score clamped to 0..250."""
    total = 0
    for key, weight in _SLOT_REGIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_regional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


class LimitSeasonalClass(object):
    """A abc class record with offset and count limits."""

    MAX_OFFSET = 1000

    def __init__(self, ident, offset, count=0):
        if not ident:
            raise ValueError("LimitSeasonalClass needs an ident")
        if not 0 <= offset <= self.MAX_OFFSET:
            raise ValueError("LimitSeasonalClass offset out of range: %r" % (offset,))
        self.ident = ident
        self.offset = offset
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "offset": self.offset, "count": self.count}

    def is_over(self):
        """True when count exceeds 4x the offset."""
        return self.count > self.offset * 4

    def __repr__(self):
        return "LimitSeasonalClass(%r, offset=%r)" % (self.ident, self.offset)
