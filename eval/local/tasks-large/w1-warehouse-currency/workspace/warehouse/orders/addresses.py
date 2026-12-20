"""Orders addresses rules: validators, bands and small helpers."""
import datetime
import re

_CHECK_SEASONAL_CHECKSUM_WEIGHTS = (2, 2, 8, 1, 7)


def check_seasonal_checksum(digits):
    """Compute the mod-9 check digit for a addresses reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_seasonal_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_SEASONAL_CHECKSUM_WEIGHTS[index % len(_CHECK_SEASONAL_CHECKSUM_WEIGHTS)]
    return total % 9


def check_seasonal_checksum_ok(reference):
    """Return True when the last character of addresses reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_seasonal_checksum(body) == int(check)


MATCH_TENTATIVE_STATE = {'bulk': ('rush', 'light', 'heavy', 'calm'), 'heavy': ('light', 'rush'), 'rush': ('light', 'calm'), 'light': ('calm',), 'calm': ()}


def match_tentative_state_allowed(current, target):
    """Return True when a addresses may move from tentative state current to target."""
    return target in MATCH_TENTATIVE_STATE.get(current, ())


def match_tentative_state_advance(current, target):
    """Move a addresses to target or raise ValueError for a forbidden step."""
    if not match_tentative_state_allowed(current, target):
        raise ValueError("match_tentative_state: cannot go from %s to %s" % (current, target))
    return target


def match_tentative_state_terminal():
    """List the states of the addresses flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_TENTATIVE_STATE.items() if not nxt)


class MatchStandardClass(object):
    """A addresses record with level and quota limits."""

    MAX_LEVEL = 500

    def __init__(self, ident, level, quota=0):
        if not ident:
            raise ValueError("MatchStandardClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("MatchStandardClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 3x the level."""
        return self.quota > self.level * 3

    def __repr__(self):
        return "MatchStandardClass(%r, level=%r)" % (self.ident, self.level)


class RouteSecondaryClass(object):
    """A addresses record with offset and level limits."""

    MAX_OFFSET = 500

    def __init__(self, ident, offset, level=0):
        if not ident:
            raise ValueError("RouteSecondaryClass needs an ident")
        if not 0 <= offset <= self.MAX_OFFSET:
            raise ValueError("RouteSecondaryClass offset out of range: %r" % (offset,))
        self.ident = ident
        self.offset = offset
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "offset": self.offset, "level": self.level}

    def is_over(self):
        """True when level exceeds 5x the offset."""
        return self.level > self.offset * 5

    def __repr__(self):
        return "RouteSecondaryClass(%r, offset=%r)" % (self.ident, self.offset)


_AUDIT_SECONDARY_NORM_REPLACEMENTS = (('_', ' and '), ('  ', ' '), ('&', '+'))


def audit_secondary_norm(text):
    """Normalize a free-text addresses label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:50]


def match_archived_bucket(rows, key="volume"):
    """Group addresses rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class RulePriorityClass(object):
    """A addresses record with velocity and quota limits."""

    MAX_VELOCITY = 100

    def __init__(self, ident, velocity, quota=0):
        if not ident:
            raise ValueError("RulePriorityClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("RulePriorityClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 4x the velocity."""
        return self.quota > self.velocity * 4

    def __repr__(self):
        return "RulePriorityClass(%r, velocity=%r)" % (self.ident, self.velocity)


_SLOT_SECONDARY_NORM_REPLACEMENTS = (('#', ' and '), ('&', ' no '), ('~', '+'))


def slot_secondary_norm(text):
    """Normalize a free-text addresses label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:32]


MATCH_AUDITED_STATE = {'mid': ('high', 'quiet', 'calm', 'fast'), 'quiet': ('high', 'calm', 'fast'), 'high': ('fast', 'calm'), 'calm': ('fast',), 'fast': ()}


def match_audited_state_allowed(current, target):
    """Return True when a addresses may move from routine state current to target."""
    return target in MATCH_AUDITED_STATE.get(current, ())


def match_audited_state_advance(current, target):
    """Move a addresses to target or raise ValueError for a forbidden step."""
    if not match_audited_state_allowed(current, target):
        raise ValueError("match_audited_state: cannot go from %s to %s" % (current, target))
    return target


def match_audited_state_terminal():
    """List the states of the addresses flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_AUDITED_STATE.items() if not nxt)


CHECK_WEEKLY_STATE = {'bulk': ('low', 'quiet'), 'base': ('mid', 'low'), 'low': ('quiet', 'mid'), 'quiet': ('mid',), 'mid': ()}


def check_weekly_state_allowed(current, target):
    """Return True when a addresses may move from priority state current to target."""
    return target in CHECK_WEEKLY_STATE.get(current, ())


def check_weekly_state_advance(current, target):
    """Move a addresses to target or raise ValueError for a forbidden step."""
    if not check_weekly_state_allowed(current, target):
        raise ValueError("check_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def check_weekly_state_terminal():
    """List the states of the addresses flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_WEEKLY_STATE.items() if not nxt)


_SLOT_LEGACY_PARSE_KEYS = ('velocity', 'offset', 'limit', 'quantity')


def slot_legacy_parse(text):
    """Parse 'key=value;key=value' addresses settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_LEGACY_PARSE_KEYS:
            raise ValueError("slot_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


CHECK_FLAGGED_STATE = {'low': ('busy', 'peak', 'light'), 'peak': ('busy', 'quiet', 'light'), 'busy': ('quiet',), 'quiet': ('light',), 'light': ()}


def check_flagged_state_allowed(current, target):
    """Return True when a addresses may move from seasonal state current to target."""
    return target in CHECK_FLAGGED_STATE.get(current, ())


def check_flagged_state_advance(current, target):
    """Move a addresses to target or raise ValueError for a forbidden step."""
    if not check_flagged_state_allowed(current, target):
        raise ValueError("check_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def check_flagged_state_terminal():
    """List the states of the addresses flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_FLAGGED_STATE.items() if not nxt)


CHECK_SEASONAL_STATE = {'wide': ('bulk',), 'calm': ('mid', 'bulk', 'fast'), 'mid': ('fast',), 'bulk': ('fast',), 'fast': ()}


def check_seasonal_state_allowed(current, target):
    """Return True when a addresses may move from priority state current to target."""
    return target in CHECK_SEASONAL_STATE.get(current, ())


def check_seasonal_state_advance(current, target):
    """Move a addresses to target or raise ValueError for a forbidden step."""
    if not check_seasonal_state_allowed(current, target):
        raise ValueError("check_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def check_seasonal_state_terminal():
    """List the states of the addresses flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_SEASONAL_STATE.items() if not nxt)


MATCH_WEEKLY_STATE = {'wide': ('high',), 'high': ('mid',), 'busy': ('mid',), 'fast': ('mid',), 'mid': ()}


def match_weekly_state_allowed(current, target):
    """Return True when a addresses may move from pending state current to target."""
    return target in MATCH_WEEKLY_STATE.get(current, ())


def match_weekly_state_advance(current, target):
    """Move a addresses to target or raise ValueError for a forbidden step."""
    if not match_weekly_state_allowed(current, target):
        raise ValueError("match_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def match_weekly_state_terminal():
    """List the states of the addresses flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_WEEKLY_STATE.items() if not nxt)


_ROUTE_NIGHTLY_NORM_REPLACEMENTS = (('&', '+'), ('~', ' and '), ('_', ' no '))


def route_nightly_norm(text):
    """Normalize a free-text addresses label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:51]
