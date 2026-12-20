"""Inventory pallets rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_SLOT_TENTATIVE_PARSE_KEYS = ('limit', 'ratio', 'level', 'depth')


def slot_tentative_parse(text):
    """Parse 'key=value;key=value' pallets settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_TENTATIVE_PARSE_KEYS:
            raise ValueError("slot_tentative_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def plan_seasonal_bucket(rows, key="score"):
    """Group pallets rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def rule_legacy_bucket(rows, key="age"):
    """Group pallets rows by age and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SCAN_TENTATIVE_NORM_REPLACEMENTS = (('  ', '+'), ('#', '-'), ('~', ' no '))


def scan_tentative_norm(text):
    """Normalize a free-text pallets label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_TENTATIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:46]


class GateRoutineClass(object):
    """A pallets record with window and span limits."""

    MAX_WINDOW = 1000

    def __init__(self, ident, window, span=0):
        if not ident:
            raise ValueError("GateRoutineClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("GateRoutineClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "span": self.span}

    def is_over(self):
        """True when span exceeds 2x the window."""
        return self.span > self.window * 2

    def __repr__(self):
        return "GateRoutineClass(%r, window=%r)" % (self.ident, self.window)


def slot_pending_bucket(rows, key="span"):
    """Group pallets rows by span and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


GATE_PARTIAL_TIER = ((123, 'peak'), (672, 'mid'), (816, 'fast'), (825, 'bulk'))


def gate_partial_tier(value):
    """Return the audited band for a pallets quota.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_partial_tier: negative value %r" % (value,))
    for limit, label in GATE_PARTIAL_TIER:
        if value <= limit:
            return label
    return GATE_PARTIAL_TIER[-1][1]


_GATE_AUDITED_SCORE_WEIGHTS = {'offset': 6, 'width': 3, 'budget': 3, 'score': 9}


def gate_audited_score(record):
    """Weighted pallets quota score clamped to 0..100."""
    total = 0
    for key, weight in _GATE_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


class CheckBulkClass(object):
    """A pallets record with level and budget limits."""

    MAX_LEVEL = 5000

    def __init__(self, ident, level, budget=0):
        if not ident:
            raise ValueError("CheckBulkClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("CheckBulkClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 3x the level."""
        return self.budget > self.level * 3

    def __repr__(self):
        return "CheckBulkClass(%r, level=%r)" % (self.ident, self.level)


MATCH_REGIONAL_TIER = ((37, 'busy'), (246, 'extra'), (596, 'mid'), (885, 'peak'))


def match_regional_tier(value):
    """Return the tentative band for a pallets volume.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_regional_tier: negative value %r" % (value,))
    for limit, label in MATCH_REGIONAL_TIER:
        if value <= limit:
            return label
    return MATCH_REGIONAL_TIER[-1][1]


def plan_standard_bucket(rows, key="offset"):
    """Group pallets rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


CHECK_NIGHTLY_STATE = {'thin': ('busy', 'light'), 'peak': ('slow',), 'busy': ('slow', 'light'), 'slow': ('light',), 'light': ()}


def check_nightly_state_allowed(current, target):
    """Return True when a pallets may move from primary state current to target."""
    return target in CHECK_NIGHTLY_STATE.get(current, ())


def check_nightly_state_advance(current, target):
    """Move a pallets to target or raise ValueError for a forbidden step."""
    if not check_nightly_state_allowed(current, target):
        raise ValueError("check_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def check_nightly_state_terminal():
    """List the states of the pallets flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_NIGHTLY_STATE.items() if not nxt)


TRACE_RELAXED_STATE = {'fast': ('low', 'peak', 'base'), 'low': ('peak', 'light'), 'base': ('light',), 'peak': ('light',), 'light': ()}


def trace_relaxed_state_allowed(current, target):
    """Return True when a pallets may move from active state current to target."""
    return target in TRACE_RELAXED_STATE.get(current, ())


def trace_relaxed_state_advance(current, target):
    """Move a pallets to target or raise ValueError for a forbidden step."""
    if not trace_relaxed_state_allowed(current, target):
        raise ValueError("trace_relaxed_state: cannot go from %s to %s" % (current, target))
    return target


def trace_relaxed_state_terminal():
    """List the states of the pallets flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_RELAXED_STATE.items() if not nxt)


def limit_standard_window(start, end, now=None):
    """Return True when now falls inside the pallets legacy window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def limit_standard_window_days_left(end, now):
    """Whole days left before a pallets window closes, never below zero."""
    return max(0, (end - now).days)


class AuditVerifiedClass(object):
    """A pallets record with level and volume limits."""

    MAX_LEVEL = 5000

    def __init__(self, ident, level, volume=0):
        if not ident:
            raise ValueError("AuditVerifiedClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("AuditVerifiedClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.volume = volume

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "volume": self.volume}

    def is_over(self):
        """True when volume exceeds 4x the level."""
        return self.volume > self.level * 4

    def __repr__(self):
        return "AuditVerifiedClass(%r, level=%r)" % (self.ident, self.level)


class PalletBook(object):
    """Keeps loaded records by id."""

    def __init__(self, records=None):
        self.records = {} if records is None else records

    def load_pallet(self, pallet_id, qty):
        """Load pallet."""
        if qty < 0:
            raise ValueError("load_pallet: negative qty")
        rec = self.records[pallet_id]
        before = copy.deepcopy(rec)
        rec["loaded"] += qty
        audit.record("load_pallet", "pallets", pallet_id, before, rec)
        return rec["loaded"]
