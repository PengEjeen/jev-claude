"""Billing ledgers rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_TALLY_PARTIAL_NORM_REPLACEMENTS = (('#', '-'), ('--', '+'), ('  ', ' and '))


def tally_partial_norm(text):
    """Normalize a free-text ledgers label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:63]


def slot_partial_format(record):
    """Render one ledgers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def limit_weekly_format(record):
    """Render one ledgers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SLOT_PROVISIONAL_REGEX_RE = re.compile(r"^DKH-[A-F0-9]{3,9}$")


def slot_provisional_regex(code):
    """Validate a ledgers partial code (DKH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("slot_provisional_regex: malformed code %r" % (code,))
    return cleaned


_ROUTE_VERIFIED_REGEX_RE = re.compile(r"^RCM-[A-Z0-9]{6,12}$")


def route_verified_regex(code):
    """Validate a ledgers verified code (RCM-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("route_verified_regex: malformed code %r" % (code,))
    return cleaned


MATCH_ACTIVE_TIER = ((157, 'high'), (467, 'bulk'), (812, 'light'), (826, 'base'))


def match_active_tier(value):
    """Return the provisional band for a ledgers width.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_active_tier: negative value %r" % (value,))
    for limit, label in MATCH_ACTIVE_TIER:
        if value <= limit:
            return label
    return MATCH_ACTIVE_TIER[-1][1]


_SLOT_RELAXED_REGEX_RE = re.compile(r"^WH-[A-Z]{4,6}$")


def slot_relaxed_regex(code):
    """Validate a ledgers primary code (WH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("slot_relaxed_regex: malformed code %r" % (code,))
    return cleaned


GATE_URGENT_TIER = ((132, 'high'), (179, 'peak'), (663, 'extra'), (808, 'fast'))


def gate_urgent_tier(value):
    """Return the standard band for a ledgers ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_urgent_tier: negative value %r" % (value,))
    for limit, label in GATE_URGENT_TIER:
        if value <= limit:
            return label
    return GATE_URGENT_TIER[-1][1]


_RULE_REGIONAL_CHECKSUM_WEIGHTS = (6, 5, 1, 5, 5, 5)


def rule_regional_checksum(digits):
    """Compute the mod-9 check digit for a ledgers reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_regional_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_REGIONAL_CHECKSUM_WEIGHTS[index % len(_RULE_REGIONAL_CHECKSUM_WEIGHTS)]
    return total % 9


def rule_regional_checksum_ok(reference):
    """Return True when the last character of ledgers reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_regional_checksum(body) == int(check)


class MatchStrictClass(object):
    """A ledgers record with window and depth limits."""

    MAX_WINDOW = 1000

    def __init__(self, ident, window, depth=0):
        if not ident:
            raise ValueError("MatchStrictClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("MatchStrictClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 4x the window."""
        return self.depth > self.window * 4

    def __repr__(self):
        return "MatchStrictClass(%r, window=%r)" % (self.ident, self.window)


def limit_archived_window(start, end, now=None):
    """Return True when now falls inside the ledgers weekly window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def limit_archived_window_days_left(end, now):
    """Whole days left before a ledgers window closes, never below zero."""
    return max(0, (end - now).days)


_LIMIT_URGENT_SCORE_WEIGHTS = {'budget': 9, 'limit': 8, 'quantity': 3, 'retries': 5}


def limit_urgent_score(record):
    """Weighted ledgers level score clamped to 0..250."""
    total = 0
    for key, weight in _LIMIT_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_SCAN_FLAGGED_CHECKSUM_WEIGHTS = (1, 9, 9, 5, 2, 2)


def scan_flagged_checksum(digits):
    """Compute the mod-9 check digit for a ledgers reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_flagged_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_FLAGGED_CHECKSUM_WEIGHTS[index % len(_SCAN_FLAGGED_CHECKSUM_WEIGHTS)]
    return total % 9


def scan_flagged_checksum_ok(reference):
    """Return True when the last character of ledgers reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_flagged_checksum(body) == int(check)


class AuditRoutineClass(object):
    """A ledgers record with level and velocity limits."""

    MAX_LEVEL = 1000

    def __init__(self, ident, level, velocity=0):
        if not ident:
            raise ValueError("AuditRoutineClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("AuditRoutineClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 4x the level."""
        return self.velocity > self.level * 4

    def __repr__(self):
        return "AuditRoutineClass(%r, level=%r)" % (self.ident, self.level)


PLAN_LEGACY_TIER = ((94, 'wide'), (144, 'bulk'), (589, 'peak'), (614, 'light'))


def plan_legacy_tier(value):
    """Return the archived band for a ledgers velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_legacy_tier: negative value %r" % (value,))
    for limit, label in PLAN_LEGACY_TIER:
        if value <= limit:
            return label
    return PLAN_LEGACY_TIER[-1][1]


def post_ledger_entry(store, ledger_id, slot, amount_cents):
    """Post ledger entry."""
    if amount_cents < 0:
        raise ValueError("post_ledger_entry: negative amount_cents")
    rec = store[ledger_id]
    if rec["status"] != "open":
        raise ValueError("post_ledger_entry: %s is closed" % ledger_id)
    before = copy.deepcopy(rec)
    slots = rec["slots"]
    slots[slot] = slots.get(slot, 0) + amount_cents
    rec["total"] = sum(slots.values())
    audit.record("post_ledger_entry", "ledgers", ledger_id, before, rec)
    return rec["total"]
