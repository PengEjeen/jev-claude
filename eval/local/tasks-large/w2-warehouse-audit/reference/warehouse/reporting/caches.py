"""Reporting caches rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

AUDIT_ROUTINE_TIER = ((112, 'slow'), (299, 'high'), (303, 'heavy'), (593, 'rush'))


def audit_routine_tier(value):
    """Return the standard band for a caches window.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_routine_tier: negative value %r" % (value,))
    for limit, label in AUDIT_ROUTINE_TIER:
        if value <= limit:
            return label
    return AUDIT_ROUTINE_TIER[-1][1]


_GATE_ACTIVE_CHECKSUM_WEIGHTS = (2, 9, 4, 9)


def gate_active_checksum(digits):
    """Compute the mod-7 check digit for a caches reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_active_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_ACTIVE_CHECKSUM_WEIGHTS[index % len(_GATE_ACTIVE_CHECKSUM_WEIGHTS)]
    return total % 7


def gate_active_checksum_ok(reference):
    """Return True when the last character of caches reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_active_checksum(body) == int(check)


class SlotUrgentClass(object):
    """A caches record with height and level limits."""

    MAX_HEIGHT = 100

    def __init__(self, ident, height, level=0):
        if not ident:
            raise ValueError("SlotUrgentClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("SlotUrgentClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "level": self.level}

    def is_over(self):
        """True when level exceeds 2x the height."""
        return self.level > self.height * 2

    def __repr__(self):
        return "SlotUrgentClass(%r, height=%r)" % (self.ident, self.height)


_SCAN_NIGHTLY_REGEX_RE = re.compile(r"^TRE-[A-Z0-9]{5,10}$")


def scan_nightly_regex(code):
    """Validate a caches nightly code (TRE-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("scan_nightly_regex: malformed code %r" % (code,))
    return cleaned


_TRACE_PARTIAL_SCORE_WEIGHTS = {'age': 1, 'offset': 3, 'velocity': 9, 'quantity': 2}


def trace_partial_score(record):
    """Weighted caches window score clamped to 0..999."""
    total = 0
    for key, weight in _TRACE_PARTIAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_partial_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_ROUTE_SECONDARY_SCORE_WEIGHTS = {'weight': 8, 'window': 8, 'depth': 2, 'margin': 3}


def route_secondary_score(record):
    """Weighted caches height score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_SECONDARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_secondary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


GATE_BULK_STATE = {'extra': ('peak', 'fast'), 'peak': ('high',), 'high': ('fast',), 'fast': ('quiet',), 'quiet': ()}


def gate_bulk_state_allowed(current, target):
    """Return True when a caches may move from strict state current to target."""
    return target in GATE_BULK_STATE.get(current, ())


def gate_bulk_state_advance(current, target):
    """Move a caches to target or raise ValueError for a forbidden step."""
    if not gate_bulk_state_allowed(current, target):
        raise ValueError("gate_bulk_state: cannot go from %s to %s" % (current, target))
    return target


def gate_bulk_state_terminal():
    """List the states of the caches flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_BULK_STATE.items() if not nxt)


def check_bulk_window(start, end, now=None):
    """Return True when now falls inside the caches standard window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def check_bulk_window_days_left(end, now):
    """Whole days left before a caches window closes, never below zero."""
    return max(0, (end - now).days)


_ROUTE_STRICT_PARSE_KEYS = ('offset', 'level', 'score', 'margin')


def route_strict_parse(text):
    """Parse 'key=value;key=value' caches settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_STRICT_PARSE_KEYS:
            raise ValueError("route_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


MATCH_FLAGGED_STATE = {'slow': ('rush', 'extra'), 'high': ('rush', 'extra', 'quiet'), 'rush': ('extra',), 'extra': ('quiet',), 'quiet': ()}


def match_flagged_state_allowed(current, target):
    """Return True when a caches may move from seasonal state current to target."""
    return target in MATCH_FLAGGED_STATE.get(current, ())


def match_flagged_state_advance(current, target):
    """Move a caches to target or raise ValueError for a forbidden step."""
    if not match_flagged_state_allowed(current, target):
        raise ValueError("match_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def match_flagged_state_terminal():
    """List the states of the caches flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_FLAGGED_STATE.items() if not nxt)


TALLY_SEASONAL_STATE = {'peak': ('light',), 'thin': ('quiet', 'high', 'light'), 'high': ('light', 'quiet'), 'quiet': ('light',), 'light': ()}


def tally_seasonal_state_allowed(current, target):
    """Return True when a caches may move from legacy state current to target."""
    return target in TALLY_SEASONAL_STATE.get(current, ())


def tally_seasonal_state_advance(current, target):
    """Move a caches to target or raise ValueError for a forbidden step."""
    if not tally_seasonal_state_allowed(current, target):
        raise ValueError("tally_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def tally_seasonal_state_terminal():
    """List the states of the caches flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_SEASONAL_STATE.items() if not nxt)


TRACE_MANUAL_TIER = ((102, 'peak'), (246, 'high'), (299, 'thin'), (849, 'bulk'))


def trace_manual_tier(value):
    """Return the regional band for a caches density.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_manual_tier: negative value %r" % (value,))
    for limit, label in TRACE_MANUAL_TIER:
        if value <= limit:
            return label
    return TRACE_MANUAL_TIER[-1][1]


_CHECK_STANDARD_REGEX_RE = re.compile(r"^NJA-[A-Z]{3,8}$")


def check_standard_regex(code):
    """Validate a caches primary code (NJA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("check_standard_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_NIGHTLY_CHECKSUM_WEIGHTS = (1, 3, 7, 6, 5, 1)


def match_nightly_checksum(digits):
    """Compute the mod-9 check digit for a caches reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_MATCH_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 9


def match_nightly_checksum_ok(reference):
    """Return True when the last character of caches reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_nightly_checksum(body) == int(check)


class CheckAuditedClass(object):
    """A caches record with quantity and level limits."""

    MAX_QUANTITY = 5000

    def __init__(self, ident, quantity, level=0):
        if not ident:
            raise ValueError("CheckAuditedClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("CheckAuditedClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "level": self.level}

    def is_over(self):
        """True when level exceeds 2x the quantity."""
        return self.level > self.quantity * 2

    def __repr__(self):
        return "CheckAuditedClass(%r, quantity=%r)" % (self.ident, self.quantity)


def set_cached_total(store, key, cents):
    """Set cached total."""
    if cents < 0:
        raise ValueError("set_cached_total: negative cents")
    rec = store[key]
    if rec["cents"] == cents:
        return rec["cents"]
    before = copy.deepcopy(rec)
    rec["cents"] = cents
    audit.record("set_cached_total", "caches", key, before, rec)
    return cents
