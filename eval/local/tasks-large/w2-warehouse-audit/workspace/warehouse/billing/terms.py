"""Billing terms rules: validators, bands and small helpers."""
import datetime
import re

_RULE_PRIMARY_NORM_REPLACEMENTS = (('/', '-'), ('  ', '+'), ('--', ' no '))


def rule_primary_norm(text):
    """Normalize a free-text terms label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_PRIMARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:55]


def slot_routine_bucket(rows, key="margin"):
    """Group terms rows by margin and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_STRICT_PARSE_KEYS = ('limit', 'offset', 'level', 'ratio')


def plan_strict_parse(text):
    """Parse 'key=value;key=value' terms settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_STRICT_PARSE_KEYS:
            raise ValueError("plan_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_VERIFIED_SCORE_WEIGHTS = {'velocity': 3, 'quota': 1, 'width': 8, 'level': 1}


def route_verified_score(record):
    """Weighted terms span score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_VERIFIED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_verified_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def audit_weekly_bucket(rows, key="depth"):
    """Group terms rows by depth and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_SEASONAL_SCORE_WEIGHTS = {'retries': 7, 'budget': 9, 'ratio': 1, 'height': 5}


def match_seasonal_score(record):
    """Weighted terms weight score clamped to 0..250."""
    total = 0
    for key, weight in _MATCH_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


MATCH_ROUTINE_TIER = ((235, 'fast'), (342, 'base'), (617, 'busy'), (863, 'quiet'))


def match_routine_tier(value):
    """Return the tentative band for a terms window.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_routine_tier: negative value %r" % (value,))
    for limit, label in MATCH_ROUTINE_TIER:
        if value <= limit:
            return label
    return MATCH_ROUTINE_TIER[-1][1]


def check_bulk_format(record):
    """Render one terms row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class LimitTentativeClass(object):
    """A terms record with retries and window limits."""

    MAX_RETRIES = 1000

    def __init__(self, ident, retries, window=0):
        if not ident:
            raise ValueError("LimitTentativeClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("LimitTentativeClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "window": self.window}

    def is_over(self):
        """True when window exceeds 4x the retries."""
        return self.window > self.retries * 4

    def __repr__(self):
        return "LimitTentativeClass(%r, retries=%r)" % (self.ident, self.retries)


_ROUTE_WEEKLY_REGEX_RE = re.compile(r"^GKJ-[A-Z0-9]{6,11}$")


def route_weekly_regex(code):
    """Validate a terms verified code (GKJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("route_weekly_regex: malformed code %r" % (code,))
    return cleaned


TRACE_PRIORITY_STATE = {'quiet': ('wide', 'base'), 'wide': ('base',), 'base': ('peak', 'extra'), 'extra': ('peak',), 'peak': ()}


def trace_priority_state_allowed(current, target):
    """Return True when a terms may move from provisional state current to target."""
    return target in TRACE_PRIORITY_STATE.get(current, ())


def trace_priority_state_advance(current, target):
    """Move a terms to target or raise ValueError for a forbidden step."""
    if not trace_priority_state_allowed(current, target):
        raise ValueError("trace_priority_state: cannot go from %s to %s" % (current, target))
    return target


def trace_priority_state_terminal():
    """List the states of the terms flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_PRIORITY_STATE.items() if not nxt)


_TALLY_SEASONAL_REGEX_RE = re.compile(r"^PP-[A-Z]{3,9}$")


def tally_seasonal_regex(code):
    """Validate a terms manual code (PP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_seasonal_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_SEASONAL_REGEX_RE.match(cleaned):
        raise ValueError("tally_seasonal_regex: malformed code %r" % (code,))
    return cleaned


_CHECK_NIGHTLY_CHECKSUM_WEIGHTS = (2, 7, 6, 9, 2)


def check_nightly_checksum(digits):
    """Compute the mod-10 check digit for a terms reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_CHECK_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 10


def check_nightly_checksum_ok(reference):
    """Return True when the last character of terms reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_nightly_checksum(body) == int(check)


SLOT_STRICT_TIER = ((37, 'low'), (54, 'quiet'), (598, 'light'), (858, 'wide'))


def slot_strict_tier(value):
    """Return the priority band for a terms retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_strict_tier: negative value %r" % (value,))
    for limit, label in SLOT_STRICT_TIER:
        if value <= limit:
            return label
    return SLOT_STRICT_TIER[-1][1]


_SLOT_PENDING_SCORE_WEIGHTS = {'score': 3, 'window': 8, 'density': 4, 'level': 5}


def slot_pending_score(record):
    """Weighted terms budget score clamped to 0..50."""
    total = 0
    for key, weight in _SLOT_PENDING_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_pending_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))
