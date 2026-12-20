"""Reporting audits rules: validators, bands and small helpers."""
import datetime
import re

_CHECK_SEASONAL_REGEX_RE = re.compile(r"^HD-[A-F0-9]{6,12}$")


def check_seasonal_regex(code):
    """Validate a audits bulk code (HD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_seasonal_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_SEASONAL_REGEX_RE.match(cleaned):
        raise ValueError("check_seasonal_regex: malformed code %r" % (code,))
    return cleaned


_GATE_STRICT_PARSE_KEYS = ('span', 'quota', 'score', 'volume')


def gate_strict_parse(text):
    """Parse 'key=value;key=value' audits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_STRICT_PARSE_KEYS:
            raise ValueError("gate_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def slot_priority_format(record):
    """Render one audits row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_RELAXED_PARSE_KEYS = ('weight', 'ratio', 'limit', 'retries')


def scan_relaxed_parse(text):
    """Parse 'key=value;key=value' audits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_RELAXED_PARSE_KEYS:
            raise ValueError("scan_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_PLAN_PARTIAL_REGEX_RE = re.compile(r"^GP-[A-Z]{4,10}$")


def plan_partial_regex(code):
    """Validate a audits partial code (GP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_partial_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_PARTIAL_REGEX_RE.match(cleaned):
        raise ValueError("plan_partial_regex: malformed code %r" % (code,))
    return cleaned


def tally_urgent_bucket(rows, key="quantity"):
    """Group audits rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_RELAXED_CHECKSUM_WEIGHTS = (1, 5, 5, 6, 7, 7)


def check_relaxed_checksum(digits):
    """Compute the mod-9 check digit for a audits reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_RELAXED_CHECKSUM_WEIGHTS[index % len(_CHECK_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 9


def check_relaxed_checksum_ok(reference):
    """Return True when the last character of audits reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_relaxed_checksum(body) == int(check)


def trace_bulk_bucket(rows, key="weight"):
    """Group audits rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_BULK_REGEX_RE = re.compile(r"^TWN-[A-F0-9]{6,10}$")


def rule_bulk_regex(code):
    """Validate a audits standard code (TWN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_BULK_REGEX_RE.match(cleaned):
        raise ValueError("rule_bulk_regex: malformed code %r" % (code,))
    return cleaned


class RoutePendingClass(object):
    """A audits record with margin and ratio limits."""

    MAX_MARGIN = 5000

    def __init__(self, ident, margin, ratio=0):
        if not ident:
            raise ValueError("RoutePendingClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("RoutePendingClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.ratio = ratio

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "ratio": self.ratio}

    def is_over(self):
        """True when ratio exceeds 4x the margin."""
        return self.ratio > self.margin * 4

    def __repr__(self):
        return "RoutePendingClass(%r, margin=%r)" % (self.ident, self.margin)


def scan_pending_window(start, end, now=None):
    """Return True when now falls inside the audits strict window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def scan_pending_window_days_left(end, now):
    """Whole days left before a audits window closes, never below zero."""
    return max(0, (end - now).days)


def plan_standard_format(record):
    """Render one audits row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_PLAN_VERIFIED_REGEX_RE = re.compile(r"^DER-[A-Z0-9]{4,10}$")


def plan_verified_regex(code):
    """Validate a audits audited code (DER-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("plan_verified_regex: malformed code %r" % (code,))
    return cleaned


class CheckManualClass(object):
    """A audits record with density and age limits."""

    MAX_DENSITY = 1000

    def __init__(self, ident, density, age=0):
        if not ident:
            raise ValueError("CheckManualClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("CheckManualClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "age": self.age}

    def is_over(self):
        """True when age exceeds 2x the density."""
        return self.age > self.density * 2

    def __repr__(self):
        return "CheckManualClass(%r, density=%r)" % (self.ident, self.density)


SLOT_REGIONAL_STATE = {'thin': ('mid', 'light', 'wide', 'calm'), 'calm': ('wide', 'light', 'mid'), 'light': ('wide',), 'mid': ('wide',), 'wide': ()}


def slot_regional_state_allowed(current, target):
    """Return True when a audits may move from routine state current to target."""
    return target in SLOT_REGIONAL_STATE.get(current, ())


def slot_regional_state_advance(current, target):
    """Move a audits to target or raise ValueError for a forbidden step."""
    if not slot_regional_state_allowed(current, target):
        raise ValueError("slot_regional_state: cannot go from %s to %s" % (current, target))
    return target


def slot_regional_state_terminal():
    """List the states of the audits flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_REGIONAL_STATE.items() if not nxt)
