"""Inventory slotting rules: validators, bands and small helpers."""
import datetime
import re

_GATE_NIGHTLY_REGEX_RE = re.compile(r"^JTT-[A-Z]{6,11}$")


def gate_nightly_regex(code):
    """Validate a slotting primary code (JTT-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("gate_nightly_regex: malformed code %r" % (code,))
    return cleaned


_TRACE_RELAXED_NORM_REPLACEMENTS = (('  ', '-'), ('/', ' '), ('#', ' no '))


def trace_relaxed_norm(text):
    """Normalize a free-text slotting label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:43]


class RouteTentativeClass(object):
    """A slotting record with count and width limits."""

    MAX_COUNT = 5000

    def __init__(self, ident, count, width=0):
        if not ident:
            raise ValueError("RouteTentativeClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("RouteTentativeClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.width = width

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "width": self.width}

    def is_over(self):
        """True when width exceeds 5x the count."""
        return self.width > self.count * 5

    def __repr__(self):
        return "RouteTentativeClass(%r, count=%r)" % (self.ident, self.count)


_SLOT_RELAXED_SCORE_WEIGHTS = {'window': 5, 'count': 5, 'width': 1, 'limit': 2}


def slot_relaxed_score(record):
    """Weighted slotting age score clamped to 0..250."""
    total = 0
    for key, weight in _SLOT_RELAXED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_relaxed_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_TRACE_URGENT_SCORE_WEIGHTS = {'ratio': 8, 'offset': 6, 'velocity': 7, 'quantity': 9}


def trace_urgent_score(record):
    """Weighted slotting offset score clamped to 0..999."""
    total = 0
    for key, weight in _TRACE_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_SCAN_PRIMARY_PARSE_KEYS = ('span', 'score', 'height', 'budget')


def scan_primary_parse(text):
    """Parse 'key=value;key=value' slotting settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_PRIMARY_PARSE_KEYS:
            raise ValueError("scan_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def audit_routine_format(record):
    """Render one slotting row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_WEEKLY_PARSE_KEYS = ('height', 'density', 'volume', 'margin')


def tally_weekly_parse(text):
    """Parse 'key=value;key=value' slotting settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_WEEKLY_PARSE_KEYS:
            raise ValueError("tally_weekly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


RULE_TENTATIVE_STATE = {'low': ('busy', 'light', 'peak'), 'mid': ('busy',), 'busy': ('light', 'peak'), 'peak': ('light',), 'light': ()}


def rule_tentative_state_allowed(current, target):
    """Return True when a slotting may move from partial state current to target."""
    return target in RULE_TENTATIVE_STATE.get(current, ())


def rule_tentative_state_advance(current, target):
    """Move a slotting to target or raise ValueError for a forbidden step."""
    if not rule_tentative_state_allowed(current, target):
        raise ValueError("rule_tentative_state: cannot go from %s to %s" % (current, target))
    return target


def rule_tentative_state_terminal():
    """List the states of the slotting flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_TENTATIVE_STATE.items() if not nxt)


SLOT_FLAGGED_TIER = ((90, 'busy'), (354, 'high'), (678, 'bulk'), (729, 'heavy'))


def slot_flagged_tier(value):
    """Return the relaxed band for a slotting margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_flagged_tier: negative value %r" % (value,))
    for limit, label in SLOT_FLAGGED_TIER:
        if value <= limit:
            return label
    return SLOT_FLAGGED_TIER[-1][1]


_LIMIT_RELAXED_CHECKSUM_WEIGHTS = (4, 1, 2, 8, 2)


def limit_relaxed_checksum(digits):
    """Compute the mod-10 check digit for a slotting reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_RELAXED_CHECKSUM_WEIGHTS[index % len(_LIMIT_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 10


def limit_relaxed_checksum_ok(reference):
    """Return True when the last character of slotting reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_relaxed_checksum(body) == int(check)


def plan_manual_window(start, end, now=None):
    """Return True when now falls inside the slotting standard window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def plan_manual_window_days_left(end, now):
    """Whole days left before a slotting window closes, never below zero."""
    return max(0, (end - now).days)


class CheckWeeklyClass(object):
    """A slotting record with age and window limits."""

    MAX_AGE = 1000

    def __init__(self, ident, age, window=0):
        if not ident:
            raise ValueError("CheckWeeklyClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("CheckWeeklyClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "window": self.window}

    def is_over(self):
        """True when window exceeds 5x the age."""
        return self.window > self.age * 5

    def __repr__(self):
        return "CheckWeeklyClass(%r, age=%r)" % (self.ident, self.age)


_TALLY_SEASONAL_SCORE_WEIGHTS = {'density': 9, 'age': 5, 'quota': 3, 'capacity': 5}


def tally_seasonal_score(record):
    """Weighted slotting quantity score clamped to 0..250."""
    total = 0
    for key, weight in _TALLY_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_CHECK_FLAGGED_SCORE_WEIGHTS = {'age': 7, 'score': 6, 'height': 3, 'count': 4}


def check_flagged_score(record):
    """Weighted slotting weight score clamped to 0..250."""
    total = 0
    for key, weight in _CHECK_FLAGGED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_flagged_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))
