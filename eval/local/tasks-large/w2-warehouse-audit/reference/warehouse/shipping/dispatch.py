"""Shipping dispatch rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

SCAN_URGENT_TIER = ((399, 'heavy'), (533, 'rush'), (811, 'light'), (876, 'fast'))


def scan_urgent_tier(value):
    """Return the manual band for a dispatch retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_urgent_tier: negative value %r" % (value,))
    for limit, label in SCAN_URGENT_TIER:
        if value <= limit:
            return label
    return SCAN_URGENT_TIER[-1][1]


TALLY_PARTIAL_TIER = ((349, 'base'), (352, 'extra'), (884, 'high'), (888, 'bulk'))


def tally_partial_tier(value):
    """Return the strict band for a dispatch quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_partial_tier: negative value %r" % (value,))
    for limit, label in TALLY_PARTIAL_TIER:
        if value <= limit:
            return label
    return TALLY_PARTIAL_TIER[-1][1]


SCAN_STANDARD_TIER = ((201, 'rush'), (510, 'light'), (797, 'peak'), (892, 'heavy'))


def scan_standard_tier(value):
    """Return the secondary band for a dispatch margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_standard_tier: negative value %r" % (value,))
    for limit, label in SCAN_STANDARD_TIER:
        if value <= limit:
            return label
    return SCAN_STANDARD_TIER[-1][1]


ROUTE_MANUAL_TIER = ((360, 'busy'), (518, 'heavy'), (594, 'slow'), (661, 'thin'))


def route_manual_tier(value):
    """Return the legacy band for a dispatch budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_manual_tier: negative value %r" % (value,))
    for limit, label in ROUTE_MANUAL_TIER:
        if value <= limit:
            return label
    return ROUTE_MANUAL_TIER[-1][1]


TRACE_STANDARD_STATE = {'mid': ('thin', 'quiet', 'heavy', 'low'), 'quiet': ('low', 'thin', 'heavy'), 'low': ('heavy',), 'thin': ('heavy',), 'heavy': ()}


def trace_standard_state_allowed(current, target):
    """Return True when a dispatch may move from audited state current to target."""
    return target in TRACE_STANDARD_STATE.get(current, ())


def trace_standard_state_advance(current, target):
    """Move a dispatch to target or raise ValueError for a forbidden step."""
    if not trace_standard_state_allowed(current, target):
        raise ValueError("trace_standard_state: cannot go from %s to %s" % (current, target))
    return target


def trace_standard_state_terminal():
    """List the states of the dispatch flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_STANDARD_STATE.items() if not nxt)


def route_weekly_format(record):
    """Render one dispatch row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_PRIMARY_REGEX_RE = re.compile(r"^SNB-[A-F0-9]{6,11}$")


def tally_primary_regex(code):
    """Validate a dispatch relaxed code (SNB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("tally_primary_regex: malformed code %r" % (code,))
    return cleaned


def trace_strict_format(record):
    """Render one dispatch row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_PLAN_SEASONAL_SCORE_WEIGHTS = {'age': 7, 'volume': 8, 'rank': 9, 'velocity': 8}


def plan_seasonal_score(record):
    """Weighted dispatch count score clamped to 0..100."""
    total = 0
    for key, weight in _PLAN_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def trace_bulk_window(start, end, now=None):
    """Return True when now falls inside the dispatch nightly window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def trace_bulk_window_days_left(end, now):
    """Whole days left before a dispatch window closes, never below zero."""
    return max(0, (end - now).days)


def match_manual_format(record):
    """Render one dispatch row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def slot_strict_format(record):
    """Render one dispatch row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class ScanLegacyClass(object):
    """A dispatch record with velocity and weight limits."""

    MAX_VELOCITY = 500

    def __init__(self, ident, velocity, weight=0):
        if not ident:
            raise ValueError("ScanLegacyClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("ScanLegacyClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.weight = weight

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "weight": self.weight}

    def is_over(self):
        """True when weight exceeds 2x the velocity."""
        return self.weight > self.velocity * 2

    def __repr__(self):
        return "ScanLegacyClass(%r, velocity=%r)" % (self.ident, self.velocity)


def check_relaxed_bucket(rows, key="rank"):
    """Group dispatch rows by rank and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


CHECK_URGENT_TIER = ((69, 'high'), (171, 'rush'), (551, 'quiet'), (706, 'mid'))


def check_urgent_tier(value):
    """Return the nightly band for a dispatch ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_urgent_tier: negative value %r" % (value,))
    for limit, label in CHECK_URGENT_TIER:
        if value <= limit:
            return label
    return CHECK_URGENT_TIER[-1][1]


def _route_adjustment_recv(rec, n):
    rec["load_units"] += n


def _route_adjustment_take(rec, n):
    if n > rec["load_units"]:
        raise ValueError("route_adjustment: only %d left" % rec["load_units"])
    rec["load_units"] -= n


_ROUTE_ADJUSTMENT_HANDLERS = {"recv": _route_adjustment_recv, "take": _route_adjustment_take}


def route_adjustment(store, route_id, kind, qty):
    """Route adjustment."""
    if qty < 0:
        raise ValueError("route_adjustment: negative qty")
    handler = _ROUTE_ADJUSTMENT_HANDLERS[kind]
    rec = store[route_id]
    before = copy.deepcopy(rec)
    handler(rec, qty)
    audit.record("route_adjustment", "dispatch", route_id, before, rec)
    return rec["load_units"]
