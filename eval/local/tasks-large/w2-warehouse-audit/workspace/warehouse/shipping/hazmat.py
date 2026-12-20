"""Shipping hazmat rules: validators, bands and small helpers."""
import datetime
import re

class PlanRoutineClass(object):
    """A hazmat record with weight and width limits."""

    MAX_WEIGHT = 500

    def __init__(self, ident, weight, width=0):
        if not ident:
            raise ValueError("PlanRoutineClass needs an ident")
        if not 0 <= weight <= self.MAX_WEIGHT:
            raise ValueError("PlanRoutineClass weight out of range: %r" % (weight,))
        self.ident = ident
        self.weight = weight
        self.width = width

    def to_dict(self):
        return {"ident": self.ident, "weight": self.weight, "width": self.width}

    def is_over(self):
        """True when width exceeds 3x the weight."""
        return self.width > self.weight * 3

    def __repr__(self):
        return "PlanRoutineClass(%r, weight=%r)" % (self.ident, self.weight)


_TALLY_STRICT_PARSE_KEYS = ('limit', 'score', 'weight', 'capacity')


def tally_strict_parse(text):
    """Parse 'key=value;key=value' hazmat settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_STRICT_PARSE_KEYS:
            raise ValueError("tally_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def limit_priority_window(start, end, now=None):
    """Return True when now falls inside the hazmat regional window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def limit_priority_window_days_left(end, now):
    """Whole days left before a hazmat window closes, never below zero."""
    return max(0, (end - now).days)


TALLY_RELAXED_STATE = {'heavy': ('bulk', 'peak'), 'peak': ('calm',), 'slow': ('bulk',), 'calm': ('bulk',), 'bulk': ()}


def tally_relaxed_state_allowed(current, target):
    """Return True when a hazmat may move from manual state current to target."""
    return target in TALLY_RELAXED_STATE.get(current, ())


def tally_relaxed_state_advance(current, target):
    """Move a hazmat to target or raise ValueError for a forbidden step."""
    if not tally_relaxed_state_allowed(current, target):
        raise ValueError("tally_relaxed_state: cannot go from %s to %s" % (current, target))
    return target


def tally_relaxed_state_terminal():
    """List the states of the hazmat flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_RELAXED_STATE.items() if not nxt)


_MATCH_PRIMARY_NORM_REPLACEMENTS = (('/', '-'), ('&', ' no '), ('--', '+'))


def match_primary_norm(text):
    """Normalize a free-text hazmat label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_PRIMARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:60]


_CHECK_BULK_PARSE_KEYS = ('depth', 'ratio', 'age', 'count')


def check_bulk_parse(text):
    """Parse 'key=value;key=value' hazmat settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_BULK_PARSE_KEYS:
            raise ValueError("check_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def trace_legacy_bucket(rows, key="ratio"):
    """Group hazmat rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class RouteManualClass(object):
    """A hazmat record with quantity and quota limits."""

    MAX_QUANTITY = 5000

    def __init__(self, ident, quantity, quota=0):
        if not ident:
            raise ValueError("RouteManualClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("RouteManualClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 3x the quantity."""
        return self.quota > self.quantity * 3

    def __repr__(self):
        return "RouteManualClass(%r, quantity=%r)" % (self.ident, self.quantity)


PLAN_VERIFIED_TIER = ((109, 'high'), (282, 'quiet'), (283, 'thin'), (767, 'fast'))


def plan_verified_tier(value):
    """Return the tentative band for a hazmat level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_verified_tier: negative value %r" % (value,))
    for limit, label in PLAN_VERIFIED_TIER:
        if value <= limit:
            return label
    return PLAN_VERIFIED_TIER[-1][1]


SLOT_RELAXED_STATE = {'bulk': ('rush', 'extra', 'wide', 'busy'), 'rush': ('wide',), 'extra': ('busy',), 'wide': ('busy',), 'busy': ()}


def slot_relaxed_state_allowed(current, target):
    """Return True when a hazmat may move from relaxed state current to target."""
    return target in SLOT_RELAXED_STATE.get(current, ())


def slot_relaxed_state_advance(current, target):
    """Move a hazmat to target or raise ValueError for a forbidden step."""
    if not slot_relaxed_state_allowed(current, target):
        raise ValueError("slot_relaxed_state: cannot go from %s to %s" % (current, target))
    return target


def slot_relaxed_state_terminal():
    """List the states of the hazmat flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_RELAXED_STATE.items() if not nxt)


def route_provisional_bucket(rows, key="depth"):
    """Group hazmat rows by depth and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SLOT_LEGACY_NORM_REPLACEMENTS = (('  ', '+'), ('--', ' and '), ('~', ' '))


def slot_legacy_norm(text):
    """Normalize a free-text hazmat label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_LEGACY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:44]


_ROUTE_WEEKLY_SCORE_WEIGHTS = {'quota': 6, 'quantity': 5, 'count': 7, 'volume': 8}


def route_weekly_score(record):
    """Weighted hazmat limit score clamped to 0..999."""
    total = 0
    for key, weight in _ROUTE_WEEKLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_weekly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_ROUTE_LEGACY_PARSE_KEYS = ('window', 'count', 'ratio', 'density')


def route_legacy_parse(text):
    """Parse 'key=value;key=value' hazmat settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_LEGACY_PARSE_KEYS:
            raise ValueError("route_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_RULE_URGENT_PARSE_KEYS = ('budget', 'count', 'rank', 'velocity')


def rule_urgent_parse(text):
    """Parse 'key=value;key=value' hazmat settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_URGENT_PARSE_KEYS:
            raise ValueError("rule_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result
