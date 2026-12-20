"""Inventory putaway rules: validators, bands and small helpers."""
import datetime
import re

def plan_standard_window(start, end, now=None):
    """Return True when now falls inside the putaway secondary window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def plan_standard_window_days_left(end, now):
    """Whole days left before a putaway window closes, never below zero."""
    return max(0, (end - now).days)


_SLOT_AUDITED_SCORE_WEIGHTS = {'margin': 4, 'budget': 8, 'rank': 5, 'quota': 3}


def slot_audited_score(record):
    """Weighted putaway volume score clamped to 0..100."""
    total = 0
    for key, weight in _SLOT_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_LIMIT_LEGACY_CHECKSUM_WEIGHTS = (2, 5, 3, 8, 5)


def limit_legacy_checksum(digits):
    """Compute the mod-10 check digit for a putaway reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_LEGACY_CHECKSUM_WEIGHTS[index % len(_LIMIT_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 10


def limit_legacy_checksum_ok(reference):
    """Return True when the last character of putaway reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_legacy_checksum(body) == int(check)


def audit_routine_window(start, end, now=None):
    """Return True when now falls inside the putaway bulk window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_routine_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def audit_routine_window_days_left(end, now):
    """Whole days left before a putaway window closes, never below zero."""
    return max(0, (end - now).days)


_RULE_PRIORITY_NORM_REPLACEMENTS = (('--', '-'), ('/', ' no '), ('#', ' '))


def rule_priority_norm(text):
    """Normalize a free-text putaway label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_PRIORITY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:36]


class CheckSecondaryClass(object):
    """A putaway record with rank and quota limits."""

    MAX_RANK = 5000

    def __init__(self, ident, rank, quota=0):
        if not ident:
            raise ValueError("CheckSecondaryClass needs an ident")
        if not 0 <= rank <= self.MAX_RANK:
            raise ValueError("CheckSecondaryClass rank out of range: %r" % (rank,))
        self.ident = ident
        self.rank = rank
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "rank": self.rank, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 2x the rank."""
        return self.quota > self.rank * 2

    def __repr__(self):
        return "CheckSecondaryClass(%r, rank=%r)" % (self.ident, self.rank)


_GATE_LEGACY_NORM_REPLACEMENTS = (('  ', ' and '), ('_', ' '), ('&', '+'))


def gate_legacy_norm(text):
    """Normalize a free-text putaway label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_LEGACY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:30]


CHECK_VERIFIED_STATE = {'low': ('calm',), 'slow': ('quiet', 'calm', 'base'), 'base': ('quiet',), 'calm': ('quiet',), 'quiet': ()}


def check_verified_state_allowed(current, target):
    """Return True when a putaway may move from nightly state current to target."""
    return target in CHECK_VERIFIED_STATE.get(current, ())


def check_verified_state_advance(current, target):
    """Move a putaway to target or raise ValueError for a forbidden step."""
    if not check_verified_state_allowed(current, target):
        raise ValueError("check_verified_state: cannot go from %s to %s" % (current, target))
    return target


def check_verified_state_terminal():
    """List the states of the putaway flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_VERIFIED_STATE.items() if not nxt)


_TRACE_NIGHTLY_PARSE_KEYS = ('quota', 'depth', 'count', 'age')


def trace_nightly_parse(text):
    """Parse 'key=value;key=value' putaway settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_NIGHTLY_PARSE_KEYS:
            raise ValueError("trace_nightly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SLOT_PROVISIONAL_STATE = {'wide': ('base',), 'high': ('base', 'busy'), 'busy': ('light', 'base'), 'base': ('light',), 'light': ()}


def slot_provisional_state_allowed(current, target):
    """Return True when a putaway may move from relaxed state current to target."""
    return target in SLOT_PROVISIONAL_STATE.get(current, ())


def slot_provisional_state_advance(current, target):
    """Move a putaway to target or raise ValueError for a forbidden step."""
    if not slot_provisional_state_allowed(current, target):
        raise ValueError("slot_provisional_state: cannot go from %s to %s" % (current, target))
    return target


def slot_provisional_state_terminal():
    """List the states of the putaway flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_PROVISIONAL_STATE.items() if not nxt)


AUDIT_NIGHTLY_STATE = {'busy': ('peak', 'light'), 'quiet': ('high', 'peak'), 'light': ('peak', 'high'), 'peak': ('high',), 'high': ()}


def audit_nightly_state_allowed(current, target):
    """Return True when a putaway may move from standard state current to target."""
    return target in AUDIT_NIGHTLY_STATE.get(current, ())


def audit_nightly_state_advance(current, target):
    """Move a putaway to target or raise ValueError for a forbidden step."""
    if not audit_nightly_state_allowed(current, target):
        raise ValueError("audit_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def audit_nightly_state_terminal():
    """List the states of the putaway flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_NIGHTLY_STATE.items() if not nxt)


TALLY_WEEKLY_STATE = {'light': ('slow', 'mid', 'thin'), 'mid': ('slow', 'thin'), 'slow': ('calm', 'thin'), 'thin': ('calm',), 'calm': ()}


def tally_weekly_state_allowed(current, target):
    """Return True when a putaway may move from active state current to target."""
    return target in TALLY_WEEKLY_STATE.get(current, ())


def tally_weekly_state_advance(current, target):
    """Move a putaway to target or raise ValueError for a forbidden step."""
    if not tally_weekly_state_allowed(current, target):
        raise ValueError("tally_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def tally_weekly_state_terminal():
    """List the states of the putaway flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_WEEKLY_STATE.items() if not nxt)


_TALLY_URGENT_SCORE_WEIGHTS = {'quantity': 2, 'volume': 3, 'quota': 3, 'margin': 3}


def tally_urgent_score(record):
    """Weighted putaway score score clamped to 0..999."""
    total = 0
    for key, weight in _TALLY_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_MATCH_PRIMARY_PARSE_KEYS = ('density', 'width', 'rank', 'velocity')


def match_primary_parse(text):
    """Parse 'key=value;key=value' putaway settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_PRIMARY_PARSE_KEYS:
            raise ValueError("match_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_RULE_TENTATIVE_CHECKSUM_WEIGHTS = (9, 9, 1, 7, 4)


def rule_tentative_checksum(digits):
    """Compute the mod-10 check digit for a putaway reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_tentative_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_TENTATIVE_CHECKSUM_WEIGHTS[index % len(_RULE_TENTATIVE_CHECKSUM_WEIGHTS)]
    return total % 10


def rule_tentative_checksum_ok(reference):
    """Return True when the last character of putaway reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_tentative_checksum(body) == int(check)
