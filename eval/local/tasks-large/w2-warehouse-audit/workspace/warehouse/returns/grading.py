"""Returns grading rules: validators, bands and small helpers."""
import datetime
import re

_TRACE_NIGHTLY_SCORE_WEIGHTS = {'limit': 6, 'budget': 6, 'height': 6, 'margin': 2}


def trace_nightly_score(record):
    """Weighted grading score score clamped to 0..100."""
    total = 0
    for key, weight in _TRACE_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


class RouteActiveClass(object):
    """A grading record with depth and height limits."""

    MAX_DEPTH = 1000

    def __init__(self, ident, depth, height=0):
        if not ident:
            raise ValueError("RouteActiveClass needs an ident")
        if not 0 <= depth <= self.MAX_DEPTH:
            raise ValueError("RouteActiveClass depth out of range: %r" % (depth,))
        self.ident = ident
        self.depth = depth
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "depth": self.depth, "height": self.height}

    def is_over(self):
        """True when height exceeds 2x the depth."""
        return self.height > self.depth * 2

    def __repr__(self):
        return "RouteActiveClass(%r, depth=%r)" % (self.ident, self.depth)


_RULE_RELAXED_CHECKSUM_WEIGHTS = (1, 9, 7, 2, 3, 1, 4)


def rule_relaxed_checksum(digits):
    """Compute the mod-7 check digit for a grading reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_RELAXED_CHECKSUM_WEIGHTS[index % len(_RULE_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 7


def rule_relaxed_checksum_ok(reference):
    """Return True when the last character of grading reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_relaxed_checksum(body) == int(check)


_SCAN_STANDARD_REGEX_RE = re.compile(r"^TW-[0-9]{4,8}$")


def scan_standard_regex(code):
    """Validate a grading secondary code (TW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("scan_standard_regex: malformed code %r" % (code,))
    return cleaned


def route_routine_format(record):
    """Render one grading row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SLOT_ACTIVE_NORM_REPLACEMENTS = (('~', ' '), ('&', ' no '), ('--', '-'))


def slot_active_norm(text):
    """Normalize a free-text grading label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_ACTIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:64]


_PLAN_PRIMARY_PARSE_KEYS = ('density', 'velocity', 'retries', 'volume')


def plan_primary_parse(text):
    """Parse 'key=value;key=value' grading settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_PRIMARY_PARSE_KEYS:
            raise ValueError("plan_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def slot_routine_format(record):
    """Render one grading row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_CHECK_ACTIVE_CHECKSUM_WEIGHTS = (1, 1, 3, 8)


def check_active_checksum(digits):
    """Compute the mod-9 check digit for a grading reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_active_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_ACTIVE_CHECKSUM_WEIGHTS[index % len(_CHECK_ACTIVE_CHECKSUM_WEIGHTS)]
    return total % 9


def check_active_checksum_ok(reference):
    """Return True when the last character of grading reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_active_checksum(body) == int(check)


class GateManualClass(object):
    """A grading record with margin and depth limits."""

    MAX_MARGIN = 5000

    def __init__(self, ident, margin, depth=0):
        if not ident:
            raise ValueError("GateManualClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("GateManualClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 5x the margin."""
        return self.depth > self.margin * 5

    def __repr__(self):
        return "GateManualClass(%r, margin=%r)" % (self.ident, self.margin)


_MATCH_SECONDARY_NORM_REPLACEMENTS = (('#', '-'), ('/', '+'), ('  ', ' no '))


def match_secondary_norm(text):
    """Normalize a free-text grading label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:43]


_TALLY_RELAXED_PARSE_KEYS = ('score', 'weight', 'retries', 'quota')


def tally_relaxed_parse(text):
    """Parse 'key=value;key=value' grading settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_RELAXED_PARSE_KEYS:
            raise ValueError("tally_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_CHECK_PARTIAL_SCORE_WEIGHTS = {'span': 1, 'density': 1, 'retries': 3, 'height': 9}


def check_partial_score(record):
    """Weighted grading rank score clamped to 0..50."""
    total = 0
    for key, weight in _CHECK_PARTIAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_partial_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


class MatchManualClass(object):
    """A grading record with level and rank limits."""

    MAX_LEVEL = 1000

    def __init__(self, ident, level, rank=0):
        if not ident:
            raise ValueError("MatchManualClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("MatchManualClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 5x the level."""
        return self.rank > self.level * 5

    def __repr__(self):
        return "MatchManualClass(%r, level=%r)" % (self.ident, self.level)


_GATE_ARCHIVED_REGEX_RE = re.compile(r"^HL-[0-9]{3,8}$")


def gate_archived_regex(code):
    """Validate a grading routine code (HL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("gate_archived_regex: malformed code %r" % (code,))
    return cleaned


def format_grade_line(rec):
    """One display line for a record."""
    return "%-8s %6d %s" % (rec["status"], rec["on_hand"], "*" if rec.get("reserved") else "-")
