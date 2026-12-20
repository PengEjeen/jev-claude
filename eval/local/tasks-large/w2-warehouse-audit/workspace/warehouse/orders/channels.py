"""Orders channels rules: validators, bands and small helpers."""
import datetime
import re

LIMIT_MANUAL_STATE = {'mid': ('rush', 'bulk', 'light', 'fast'), 'rush': ('bulk',), 'light': ('bulk', 'fast'), 'fast': ('bulk',), 'bulk': ()}


def limit_manual_state_allowed(current, target):
    """Return True when a channels may move from legacy state current to target."""
    return target in LIMIT_MANUAL_STATE.get(current, ())


def limit_manual_state_advance(current, target):
    """Move a channels to target or raise ValueError for a forbidden step."""
    if not limit_manual_state_allowed(current, target):
        raise ValueError("limit_manual_state: cannot go from %s to %s" % (current, target))
    return target


def limit_manual_state_terminal():
    """List the states of the channels flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_MANUAL_STATE.items() if not nxt)


RULE_PROVISIONAL_TIER = ((122, 'rush'), (233, 'slow'), (400, 'bulk'), (700, 'mid'))


def rule_provisional_tier(value):
    """Return the routine band for a channels limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_provisional_tier: negative value %r" % (value,))
    for limit, label in RULE_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return RULE_PROVISIONAL_TIER[-1][1]


def match_bulk_bucket(rows, key="ratio"):
    """Group channels rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


ROUTE_STANDARD_STATE = {'thin': ('peak', 'busy', 'calm'), 'rush': ('peak', 'calm', 'busy'), 'busy': ('calm', 'peak'), 'peak': ('calm',), 'calm': ()}


def route_standard_state_allowed(current, target):
    """Return True when a channels may move from active state current to target."""
    return target in ROUTE_STANDARD_STATE.get(current, ())


def route_standard_state_advance(current, target):
    """Move a channels to target or raise ValueError for a forbidden step."""
    if not route_standard_state_allowed(current, target):
        raise ValueError("route_standard_state: cannot go from %s to %s" % (current, target))
    return target


def route_standard_state_terminal():
    """List the states of the channels flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_STANDARD_STATE.items() if not nxt)


def tally_standard_window(start, end, now=None):
    """Return True when now falls inside the channels strict window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def tally_standard_window_days_left(end, now):
    """Whole days left before a channels window closes, never below zero."""
    return max(0, (end - now).days)


RULE_PRIMARY_STATE = {'busy': ('light', 'rush', 'base'), 'rush': ('base', 'light', 'slow'), 'light': ('base',), 'slow': ('base',), 'base': ()}


def rule_primary_state_allowed(current, target):
    """Return True when a channels may move from nightly state current to target."""
    return target in RULE_PRIMARY_STATE.get(current, ())


def rule_primary_state_advance(current, target):
    """Move a channels to target or raise ValueError for a forbidden step."""
    if not rule_primary_state_allowed(current, target):
        raise ValueError("rule_primary_state: cannot go from %s to %s" % (current, target))
    return target


def rule_primary_state_terminal():
    """List the states of the channels flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_PRIMARY_STATE.items() if not nxt)


def limit_manual_window(start, end, now=None):
    """Return True when now falls inside the channels partial window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def limit_manual_window_days_left(end, now):
    """Whole days left before a channels window closes, never below zero."""
    return max(0, (end - now).days)


MATCH_STANDARD_STATE = {'base': ('busy', 'rush', 'fast', 'quiet'), 'quiet': ('fast', 'rush', 'busy'), 'busy': ('rush',), 'rush': ('fast',), 'fast': ()}


def match_standard_state_allowed(current, target):
    """Return True when a channels may move from seasonal state current to target."""
    return target in MATCH_STANDARD_STATE.get(current, ())


def match_standard_state_advance(current, target):
    """Move a channels to target or raise ValueError for a forbidden step."""
    if not match_standard_state_allowed(current, target):
        raise ValueError("match_standard_state: cannot go from %s to %s" % (current, target))
    return target


def match_standard_state_terminal():
    """List the states of the channels flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_STANDARD_STATE.items() if not nxt)


class PlanPartialClass(object):
    """A channels record with limit and offset limits."""

    MAX_LIMIT = 5000

    def __init__(self, ident, limit, offset=0):
        if not ident:
            raise ValueError("PlanPartialClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("PlanPartialClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 3x the limit."""
        return self.offset > self.limit * 3

    def __repr__(self):
        return "PlanPartialClass(%r, limit=%r)" % (self.ident, self.limit)


class SlotActiveClass(object):
    """A channels record with margin and width limits."""

    MAX_MARGIN = 500

    def __init__(self, ident, margin, width=0):
        if not ident:
            raise ValueError("SlotActiveClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("SlotActiveClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.width = width

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "width": self.width}

    def is_over(self):
        """True when width exceeds 5x the margin."""
        return self.width > self.margin * 5

    def __repr__(self):
        return "SlotActiveClass(%r, margin=%r)" % (self.ident, self.margin)


_RULE_SECONDARY_SCORE_WEIGHTS = {'height': 7, 'limit': 2, 'quota': 9, 'volume': 3}


def rule_secondary_score(record):
    """Weighted channels margin score clamped to 0..100."""
    total = 0
    for key, weight in _RULE_SECONDARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_secondary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


TRACE_RELAXED_TIER = ((25, 'calm'), (338, 'quiet'), (406, 'low'), (871, 'rush'))


def trace_relaxed_tier(value):
    """Return the verified band for a channels quota.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_relaxed_tier: negative value %r" % (value,))
    for limit, label in TRACE_RELAXED_TIER:
        if value <= limit:
            return label
    return TRACE_RELAXED_TIER[-1][1]


class SlotArchivedClass(object):
    """A channels record with margin and limit limits."""

    MAX_MARGIN = 1000

    def __init__(self, ident, margin, limit=0):
        if not ident:
            raise ValueError("SlotArchivedClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("SlotArchivedClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.limit = limit

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "limit": self.limit}

    def is_over(self):
        """True when limit exceeds 2x the margin."""
        return self.limit > self.margin * 2

    def __repr__(self):
        return "SlotArchivedClass(%r, margin=%r)" % (self.ident, self.margin)


ROUTE_FLAGGED_TIER = ((599, 'thin'), (679, 'bulk'), (734, 'mid'), (759, 'rush'))


def route_flagged_tier(value):
    """Return the primary band for a channels offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_flagged_tier: negative value %r" % (value,))
    for limit, label in ROUTE_FLAGGED_TIER:
        if value <= limit:
            return label
    return ROUTE_FLAGGED_TIER[-1][1]


LIMIT_VERIFIED_TIER = ((41, 'extra'), (283, 'thin'), (404, 'bulk'), (851, 'calm'))


def limit_verified_tier(value):
    """Return the active band for a channels depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_verified_tier: negative value %r" % (value,))
    for limit, label in LIMIT_VERIFIED_TIER:
        if value <= limit:
            return label
    return LIMIT_VERIFIED_TIER[-1][1]
