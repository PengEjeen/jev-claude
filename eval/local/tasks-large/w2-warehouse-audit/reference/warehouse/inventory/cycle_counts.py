"""Inventory cycle counts rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_MATCH_ROUTINE_PARSE_KEYS = ('count', 'weight', 'age', 'retries')


def match_routine_parse(text):
    """Parse 'key=value;key=value' cycle counts settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_ROUTINE_PARSE_KEYS:
            raise ValueError("match_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_LIMIT_WEEKLY_CHECKSUM_WEIGHTS = (5, 1, 1, 8)


def limit_weekly_checksum(digits):
    """Compute the mod-9 check digit for a cycle counts reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_weekly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_WEEKLY_CHECKSUM_WEIGHTS[index % len(_LIMIT_WEEKLY_CHECKSUM_WEIGHTS)]
    return total % 9


def limit_weekly_checksum_ok(reference):
    """Return True when the last character of cycle counts reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_weekly_checksum(body) == int(check)


def slot_archived_format(record):
    """Render one cycle counts row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class RouteSeasonalClass(object):
    """A cycle counts record with span and quota limits."""

    MAX_SPAN = 100

    def __init__(self, ident, span, quota=0):
        if not ident:
            raise ValueError("RouteSeasonalClass needs an ident")
        if not 0 <= span <= self.MAX_SPAN:
            raise ValueError("RouteSeasonalClass span out of range: %r" % (span,))
        self.ident = ident
        self.span = span
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "span": self.span, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 3x the span."""
        return self.quota > self.span * 3

    def __repr__(self):
        return "RouteSeasonalClass(%r, span=%r)" % (self.ident, self.span)


_ROUTE_NIGHTLY_CHECKSUM_WEIGHTS = (5, 4, 6, 8, 6, 9, 4)


def route_nightly_checksum(digits):
    """Compute the mod-10 check digit for a cycle counts reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_ROUTE_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 10


def route_nightly_checksum_ok(reference):
    """Return True when the last character of cycle counts reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_nightly_checksum(body) == int(check)


_TRACE_STRICT_CHECKSUM_WEIGHTS = (6, 1, 9, 6, 5)


def trace_strict_checksum(digits):
    """Compute the mod-9 check digit for a cycle counts reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_strict_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_STRICT_CHECKSUM_WEIGHTS[index % len(_TRACE_STRICT_CHECKSUM_WEIGHTS)]
    return total % 9


def trace_strict_checksum_ok(reference):
    """Return True when the last character of cycle counts reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_strict_checksum(body) == int(check)


_RULE_STANDARD_REGEX_RE = re.compile(r"^CAG-[A-Z]{3,7}$")


def rule_standard_regex(code):
    """Validate a cycle counts urgent code (CAG-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("rule_standard_regex: malformed code %r" % (code,))
    return cleaned


SLOT_ROUTINE_STATE = {'bulk': ('busy', 'calm'), 'thin': ('low', 'busy'), 'busy': ('calm', 'low'), 'low': ('calm',), 'calm': ()}


def slot_routine_state_allowed(current, target):
    """Return True when a cycle counts may move from secondary state current to target."""
    return target in SLOT_ROUTINE_STATE.get(current, ())


def slot_routine_state_advance(current, target):
    """Move a cycle counts to target or raise ValueError for a forbidden step."""
    if not slot_routine_state_allowed(current, target):
        raise ValueError("slot_routine_state: cannot go from %s to %s" % (current, target))
    return target


def slot_routine_state_terminal():
    """List the states of the cycle counts flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_ROUTINE_STATE.items() if not nxt)


TALLY_FLAGGED_TIER = ((286, 'calm'), (292, 'fast'), (441, 'rush'), (714, 'mid'))


def tally_flagged_tier(value):
    """Return the secondary band for a cycle counts width.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_flagged_tier: negative value %r" % (value,))
    for limit, label in TALLY_FLAGGED_TIER:
        if value <= limit:
            return label
    return TALLY_FLAGGED_TIER[-1][1]


def trace_strict_format(record):
    """Render one cycle counts row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_GATE_NIGHTLY_NORM_REPLACEMENTS = (('#', ' no '), ('&', ' '), ('/', '+'))


def gate_nightly_norm(text):
    """Normalize a free-text cycle counts label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:33]


_SLOT_VERIFIED_SCORE_WEIGHTS = {'width': 6, 'level': 7, 'budget': 2, 'velocity': 4}


def slot_verified_score(record):
    """Weighted cycle counts limit score clamped to 0..100."""
    total = 0
    for key, weight in _SLOT_VERIFIED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_verified_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


PLAN_PENDING_STATE = {'low': ('heavy', 'extra'), 'bulk': ('extra', 'heavy', 'slow'), 'slow': ('heavy',), 'heavy': ('extra',), 'extra': ()}


def plan_pending_state_allowed(current, target):
    """Return True when a cycle counts may move from secondary state current to target."""
    return target in PLAN_PENDING_STATE.get(current, ())


def plan_pending_state_advance(current, target):
    """Move a cycle counts to target or raise ValueError for a forbidden step."""
    if not plan_pending_state_allowed(current, target):
        raise ValueError("plan_pending_state: cannot go from %s to %s" % (current, target))
    return target


def plan_pending_state_terminal():
    """List the states of the cycle counts flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_PENDING_STATE.items() if not nxt)


class RuleStrictClass(object):
    """A cycle counts record with velocity and retries limits."""

    MAX_VELOCITY = 100

    def __init__(self, ident, velocity, retries=0):
        if not ident:
            raise ValueError("RuleStrictClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("RuleStrictClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.retries = retries

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "retries": self.retries}

    def is_over(self):
        """True when retries exceeds 4x the velocity."""
        return self.retries > self.velocity * 4

    def __repr__(self):
        return "RuleStrictClass(%r, velocity=%r)" % (self.ident, self.velocity)


_PLAN_ROUTINE_REGEX_RE = re.compile(r"^FTK-[A-Z0-9]{5,7}$")


def plan_routine_regex(code):
    """Validate a cycle counts primary code (FTK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("plan_routine_regex: malformed code %r" % (code,))
    return cleaned


def set_counted_qty(store, count_id, counted):
    """Set counted qty."""
    if counted < 0:
        raise ValueError("set_counted_qty: negative counted")
    rec = store[count_id]
    if rec["counted"] == counted:
        return rec["counted"]
    before = copy.deepcopy(rec)
    rec["counted"] = counted
    audit.record("set_counted_qty", "cycle_counts", count_id, before, rec)
    return counted
