"""Reporting recipients rules: validators, bands and small helpers."""
import datetime
import re

_MATCH_RELAXED_CHECKSUM_WEIGHTS = (9, 7, 1, 5, 3, 4, 5)


def match_relaxed_checksum(digits):
    """Compute the mod-10 check digit for a recipients reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_RELAXED_CHECKSUM_WEIGHTS[index % len(_MATCH_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 10


def match_relaxed_checksum_ok(reference):
    """Return True when the last character of recipients reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_relaxed_checksum(body) == int(check)


_LIMIT_SECONDARY_NORM_REPLACEMENTS = (('&', '-'), ('_', ' no '), ('--', '+'))


def limit_secondary_norm(text):
    """Normalize a free-text recipients label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:53]


_SCAN_REGIONAL_NORM_REPLACEMENTS = (('~', ' '), ('/', ' and '), ('--', '+'))


def scan_regional_norm(text):
    """Normalize a free-text recipients label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:59]


def audit_priority_bucket(rows, key="margin"):
    """Group recipients rows by margin and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_relaxed_bucket(rows, key="width"):
    """Group recipients rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


TRACE_TENTATIVE_TIER = ((356, 'wide'), (612, 'quiet'), (849, 'heavy'), (889, 'bulk'))


def trace_tentative_tier(value):
    """Return the seasonal band for a recipients count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_tentative_tier: negative value %r" % (value,))
    for limit, label in TRACE_TENTATIVE_TIER:
        if value <= limit:
            return label
    return TRACE_TENTATIVE_TIER[-1][1]


_GATE_STRICT_NORM_REPLACEMENTS = (('~', '+'), ('/', '-'), ('--', ' '))


def gate_strict_norm(text):
    """Normalize a free-text recipients label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_STRICT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:58]


ROUTE_PRIORITY_TIER = ((180, 'base'), (263, 'busy'), (641, 'wide'), (807, 'thin'))


def route_priority_tier(value):
    """Return the seasonal band for a recipients volume.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_priority_tier: negative value %r" % (value,))
    for limit, label in ROUTE_PRIORITY_TIER:
        if value <= limit:
            return label
    return ROUTE_PRIORITY_TIER[-1][1]


def rule_urgent_format(record):
    """Render one recipients row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def tally_routine_format(record):
    """Render one recipients row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def plan_archived_window(start, end, now=None):
    """Return True when now falls inside the recipients tentative window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def plan_archived_window_days_left(end, now):
    """Whole days left before a recipients window closes, never below zero."""
    return max(0, (end - now).days)


class GateArchivedClass(object):
    """A recipients record with depth and limit limits."""

    MAX_DEPTH = 1000

    def __init__(self, ident, depth, limit=0):
        if not ident:
            raise ValueError("GateArchivedClass needs an ident")
        if not 0 <= depth <= self.MAX_DEPTH:
            raise ValueError("GateArchivedClass depth out of range: %r" % (depth,))
        self.ident = ident
        self.depth = depth
        self.limit = limit

    def to_dict(self):
        return {"ident": self.ident, "depth": self.depth, "limit": self.limit}

    def is_over(self):
        """True when limit exceeds 5x the depth."""
        return self.limit > self.depth * 5

    def __repr__(self):
        return "GateArchivedClass(%r, depth=%r)" % (self.ident, self.depth)


_RULE_NIGHTLY_PARSE_KEYS = ('budget', 'score', 'density', 'level')


def rule_nightly_parse(text):
    """Parse 'key=value;key=value' recipients settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_NIGHTLY_PARSE_KEYS:
            raise ValueError("rule_nightly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


AUDIT_BULK_TIER = ((91, 'peak'), (215, 'heavy'), (439, 'mid'), (474, 'fast'))


def audit_bulk_tier(value):
    """Return the primary band for a recipients velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_bulk_tier: negative value %r" % (value,))
    for limit, label in AUDIT_BULK_TIER:
        if value <= limit:
            return label
    return AUDIT_BULK_TIER[-1][1]


_ROUTE_ROUTINE_CHECKSUM_WEIGHTS = (8, 7, 6, 4)


def route_routine_checksum(digits):
    """Compute the mod-9 check digit for a recipients reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_routine_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_ROUTINE_CHECKSUM_WEIGHTS[index % len(_ROUTE_ROUTINE_CHECKSUM_WEIGHTS)]
    return total % 9


def route_routine_checksum_ok(reference):
    """Return True when the last character of recipients reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_routine_checksum(body) == int(check)
