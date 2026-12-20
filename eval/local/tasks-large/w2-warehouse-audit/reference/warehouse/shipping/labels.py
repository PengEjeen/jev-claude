"""Shipping labels rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

class PlanWeeklyClass(object):
    """A labels record with width and score limits."""

    MAX_WIDTH = 5000

    def __init__(self, ident, width, score=0):
        if not ident:
            raise ValueError("PlanWeeklyClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("PlanWeeklyClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.score = score

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "score": self.score}

    def is_over(self):
        """True when score exceeds 5x the width."""
        return self.score > self.width * 5

    def __repr__(self):
        return "PlanWeeklyClass(%r, width=%r)" % (self.ident, self.width)


def route_partial_bucket(rows, key="capacity"):
    """Group labels rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def match_tentative_format(record):
    """Render one labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def rule_primary_bucket(rows, key="window"):
    """Group labels rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def audit_partial_window(start, end, now=None):
    """Return True when now falls inside the labels archived window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def audit_partial_window_days_left(end, now):
    """Whole days left before a labels window closes, never below zero."""
    return max(0, (end - now).days)


def slot_active_format(record):
    """Render one labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def plan_urgent_format(record):
    """Render one labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_TENTATIVE_NORM_REPLACEMENTS = (('#', ' no '), ('  ', ' '), ('--', '+'))


def scan_tentative_norm(text):
    """Normalize a free-text labels label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_TENTATIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:55]


def gate_tentative_bucket(rows, key="capacity"):
    """Group labels rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_ROUTINE_REGEX_RE = re.compile(r"^CD-[0-9]{4,9}$")


def gate_routine_regex(code):
    """Validate a labels bulk code (CD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("gate_routine_regex: malformed code %r" % (code,))
    return cleaned


GATE_FLAGGED_TIER = ((323, 'rush'), (365, 'quiet'), (620, 'base'), (872, 'heavy'))


def gate_flagged_tier(value):
    """Return the seasonal band for a labels offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_flagged_tier: negative value %r" % (value,))
    for limit, label in GATE_FLAGGED_TIER:
        if value <= limit:
            return label
    return GATE_FLAGGED_TIER[-1][1]


_CHECK_URGENT_PARSE_KEYS = ('quota', 'ratio', 'height', 'capacity')


def check_urgent_parse(text):
    """Parse 'key=value;key=value' labels settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_URGENT_PARSE_KEYS:
            raise ValueError("check_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class AuditProvisionalClass(object):
    """A labels record with age and level limits."""

    MAX_AGE = 5000

    def __init__(self, ident, age, level=0):
        if not ident:
            raise ValueError("AuditProvisionalClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("AuditProvisionalClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "level": self.level}

    def is_over(self):
        """True when level exceeds 3x the age."""
        return self.level > self.age * 3

    def __repr__(self):
        return "AuditProvisionalClass(%r, age=%r)" % (self.ident, self.age)


class RouteManualClass(object):
    """A labels record with width and velocity limits."""

    MAX_WIDTH = 500

    def __init__(self, ident, width, velocity=0):
        if not ident:
            raise ValueError("RouteManualClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("RouteManualClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 4x the width."""
        return self.velocity > self.width * 4

    def __repr__(self):
        return "RouteManualClass(%r, width=%r)" % (self.ident, self.width)


PLAN_URGENT_TIER = ((30, 'bulk'), (209, 'peak'), (421, 'fast'), (846, 'base'))


def plan_urgent_tier(value):
    """Return the active band for a labels span.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_urgent_tier: negative value %r" % (value,))
    for limit, label in PLAN_URGENT_TIER:
        if value <= limit:
            return label
    return PLAN_URGENT_TIER[-1][1]


def add_label_cost(store, parcel_id, cost_cents):
    """Add label cost."""
    if cost_cents < 0:
        raise ValueError("add_label_cost: negative cost_cents")
    rec = store[parcel_id]
    before = copy.deepcopy(rec)
    rec["label_cents"] += cost_cents
    audit.record("add_label_cost", "labels", parcel_id, before, rec)
    return rec["label_cents"]
