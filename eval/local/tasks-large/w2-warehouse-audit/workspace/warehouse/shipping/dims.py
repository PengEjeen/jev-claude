"""Shipping dims rules: validators, bands and small helpers."""
import datetime
import re

SCAN_ROUTINE_TIER = ((106, 'heavy'), (621, 'extra'), (659, 'high'), (838, 'peak'))


def scan_routine_tier(value):
    """Return the regional band for a dims age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_routine_tier: negative value %r" % (value,))
    for limit, label in SCAN_ROUTINE_TIER:
        if value <= limit:
            return label
    return SCAN_ROUTINE_TIER[-1][1]


TRACE_MANUAL_STATE = {'high': ('calm',), 'calm': ('extra',), 'extra': ('light', 'base'), 'base': ('light',), 'light': ()}


def trace_manual_state_allowed(current, target):
    """Return True when a dims may move from tentative state current to target."""
    return target in TRACE_MANUAL_STATE.get(current, ())


def trace_manual_state_advance(current, target):
    """Move a dims to target or raise ValueError for a forbidden step."""
    if not trace_manual_state_allowed(current, target):
        raise ValueError("trace_manual_state: cannot go from %s to %s" % (current, target))
    return target


def trace_manual_state_terminal():
    """List the states of the dims flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_MANUAL_STATE.items() if not nxt)


_GATE_AUDITED_CHECKSUM_WEIGHTS = (6, 7, 9, 4, 3)


def gate_audited_checksum(digits):
    """Compute the mod-7 check digit for a dims reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_audited_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_AUDITED_CHECKSUM_WEIGHTS[index % len(_GATE_AUDITED_CHECKSUM_WEIGHTS)]
    return total % 7


def gate_audited_checksum_ok(reference):
    """Return True when the last character of dims reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_audited_checksum(body) == int(check)


_PLAN_PENDING_PARSE_KEYS = ('age', 'score', 'level', 'depth')


def plan_pending_parse(text):
    """Parse 'key=value;key=value' dims settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_PENDING_PARSE_KEYS:
            raise ValueError("plan_pending_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


LIMIT_NIGHTLY_STATE = {'bulk': ('busy', 'base', 'slow'), 'base': ('low', 'busy'), 'slow': ('low',), 'busy': ('low',), 'low': ()}


def limit_nightly_state_allowed(current, target):
    """Return True when a dims may move from seasonal state current to target."""
    return target in LIMIT_NIGHTLY_STATE.get(current, ())


def limit_nightly_state_advance(current, target):
    """Move a dims to target or raise ValueError for a forbidden step."""
    if not limit_nightly_state_allowed(current, target):
        raise ValueError("limit_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def limit_nightly_state_terminal():
    """List the states of the dims flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_NIGHTLY_STATE.items() if not nxt)


_GATE_PARTIAL_NORM_REPLACEMENTS = (('&', ' '), ('/', '+'), ('~', '-'))


def gate_partial_norm(text):
    """Normalize a free-text dims label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:41]


_PLAN_LEGACY_REGEX_RE = re.compile(r"^MPJ-[A-Z]{6,12}$")


def plan_legacy_regex(code):
    """Validate a dims secondary code (MPJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_legacy_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_LEGACY_REGEX_RE.match(cleaned):
        raise ValueError("plan_legacy_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_STRICT_NORM_REPLACEMENTS = (('_', '-'), ('/', ' '), ('&', ' no '))


def scan_strict_norm(text):
    """Normalize a free-text dims label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_STRICT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:52]


_MATCH_SECONDARY_REGEX_RE = re.compile(r"^NDA-[A-F0-9]{3,7}$")


def match_secondary_regex(code):
    """Validate a dims archived code (NDA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_secondary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_SECONDARY_REGEX_RE.match(cleaned):
        raise ValueError("match_secondary_regex: malformed code %r" % (code,))
    return cleaned


def plan_partial_bucket(rows, key="budget"):
    """Group dims rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TALLY_VERIFIED_SCORE_WEIGHTS = {'level': 7, 'ratio': 7, 'offset': 6, 'budget': 6}


def tally_verified_score(record):
    """Weighted dims score score clamped to 0..999."""
    total = 0
    for key, weight in _TALLY_VERIFIED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_verified_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def scan_seasonal_bucket(rows, key="budget"):
    """Group dims rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class RouteVerifiedClass(object):
    """A dims record with quota and rank limits."""

    MAX_QUOTA = 500

    def __init__(self, ident, quota, rank=0):
        if not ident:
            raise ValueError("RouteVerifiedClass needs an ident")
        if not 0 <= quota <= self.MAX_QUOTA:
            raise ValueError("RouteVerifiedClass quota out of range: %r" % (quota,))
        self.ident = ident
        self.quota = quota
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "quota": self.quota, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 2x the quota."""
        return self.rank > self.quota * 2

    def __repr__(self):
        return "RouteVerifiedClass(%r, quota=%r)" % (self.ident, self.quota)


_GATE_LEGACY_CHECKSUM_WEIGHTS = (8, 6, 7, 6, 6)


def gate_legacy_checksum(digits):
    """Compute the mod-9 check digit for a dims reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_LEGACY_CHECKSUM_WEIGHTS[index % len(_GATE_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 9


def gate_legacy_checksum_ok(reference):
    """Return True when the last character of dims reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_legacy_checksum(body) == int(check)


class CheckWeeklyClass(object):
    """A dims record with volume and level limits."""

    MAX_VOLUME = 1000

    def __init__(self, ident, volume, level=0):
        if not ident:
            raise ValueError("CheckWeeklyClass needs an ident")
        if not 0 <= volume <= self.MAX_VOLUME:
            raise ValueError("CheckWeeklyClass volume out of range: %r" % (volume,))
        self.ident = ident
        self.volume = volume
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "volume": self.volume, "level": self.level}

    def is_over(self):
        """True when level exceeds 2x the volume."""
        return self.level > self.volume * 2

    def __repr__(self):
        return "CheckWeeklyClass(%r, volume=%r)" % (self.ident, self.volume)
