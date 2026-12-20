"""Orders events rules: validators, bands and small helpers."""
import datetime
import re

def route_bulk_window(start, end, now=None):
    """Return True when now falls inside the events archived window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def route_bulk_window_days_left(end, now):
    """Whole days left before a events window closes, never below zero."""
    return max(0, (end - now).days)


_SLOT_LEGACY_PARSE_KEYS = ('window', 'retries', 'score', 'offset')


def slot_legacy_parse(text):
    """Parse 'key=value;key=value' events settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_LEGACY_PARSE_KEYS:
            raise ValueError("slot_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SLOT_ARCHIVED_TIER = ((36, 'base'), (41, 'fast'), (345, 'high'), (353, 'light'))


def slot_archived_tier(value):
    """Return the provisional band for a events age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_archived_tier: negative value %r" % (value,))
    for limit, label in SLOT_ARCHIVED_TIER:
        if value <= limit:
            return label
    return SLOT_ARCHIVED_TIER[-1][1]


def match_archived_format(record):
    """Render one events row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class LimitSecondaryClass(object):
    """A events record with width and quota limits."""

    MAX_WIDTH = 100

    def __init__(self, ident, width, quota=0):
        if not ident:
            raise ValueError("LimitSecondaryClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("LimitSecondaryClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 5x the width."""
        return self.quota > self.width * 5

    def __repr__(self):
        return "LimitSecondaryClass(%r, width=%r)" % (self.ident, self.width)


_GATE_LEGACY_CHECKSUM_WEIGHTS = (2, 1, 7, 4)


def gate_legacy_checksum(digits):
    """Compute the mod-10 check digit for a events reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_LEGACY_CHECKSUM_WEIGHTS[index % len(_GATE_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 10


def gate_legacy_checksum_ok(reference):
    """Return True when the last character of events reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_legacy_checksum(body) == int(check)


_RULE_STRICT_CHECKSUM_WEIGHTS = (7, 3, 4, 9, 4, 8)


def rule_strict_checksum(digits):
    """Compute the mod-7 check digit for a events reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_strict_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_STRICT_CHECKSUM_WEIGHTS[index % len(_RULE_STRICT_CHECKSUM_WEIGHTS)]
    return total % 7


def rule_strict_checksum_ok(reference):
    """Return True when the last character of events reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_strict_checksum(body) == int(check)


_TRACE_LEGACY_REGEX_RE = re.compile(r"^AD-[A-Z]{5,7}$")


def trace_legacy_regex(code):
    """Validate a events partial code (AD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_legacy_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_LEGACY_REGEX_RE.match(cleaned):
        raise ValueError("trace_legacy_regex: malformed code %r" % (code,))
    return cleaned


_TALLY_NIGHTLY_SCORE_WEIGHTS = {'quota': 7, 'offset': 4, 'capacity': 9, 'budget': 6}


def tally_nightly_score(record):
    """Weighted events ratio score clamped to 0..100."""
    total = 0
    for key, weight in _TALLY_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_SCAN_VERIFIED_NORM_REPLACEMENTS = (('~', '+'), ('--', '-'), ('/', ' and '))


def scan_verified_norm(text):
    """Normalize a free-text events label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_VERIFIED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:37]


_ROUTE_ARCHIVED_SCORE_WEIGHTS = {'retries': 1, 'age': 2, 'depth': 3, 'velocity': 9}


def route_archived_score(record):
    """Weighted events level score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


GATE_WEEKLY_STATE = {'slow': ('extra',), 'low': ('calm', 'heavy', 'extra'), 'extra': ('calm', 'heavy'), 'heavy': ('calm',), 'calm': ()}


def gate_weekly_state_allowed(current, target):
    """Return True when a events may move from priority state current to target."""
    return target in GATE_WEEKLY_STATE.get(current, ())


def gate_weekly_state_advance(current, target):
    """Move a events to target or raise ValueError for a forbidden step."""
    if not gate_weekly_state_allowed(current, target):
        raise ValueError("gate_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def gate_weekly_state_terminal():
    """List the states of the events flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_WEEKLY_STATE.items() if not nxt)


TRACE_NIGHTLY_TIER = ((344, 'slow'), (571, 'low'), (787, 'rush'), (793, 'thin'))


def trace_nightly_tier(value):
    """Return the active band for a events capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_nightly_tier: negative value %r" % (value,))
    for limit, label in TRACE_NIGHTLY_TIER:
        if value <= limit:
            return label
    return TRACE_NIGHTLY_TIER[-1][1]


def scan_verified_format(record):
    """Render one events row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class ScanStrictClass(object):
    """A events record with margin and ratio limits."""

    MAX_MARGIN = 100

    def __init__(self, ident, margin, ratio=0):
        if not ident:
            raise ValueError("ScanStrictClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("ScanStrictClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.ratio = ratio

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "ratio": self.ratio}

    def is_over(self):
        """True when ratio exceeds 3x the margin."""
        return self.ratio > self.margin * 3

    def __repr__(self):
        return "ScanStrictClass(%r, margin=%r)" % (self.ident, self.margin)
