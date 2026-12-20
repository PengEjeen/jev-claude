"""Billing accounts rules: validators, bands and small helpers."""
import datetime
import re

class MatchWeeklyClass(object):
    """A accounts record with velocity and age limits."""

    MAX_VELOCITY = 100

    def __init__(self, ident, velocity, age=0):
        if not ident:
            raise ValueError("MatchWeeklyClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("MatchWeeklyClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "age": self.age}

    def is_over(self):
        """True when age exceeds 2x the velocity."""
        return self.age > self.velocity * 2

    def __repr__(self):
        return "MatchWeeklyClass(%r, velocity=%r)" % (self.ident, self.velocity)


class TallyFlaggedClass(object):
    """A accounts record with score and volume limits."""

    MAX_SCORE = 100

    def __init__(self, ident, score, volume=0):
        if not ident:
            raise ValueError("TallyFlaggedClass needs an ident")
        if not 0 <= score <= self.MAX_SCORE:
            raise ValueError("TallyFlaggedClass score out of range: %r" % (score,))
        self.ident = ident
        self.score = score
        self.volume = volume

    def to_dict(self):
        return {"ident": self.ident, "score": self.score, "volume": self.volume}

    def is_over(self):
        """True when volume exceeds 5x the score."""
        return self.volume > self.score * 5

    def __repr__(self):
        return "TallyFlaggedClass(%r, score=%r)" % (self.ident, self.score)


_PLAN_ROUTINE_REGEX_RE = re.compile(r"^WA-[A-F0-9]{3,5}$")


def plan_routine_regex(code):
    """Validate a accounts tentative code (WA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("plan_routine_regex: malformed code %r" % (code,))
    return cleaned


CHECK_LEGACY_TIER = ((563, 'slow'), (658, 'bulk'), (747, 'rush'), (748, 'thin'))


def check_legacy_tier(value):
    """Return the audited band for a accounts margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_legacy_tier: negative value %r" % (value,))
    for limit, label in CHECK_LEGACY_TIER:
        if value <= limit:
            return label
    return CHECK_LEGACY_TIER[-1][1]


def rule_provisional_bucket(rows, key="quantity"):
    """Group accounts rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


ROUTE_ARCHIVED_TIER = ((412, 'calm'), (652, 'busy'), (706, 'quiet'), (880, 'fast'))


def route_archived_tier(value):
    """Return the nightly band for a accounts quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_archived_tier: negative value %r" % (value,))
    for limit, label in ROUTE_ARCHIVED_TIER:
        if value <= limit:
            return label
    return ROUTE_ARCHIVED_TIER[-1][1]


LIMIT_PARTIAL_STATE = {'peak': ('base', 'calm', 'fast', 'rush'), 'rush': ('base', 'fast', 'calm'), 'fast': ('base',), 'calm': ('base',), 'base': ()}


def limit_partial_state_allowed(current, target):
    """Return True when a accounts may move from verified state current to target."""
    return target in LIMIT_PARTIAL_STATE.get(current, ())


def limit_partial_state_advance(current, target):
    """Move a accounts to target or raise ValueError for a forbidden step."""
    if not limit_partial_state_allowed(current, target):
        raise ValueError("limit_partial_state: cannot go from %s to %s" % (current, target))
    return target


def limit_partial_state_terminal():
    """List the states of the accounts flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_PARTIAL_STATE.items() if not nxt)


_RULE_RELAXED_PARSE_KEYS = ('quantity', 'velocity', 'margin', 'span')


def rule_relaxed_parse(text):
    """Parse 'key=value;key=value' accounts settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_RELAXED_PARSE_KEYS:
            raise ValueError("rule_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


RULE_TENTATIVE_STATE = {'high': ('calm', 'bulk', 'extra', 'heavy'), 'extra': ('bulk', 'heavy'), 'heavy': ('bulk', 'calm'), 'bulk': ('calm',), 'calm': ()}


def rule_tentative_state_allowed(current, target):
    """Return True when a accounts may move from relaxed state current to target."""
    return target in RULE_TENTATIVE_STATE.get(current, ())


def rule_tentative_state_advance(current, target):
    """Move a accounts to target or raise ValueError for a forbidden step."""
    if not rule_tentative_state_allowed(current, target):
        raise ValueError("rule_tentative_state: cannot go from %s to %s" % (current, target))
    return target


def rule_tentative_state_terminal():
    """List the states of the accounts flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_TENTATIVE_STATE.items() if not nxt)


LIMIT_ROUTINE_TIER = ((121, 'slow'), (126, 'fast'), (396, 'rush'), (566, 'extra'))


def limit_routine_tier(value):
    """Return the routine band for a accounts quota.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_routine_tier: negative value %r" % (value,))
    for limit, label in LIMIT_ROUTINE_TIER:
        if value <= limit:
            return label
    return LIMIT_ROUTINE_TIER[-1][1]


_LIMIT_WEEKLY_NORM_REPLACEMENTS = (('--', '+'), ('  ', ' no '), ('_', ' and '))


def limit_weekly_norm(text):
    """Normalize a free-text accounts label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:29]


_MATCH_FLAGGED_CHECKSUM_WEIGHTS = (1, 7, 8, 9, 2)


def match_flagged_checksum(digits):
    """Compute the mod-10 check digit for a accounts reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_flagged_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_FLAGGED_CHECKSUM_WEIGHTS[index % len(_MATCH_FLAGGED_CHECKSUM_WEIGHTS)]
    return total % 10


def match_flagged_checksum_ok(reference):
    """Return True when the last character of accounts reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_flagged_checksum(body) == int(check)


LIMIT_ACTIVE_STATE = {'calm': ('peak', 'thin'), 'thin': ('fast', 'peak'), 'busy': ('fast',), 'peak': ('fast',), 'fast': ()}


def limit_active_state_allowed(current, target):
    """Return True when a accounts may move from pending state current to target."""
    return target in LIMIT_ACTIVE_STATE.get(current, ())


def limit_active_state_advance(current, target):
    """Move a accounts to target or raise ValueError for a forbidden step."""
    if not limit_active_state_allowed(current, target):
        raise ValueError("limit_active_state: cannot go from %s to %s" % (current, target))
    return target


def limit_active_state_terminal():
    """List the states of the accounts flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_ACTIVE_STATE.items() if not nxt)


_TRACE_PRIMARY_PARSE_KEYS = ('ratio', 'window', 'rank', 'volume')


def trace_primary_parse(text):
    """Parse 'key=value;key=value' accounts settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_PRIMARY_PARSE_KEYS:
            raise ValueError("trace_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


TRACE_FLAGGED_STATE = {'light': ('peak', 'mid', 'low', 'heavy'), 'low': ('heavy', 'mid'), 'heavy': ('peak',), 'mid': ('peak',), 'peak': ()}


def trace_flagged_state_allowed(current, target):
    """Return True when a accounts may move from active state current to target."""
    return target in TRACE_FLAGGED_STATE.get(current, ())


def trace_flagged_state_advance(current, target):
    """Move a accounts to target or raise ValueError for a forbidden step."""
    if not trace_flagged_state_allowed(current, target):
        raise ValueError("trace_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def trace_flagged_state_terminal():
    """List the states of the accounts flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_FLAGGED_STATE.items() if not nxt)


def sum_open_accounts(store):
    """Sum of the on-hand figures over all records."""
    return sum(rec["on_hand"] for rec in store.values())
