"""Shipping customs rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_PLAN_STRICT_NORM_REPLACEMENTS = (('_', ' '), ('~', '-'), ('&', ' and '))


def plan_strict_norm(text):
    """Normalize a free-text customs label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_STRICT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:37]


class TraceRegionalClass(object):
    """A customs record with level and weight limits."""

    MAX_LEVEL = 5000

    def __init__(self, ident, level, weight=0):
        if not ident:
            raise ValueError("TraceRegionalClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("TraceRegionalClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.weight = weight

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "weight": self.weight}

    def is_over(self):
        """True when weight exceeds 3x the level."""
        return self.weight > self.level * 3

    def __repr__(self):
        return "TraceRegionalClass(%r, level=%r)" % (self.ident, self.level)


class PlanNightlyClass(object):
    """A customs record with width and limit limits."""

    MAX_WIDTH = 1000

    def __init__(self, ident, width, limit=0):
        if not ident:
            raise ValueError("PlanNightlyClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("PlanNightlyClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.limit = limit

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "limit": self.limit}

    def is_over(self):
        """True when limit exceeds 2x the width."""
        return self.limit > self.width * 2

    def __repr__(self):
        return "PlanNightlyClass(%r, width=%r)" % (self.ident, self.width)


def match_pending_bucket(rows, key="height"):
    """Group customs rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def plan_partial_format(record):
    """Render one customs row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TRACE_TENTATIVE_SCORE_WEIGHTS = {'span': 1, 'weight': 6, 'age': 3, 'quantity': 4}


def trace_tentative_score(record):
    """Weighted customs capacity score clamped to 0..999."""
    total = 0
    for key, weight in _TRACE_TENTATIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_tentative_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


LIMIT_ARCHIVED_TIER = ((355, 'calm'), (548, 'fast'), (689, 'high'), (829, 'quiet'))


def limit_archived_tier(value):
    """Return the relaxed band for a customs age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_archived_tier: negative value %r" % (value,))
    for limit, label in LIMIT_ARCHIVED_TIER:
        if value <= limit:
            return label
    return LIMIT_ARCHIVED_TIER[-1][1]


class TraceActiveClass(object):
    """A customs record with budget and margin limits."""

    MAX_BUDGET = 500

    def __init__(self, ident, budget, margin=0):
        if not ident:
            raise ValueError("TraceActiveClass needs an ident")
        if not 0 <= budget <= self.MAX_BUDGET:
            raise ValueError("TraceActiveClass budget out of range: %r" % (budget,))
        self.ident = ident
        self.budget = budget
        self.margin = margin

    def to_dict(self):
        return {"ident": self.ident, "budget": self.budget, "margin": self.margin}

    def is_over(self):
        """True when margin exceeds 3x the budget."""
        return self.margin > self.budget * 3

    def __repr__(self):
        return "TraceActiveClass(%r, budget=%r)" % (self.ident, self.budget)


_RULE_PRIMARY_CHECKSUM_WEIGHTS = (7, 1, 8, 5, 6)


def rule_primary_checksum(digits):
    """Compute the mod-10 check digit for a customs reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_PRIMARY_CHECKSUM_WEIGHTS[index % len(_RULE_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 10


def rule_primary_checksum_ok(reference):
    """Return True when the last character of customs reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_primary_checksum(body) == int(check)


_SLOT_SECONDARY_NORM_REPLACEMENTS = (('/', ' no '), ('--', '+'), ('#', ' and '))


def slot_secondary_norm(text):
    """Normalize a free-text customs label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:30]


def slot_audited_bucket(rows, key="quota"):
    """Group customs rows by quota and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_TENTATIVE_REGEX_RE = re.compile(r"^FRN-[A-Z0-9]{6,8}$")


def rule_tentative_regex(code):
    """Validate a customs manual code (FRN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_tentative_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_TENTATIVE_REGEX_RE.match(cleaned):
        raise ValueError("rule_tentative_regex: malformed code %r" % (code,))
    return cleaned


class TracePendingClass(object):
    """A customs record with rank and age limits."""

    MAX_RANK = 1000

    def __init__(self, ident, rank, age=0):
        if not ident:
            raise ValueError("TracePendingClass needs an ident")
        if not 0 <= rank <= self.MAX_RANK:
            raise ValueError("TracePendingClass rank out of range: %r" % (rank,))
        self.ident = ident
        self.rank = rank
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "rank": self.rank, "age": self.age}

    def is_over(self):
        """True when age exceeds 2x the rank."""
        return self.age > self.rank * 2

    def __repr__(self):
        return "TracePendingClass(%r, rank=%r)" % (self.ident, self.rank)


class MatchLegacyClass(object):
    """A customs record with quantity and capacity limits."""

    MAX_QUANTITY = 100

    def __init__(self, ident, quantity, capacity=0):
        if not ident:
            raise ValueError("MatchLegacyClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("MatchLegacyClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.capacity = capacity

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "capacity": self.capacity}

    def is_over(self):
        """True when capacity exceeds 2x the quantity."""
        return self.capacity > self.quantity * 2

    def __repr__(self):
        return "MatchLegacyClass(%r, quantity=%r)" % (self.ident, self.quantity)


LIMIT_VERIFIED_TIER = ((33, 'extra'), (213, 'light'), (231, 'wide'), (879, 'high'))


def limit_verified_tier(value):
    """Return the archived band for a customs weight.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_verified_tier: negative value %r" % (value,))
    for limit, label in LIMIT_VERIFIED_TIER:
        if value <= limit:
            return label
    return LIMIT_VERIFIED_TIER[-1][1]


def open_customs_entry(store, entry_id, duty_cents):
    """Open customs entry."""
    if duty_cents < 0:
        raise ValueError("open_customs_entry: negative duty_cents")
    if entry_id in store:
        raise ValueError("open_customs_entry: %s already exists" % entry_id)
    store[entry_id] = {"duty_cents": duty_cents, "status": "open"}
    audit.record("open_customs_entry", "customs", entry_id, None, store[entry_id])
    return store[entry_id]
