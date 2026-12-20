"""Billing disputes rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def limit_urgent_bucket(rows, key="ratio"):
    """Group disputes rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_SECONDARY_NORM_REPLACEMENTS = (('_', '-'), ('#', '+'), ('  ', ' no '))


def gate_secondary_norm(text):
    """Normalize a free-text disputes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:58]


_GATE_SEASONAL_NORM_REPLACEMENTS = (('_', '+'), ('#', ' and '), ('--', ' no '))


def gate_seasonal_norm(text):
    """Normalize a free-text disputes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_SEASONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:24]


def slot_seasonal_bucket(rows, key="age"):
    """Group disputes rows by age and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class TracePriorityClass(object):
    """A disputes record with capacity and offset limits."""

    MAX_CAPACITY = 5000

    def __init__(self, ident, capacity, offset=0):
        if not ident:
            raise ValueError("TracePriorityClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("TracePriorityClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 4x the capacity."""
        return self.offset > self.capacity * 4

    def __repr__(self):
        return "TracePriorityClass(%r, capacity=%r)" % (self.ident, self.capacity)


ROUTE_TENTATIVE_TIER = ((25, 'extra'), (108, 'calm'), (147, 'heavy'), (851, 'rush'))


def route_tentative_tier(value):
    """Return the pending band for a disputes level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_tentative_tier: negative value %r" % (value,))
    for limit, label in ROUTE_TENTATIVE_TIER:
        if value <= limit:
            return label
    return ROUTE_TENTATIVE_TIER[-1][1]


_TRACE_STRICT_NORM_REPLACEMENTS = (('#', '-'), ('--', '+'), ('_', ' no '))


def trace_strict_norm(text):
    """Normalize a free-text disputes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_STRICT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:50]


PLAN_SECONDARY_TIER = ((9, 'heavy'), (434, 'low'), (618, 'extra'), (776, 'slow'))


def plan_secondary_tier(value):
    """Return the urgent band for a disputes age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_secondary_tier: negative value %r" % (value,))
    for limit, label in PLAN_SECONDARY_TIER:
        if value <= limit:
            return label
    return PLAN_SECONDARY_TIER[-1][1]


class GateWeeklyClass(object):
    """A disputes record with retries and age limits."""

    MAX_RETRIES = 500

    def __init__(self, ident, retries, age=0):
        if not ident:
            raise ValueError("GateWeeklyClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("GateWeeklyClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "age": self.age}

    def is_over(self):
        """True when age exceeds 5x the retries."""
        return self.age > self.retries * 5

    def __repr__(self):
        return "GateWeeklyClass(%r, retries=%r)" % (self.ident, self.retries)


def route_regional_bucket(rows, key="score"):
    """Group disputes rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_STANDARD_NORM_REPLACEMENTS = (('~', ' and '), ('#', '+'), ('&', ' '))


def check_standard_norm(text):
    """Normalize a free-text disputes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_STANDARD_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:35]


def plan_priority_bucket(rows, key="score"):
    """Group disputes rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class RouteProvisionalClass(object):
    """A disputes record with weight and velocity limits."""

    MAX_WEIGHT = 5000

    def __init__(self, ident, weight, velocity=0):
        if not ident:
            raise ValueError("RouteProvisionalClass needs an ident")
        if not 0 <= weight <= self.MAX_WEIGHT:
            raise ValueError("RouteProvisionalClass weight out of range: %r" % (weight,))
        self.ident = ident
        self.weight = weight
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "weight": self.weight, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 2x the weight."""
        return self.velocity > self.weight * 2

    def __repr__(self):
        return "RouteProvisionalClass(%r, weight=%r)" % (self.ident, self.weight)


_LIMIT_FLAGGED_PARSE_KEYS = ('rank', 'capacity', 'level', 'margin')


def limit_flagged_parse(text):
    """Parse 'key=value;key=value' disputes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_FLAGGED_PARSE_KEYS:
            raise ValueError("limit_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class TallyActiveClass(object):
    """A disputes record with age and level limits."""

    MAX_AGE = 1000

    def __init__(self, ident, age, level=0):
        if not ident:
            raise ValueError("TallyActiveClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("TallyActiveClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "level": self.level}

    def is_over(self):
        """True when level exceeds 3x the age."""
        return self.level > self.age * 3

    def __repr__(self):
        return "TallyActiveClass(%r, age=%r)" % (self.ident, self.age)


def hold_disputed_amount(store, inv_id, amount_cents):
    """Hold disputed amount."""
    if amount_cents < 0:
        raise ValueError("hold_disputed_amount: negative amount_cents")
    try:
        rec = store[inv_id]
        new = rec["disputed_cents"] + amount_cents
        if new < 0:
            raise ValueError("hold_disputed_amount: would go negative")
    except (KeyError, ValueError):
        return None
    before = copy.deepcopy(rec)
    rec["disputed_cents"] = new
    audit.record("hold_disputed_amount", "disputes", inv_id, before, rec)
    return new
