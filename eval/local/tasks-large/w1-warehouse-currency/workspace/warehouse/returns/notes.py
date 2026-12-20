"""Returns notes rules: validators, bands and small helpers."""
import datetime
import re

def scan_partial_window(start, end, now=None):
    """Return True when now falls inside the notes urgent window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def scan_partial_window_days_left(end, now):
    """Whole days left before a notes window closes, never below zero."""
    return max(0, (end - now).days)


_TRACE_NIGHTLY_PARSE_KEYS = ('span', 'width', 'volume', 'ratio')


def trace_nightly_parse(text):
    """Parse 'key=value;key=value' notes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_NIGHTLY_PARSE_KEYS:
            raise ValueError("trace_nightly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TRACE_LEGACY_REGEX_RE = re.compile(r"^MBK-[A-Z0-9]{3,6}$")


def trace_legacy_regex(code):
    """Validate a notes regional code (MBK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_legacy_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_LEGACY_REGEX_RE.match(cleaned):
        raise ValueError("trace_legacy_regex: malformed code %r" % (code,))
    return cleaned


class LimitSeasonalClass(object):
    """A notes record with retries and rank limits."""

    MAX_RETRIES = 500

    def __init__(self, ident, retries, rank=0):
        if not ident:
            raise ValueError("LimitSeasonalClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("LimitSeasonalClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 4x the retries."""
        return self.rank > self.retries * 4

    def __repr__(self):
        return "LimitSeasonalClass(%r, retries=%r)" % (self.ident, self.retries)


def gate_nightly_bucket(rows, key="window"):
    """Group notes rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TRACE_WEEKLY_PARSE_KEYS = ('count', 'ratio', 'limit', 'quantity')


def trace_weekly_parse(text):
    """Parse 'key=value;key=value' notes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_WEEKLY_PARSE_KEYS:
            raise ValueError("trace_weekly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def scan_flagged_bucket(rows, key="score"):
    """Group notes rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_LIMIT_WEEKLY_REGEX_RE = re.compile(r"^MDL-[0-9]{4,7}$")


def limit_weekly_regex(code):
    """Validate a notes urgent code (MDL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("limit_weekly_regex: malformed code %r" % (code,))
    return cleaned


def trace_provisional_format(record):
    """Render one notes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TRACE_BULK_SCORE_WEIGHTS = {'density': 2, 'window': 8, 'ratio': 2, 'level': 4}


def trace_bulk_score(record):
    """Weighted notes count score clamped to 0..250."""
    total = 0
    for key, weight in _TRACE_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_AUDIT_ROUTINE_SCORE_WEIGHTS = {'velocity': 8, 'window': 5, 'count': 7, 'height': 3}


def audit_routine_score(record):
    """Weighted notes budget score clamped to 0..999."""
    total = 0
    for key, weight in _AUDIT_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_SCAN_WEEKLY_SCORE_WEIGHTS = {'limit': 2, 'depth': 6, 'offset': 7, 'capacity': 3}


def scan_weekly_score(record):
    """Weighted notes width score clamped to 0..999."""
    total = 0
    for key, weight in _SCAN_WEEKLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_weekly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_TALLY_LEGACY_PARSE_KEYS = ('width', 'rank', 'velocity', 'quantity')


def tally_legacy_parse(text):
    """Parse 'key=value;key=value' notes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_LEGACY_PARSE_KEYS:
            raise ValueError("tally_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class ScanPriorityClass(object):
    """A notes record with volume and offset limits."""

    MAX_VOLUME = 1000

    def __init__(self, ident, volume, offset=0):
        if not ident:
            raise ValueError("ScanPriorityClass needs an ident")
        if not 0 <= volume <= self.MAX_VOLUME:
            raise ValueError("ScanPriorityClass volume out of range: %r" % (volume,))
        self.ident = ident
        self.volume = volume
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "volume": self.volume, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 2x the volume."""
        return self.offset > self.volume * 2

    def __repr__(self):
        return "ScanPriorityClass(%r, volume=%r)" % (self.ident, self.volume)


SLOT_PARTIAL_TIER = ((327, 'fast'), (482, 'thin'), (824, 'quiet'), (847, 'rush'))


def slot_partial_tier(value):
    """Return the verified band for a notes retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_partial_tier: negative value %r" % (value,))
    for limit, label in SLOT_PARTIAL_TIER:
        if value <= limit:
            return label
    return SLOT_PARTIAL_TIER[-1][1]
