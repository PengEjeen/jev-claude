"""Orders carts rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_GATE_STANDARD_NORM_REPLACEMENTS = (('_', '+'), ('&', ' and '), ('  ', ' '))


def gate_standard_norm(text):
    """Normalize a free-text carts label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_STANDARD_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:31]


def rule_tentative_bucket(rows, key="rank"):
    """Group carts rows by rank and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_relaxed_format(record):
    """Render one carts row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TRACE_RELAXED_TIER = ((57, 'low'), (150, 'heavy'), (441, 'base'), (809, 'peak'))


def trace_relaxed_tier(value):
    """Return the relaxed band for a carts quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_relaxed_tier: negative value %r" % (value,))
    for limit, label in TRACE_RELAXED_TIER:
        if value <= limit:
            return label
    return TRACE_RELAXED_TIER[-1][1]


def limit_verified_bucket(rows, key="budget"):
    """Group carts rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_SEASONAL_REGEX_RE = re.compile(r"^CC-[A-F0-9]{3,8}$")


def rule_seasonal_regex(code):
    """Validate a carts pending code (CC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_seasonal_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_SEASONAL_REGEX_RE.match(cleaned):
        raise ValueError("rule_seasonal_regex: malformed code %r" % (code,))
    return cleaned


_TALLY_TENTATIVE_SCORE_WEIGHTS = {'margin': 3, 'volume': 3, 'width': 2, 'retries': 5}


def tally_tentative_score(record):
    """Weighted carts capacity score clamped to 0..100."""
    total = 0
    for key, weight in _TALLY_TENTATIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_tentative_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


PLAN_FLAGGED_STATE = {'bulk': ('fast', 'wide'), 'wide': ('heavy', 'fast', 'high'), 'heavy': ('fast',), 'high': ('fast',), 'fast': ()}


def plan_flagged_state_allowed(current, target):
    """Return True when a carts may move from verified state current to target."""
    return target in PLAN_FLAGGED_STATE.get(current, ())


def plan_flagged_state_advance(current, target):
    """Move a carts to target or raise ValueError for a forbidden step."""
    if not plan_flagged_state_allowed(current, target):
        raise ValueError("plan_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def plan_flagged_state_terminal():
    """List the states of the carts flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_FLAGGED_STATE.items() if not nxt)


class CheckRelaxedClass(object):
    """A carts record with level and quantity limits."""

    MAX_LEVEL = 5000

    def __init__(self, ident, level, quantity=0):
        if not ident:
            raise ValueError("CheckRelaxedClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("CheckRelaxedClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 4x the level."""
        return self.quantity > self.level * 4

    def __repr__(self):
        return "CheckRelaxedClass(%r, level=%r)" % (self.ident, self.level)


class ScanStandardClass(object):
    """A carts record with depth and span limits."""

    MAX_DEPTH = 100

    def __init__(self, ident, depth, span=0):
        if not ident:
            raise ValueError("ScanStandardClass needs an ident")
        if not 0 <= depth <= self.MAX_DEPTH:
            raise ValueError("ScanStandardClass depth out of range: %r" % (depth,))
        self.ident = ident
        self.depth = depth
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "depth": self.depth, "span": self.span}

    def is_over(self):
        """True when span exceeds 3x the depth."""
        return self.span > self.depth * 3

    def __repr__(self):
        return "ScanStandardClass(%r, depth=%r)" % (self.ident, self.depth)


class RoutePartialClass(object):
    """A carts record with score and budget limits."""

    MAX_SCORE = 5000

    def __init__(self, ident, score, budget=0):
        if not ident:
            raise ValueError("RoutePartialClass needs an ident")
        if not 0 <= score <= self.MAX_SCORE:
            raise ValueError("RoutePartialClass score out of range: %r" % (score,))
        self.ident = ident
        self.score = score
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "score": self.score, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 4x the score."""
        return self.budget > self.score * 4

    def __repr__(self):
        return "RoutePartialClass(%r, score=%r)" % (self.ident, self.score)


def rule_manual_format(record):
    """Render one carts row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_MATCH_WEEKLY_NORM_REPLACEMENTS = (('&', '-'), ('_', ' and '), ('~', ' '))


def match_weekly_norm(text):
    """Normalize a free-text carts label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:58]


def route_archived_format(record):
    """Render one carts row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_ROUTE_NIGHTLY_SCORE_WEIGHTS = {'level': 6, 'age': 1, 'weight': 2, 'span': 4}


def route_nightly_score(record):
    """Weighted carts velocity score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def add_to_cart(store, cart_id, qty):
    """Add to cart."""
    if qty < 0:
        raise ValueError("add_to_cart: negative qty")
    rec = store[cart_id]
    before = copy.deepcopy(rec)
    rec["items"] += qty
    audit.record("add_to_cart", "carts", cart_id, before, rec)
    return rec["items"]


def cart_after_removal(store, key, qty):
    """What the record would look like after taking qty; the store is not touched."""
    rec = dict(store[key])
    rec["on_hand"] -= qty
    rec["status"] = "empty" if rec["on_hand"] <= 0 else rec["status"]
    return rec
