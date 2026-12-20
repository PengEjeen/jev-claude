"""Reporting rollups rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_MATCH_PARTIAL_SCORE_WEIGHTS = {'density': 9, 'quota': 2, 'score': 3, 'offset': 2}


def match_partial_score(record):
    """Weighted rollups offset score clamped to 0..100."""
    total = 0
    for key, weight in _MATCH_PARTIAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_partial_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_PLAN_BULK_REGEX_RE = re.compile(r"^GL-[A-F0-9]{4,9}$")


def plan_bulk_regex(code):
    """Validate a rollups pending code (GL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_BULK_REGEX_RE.match(cleaned):
        raise ValueError("plan_bulk_regex: malformed code %r" % (code,))
    return cleaned


_ROUTE_ROUTINE_REGEX_RE = re.compile(r"^WHC-[A-Z]{4,7}$")


def route_routine_regex(code):
    """Validate a rollups flagged code (WHC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("route_routine_regex: malformed code %r" % (code,))
    return cleaned


_CHECK_REGIONAL_NORM_REPLACEMENTS = (('_', '-'), ('/', ' no '), ('#', ' and '))


def check_regional_norm(text):
    """Normalize a free-text rollups label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:55]


class ScanAuditedClass(object):
    """A rollups record with age and weight limits."""

    MAX_AGE = 500

    def __init__(self, ident, age, weight=0):
        if not ident:
            raise ValueError("ScanAuditedClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("ScanAuditedClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.weight = weight

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "weight": self.weight}

    def is_over(self):
        """True when weight exceeds 4x the age."""
        return self.weight > self.age * 4

    def __repr__(self):
        return "ScanAuditedClass(%r, age=%r)" % (self.ident, self.age)


def scan_verified_window(start, end, now=None):
    """Return True when now falls inside the rollups seasonal window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_verified_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def scan_verified_window_days_left(end, now):
    """Whole days left before a rollups window closes, never below zero."""
    return max(0, (end - now).days)


MATCH_FLAGGED_STATE = {'low': ('thin', 'bulk', 'high', 'wide'), 'wide': ('bulk',), 'bulk': ('thin',), 'high': ('thin',), 'thin': ()}


def match_flagged_state_allowed(current, target):
    """Return True when a rollups may move from priority state current to target."""
    return target in MATCH_FLAGGED_STATE.get(current, ())


def match_flagged_state_advance(current, target):
    """Move a rollups to target or raise ValueError for a forbidden step."""
    if not match_flagged_state_allowed(current, target):
        raise ValueError("match_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def match_flagged_state_terminal():
    """List the states of the rollups flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_FLAGGED_STATE.items() if not nxt)


def route_provisional_bucket(rows, key="velocity"):
    """Group rollups rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_URGENT_NORM_REPLACEMENTS = (('&', ' no '), ('#', '+'), ('  ', ' and '))


def plan_urgent_norm(text):
    """Normalize a free-text rollups label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_URGENT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:41]


class TallyPendingClass(object):
    """A rollups record with age and capacity limits."""

    MAX_AGE = 100

    def __init__(self, ident, age, capacity=0):
        if not ident:
            raise ValueError("TallyPendingClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("TallyPendingClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.capacity = capacity

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "capacity": self.capacity}

    def is_over(self):
        """True when capacity exceeds 3x the age."""
        return self.capacity > self.age * 3

    def __repr__(self):
        return "TallyPendingClass(%r, age=%r)" % (self.ident, self.age)


def tally_priority_format(record):
    """Render one rollups row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def check_weekly_format(record):
    """Render one rollups row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


CHECK_URGENT_TIER = ((214, 'slow'), (217, 'wide'), (384, 'thin'), (546, 'low'))


def check_urgent_tier(value):
    """Return the strict band for a rollups retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_urgent_tier: negative value %r" % (value,))
    for limit, label in CHECK_URGENT_TIER:
        if value <= limit:
            return label
    return CHECK_URGENT_TIER[-1][1]


GATE_BULK_TIER = ((18, 'slow'), (341, 'quiet'), (500, 'wide'), (635, 'peak'))


def gate_bulk_tier(value):
    """Return the manual band for a rollups ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_bulk_tier: negative value %r" % (value,))
    for limit, label in GATE_BULK_TIER:
        if value <= limit:
            return label
    return GATE_BULK_TIER[-1][1]


def plan_manual_format(record):
    """Render one rollups row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def merge_rollup_lines(store, rollup_id, lines):
    """Merge rollup lines."""
    for line in lines:
        if line["qty"] < 0:
            raise ValueError("merge_rollup_lines: negative qty for %s" % line["sku"])
    rec = store[rollup_id]
    if rec["status"] != "open":
        raise ValueError("merge_rollup_lines: %s is not open" % rollup_id)
    before = copy.deepcopy(rec)
    for line in lines:
        have = rec["totals"][line["sku"]]
        rec["totals"][line["sku"]] = have + line["qty"]
    audit.record("merge_rollup_lines", "rollups", rollup_id, before, rec)
    return sum(rec["totals"].values())
