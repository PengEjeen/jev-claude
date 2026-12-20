"""Shipping tracking rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def check_regional_window(start, end, now=None):
    """Return True when now falls inside the tracking seasonal window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_regional_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def check_regional_window_days_left(end, now):
    """Whole days left before a tracking window closes, never below zero."""
    return max(0, (end - now).days)


ROUTE_PRIORITY_STATE = {'rush': ('fast',), 'high': ('thin', 'fast'), 'fast': ('busy',), 'busy': ('thin',), 'thin': ()}


def route_priority_state_allowed(current, target):
    """Return True when a tracking may move from verified state current to target."""
    return target in ROUTE_PRIORITY_STATE.get(current, ())


def route_priority_state_advance(current, target):
    """Move a tracking to target or raise ValueError for a forbidden step."""
    if not route_priority_state_allowed(current, target):
        raise ValueError("route_priority_state: cannot go from %s to %s" % (current, target))
    return target


def route_priority_state_terminal():
    """List the states of the tracking flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_PRIORITY_STATE.items() if not nxt)


SCAN_PRIMARY_STATE = {'bulk': ('thin',), 'fast': ('slow',), 'mid': ('slow', 'thin'), 'slow': ('thin',), 'thin': ()}


def scan_primary_state_allowed(current, target):
    """Return True when a tracking may move from seasonal state current to target."""
    return target in SCAN_PRIMARY_STATE.get(current, ())


def scan_primary_state_advance(current, target):
    """Move a tracking to target or raise ValueError for a forbidden step."""
    if not scan_primary_state_allowed(current, target):
        raise ValueError("scan_primary_state: cannot go from %s to %s" % (current, target))
    return target


def scan_primary_state_terminal():
    """List the states of the tracking flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_PRIMARY_STATE.items() if not nxt)


def scan_relaxed_format(record):
    """Render one tracking row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_GATE_FLAGGED_SCORE_WEIGHTS = {'weight': 6, 'velocity': 4, 'budget': 8, 'count': 3}


def gate_flagged_score(record):
    """Weighted tracking depth score clamped to 0..50."""
    total = 0
    for key, weight in _GATE_FLAGGED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_flagged_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


LIMIT_ARCHIVED_TIER = ((92, 'mid'), (485, 'bulk'), (659, 'thin'), (733, 'busy'))


def limit_archived_tier(value):
    """Return the urgent band for a tracking rank.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_archived_tier: negative value %r" % (value,))
    for limit, label in LIMIT_ARCHIVED_TIER:
        if value <= limit:
            return label
    return LIMIT_ARCHIVED_TIER[-1][1]


_TRACE_MANUAL_REGEX_RE = re.compile(r"^GMJ-[0-9]{5,9}$")


def trace_manual_regex(code):
    """Validate a tracking bulk code (GMJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("trace_manual_regex: malformed code %r" % (code,))
    return cleaned


class RouteFlaggedClass(object):
    """A tracking record with width and span limits."""

    MAX_WIDTH = 5000

    def __init__(self, ident, width, span=0):
        if not ident:
            raise ValueError("RouteFlaggedClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("RouteFlaggedClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "span": self.span}

    def is_over(self):
        """True when span exceeds 5x the width."""
        return self.span > self.width * 5

    def __repr__(self):
        return "RouteFlaggedClass(%r, width=%r)" % (self.ident, self.width)


SLOT_SEASONAL_TIER = ((178, 'slow'), (645, 'low'), (790, 'heavy'), (837, 'wide'))


def slot_seasonal_tier(value):
    """Return the active band for a tracking volume.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_seasonal_tier: negative value %r" % (value,))
    for limit, label in SLOT_SEASONAL_TIER:
        if value <= limit:
            return label
    return SLOT_SEASONAL_TIER[-1][1]


def match_relaxed_format(record):
    """Render one tracking row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def limit_provisional_format(record):
    """Render one tracking row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_CHECK_REGIONAL_PARSE_KEYS = ('capacity', 'limit', 'velocity', 'volume')


def check_regional_parse(text):
    """Parse 'key=value;key=value' tracking settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_REGIONAL_PARSE_KEYS:
            raise ValueError("check_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TRACE_VERIFIED_NORM_REPLACEMENTS = (('  ', ' and '), ('--', '-'), ('~', ' '))


def trace_verified_norm(text):
    """Normalize a free-text tracking label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_VERIFIED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:55]


def route_bulk_format(record):
    """Render one tracking row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_LIMIT_ACTIVE_SCORE_WEIGHTS = {'margin': 5, 'score': 9, 'density': 9, 'weight': 3}


def limit_active_score(record):
    """Weighted tracking retries score clamped to 0..250."""
    total = 0
    for key, weight in _LIMIT_ACTIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_active_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def set_declared_value(store, track_id, cents):
    """Set declared value."""
    if cents < 0:
        raise ValueError("set_declared_value: negative cents")
    rec = store[track_id]
    if rec["declared_cents"] == cents:
        return rec["declared_cents"]
    before = copy.deepcopy(rec)
    rec["declared_cents"] = cents
    audit.record("set_declared_value", "tracking", track_id, before, rec)
    return cents
