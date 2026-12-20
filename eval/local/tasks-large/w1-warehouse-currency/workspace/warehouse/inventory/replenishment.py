"""Inventory replenishment rules: validators, bands and small helpers."""
import datetime
import re

_TRACE_ACTIVE_CHECKSUM_WEIGHTS = (2, 3, 6, 8)


def trace_active_checksum(digits):
    """Compute the mod-7 check digit for a replenishment reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_active_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_ACTIVE_CHECKSUM_WEIGHTS[index % len(_TRACE_ACTIVE_CHECKSUM_WEIGHTS)]
    return total % 7


def trace_active_checksum_ok(reference):
    """Return True when the last character of replenishment reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_active_checksum(body) == int(check)


_RULE_ACTIVE_NORM_REPLACEMENTS = (('&', ' and '), ('  ', '+'), ('~', ' no '))


def rule_active_norm(text):
    """Normalize a free-text replenishment label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_ACTIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:36]


_SCAN_TENTATIVE_REGEX_RE = re.compile(r"^JJF-[A-Z0-9]{3,6}$")


def scan_tentative_regex(code):
    """Validate a replenishment priority code (JJF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_tentative_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_TENTATIVE_REGEX_RE.match(cleaned):
        raise ValueError("scan_tentative_regex: malformed code %r" % (code,))
    return cleaned


ROUTE_URGENT_STATE = {'light': ('busy',), 'busy': ('high',), 'wide': ('high',), 'high': ('thin',), 'thin': ()}


def route_urgent_state_allowed(current, target):
    """Return True when a replenishment may move from partial state current to target."""
    return target in ROUTE_URGENT_STATE.get(current, ())


def route_urgent_state_advance(current, target):
    """Move a replenishment to target or raise ValueError for a forbidden step."""
    if not route_urgent_state_allowed(current, target):
        raise ValueError("route_urgent_state: cannot go from %s to %s" % (current, target))
    return target


def route_urgent_state_terminal():
    """List the states of the replenishment flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_URGENT_STATE.items() if not nxt)


def plan_weekly_bucket(rows, key="volume"):
    """Group replenishment rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


SLOT_LEGACY_STATE = {'bulk': ('wide', 'high'), 'wide': ('calm', 'light'), 'high': ('calm',), 'calm': ('light',), 'light': ()}


def slot_legacy_state_allowed(current, target):
    """Return True when a replenishment may move from flagged state current to target."""
    return target in SLOT_LEGACY_STATE.get(current, ())


def slot_legacy_state_advance(current, target):
    """Move a replenishment to target or raise ValueError for a forbidden step."""
    if not slot_legacy_state_allowed(current, target):
        raise ValueError("slot_legacy_state: cannot go from %s to %s" % (current, target))
    return target


def slot_legacy_state_terminal():
    """List the states of the replenishment flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_LEGACY_STATE.items() if not nxt)


class TraceUrgentClass(object):
    """A replenishment record with volume and count limits."""

    MAX_VOLUME = 1000

    def __init__(self, ident, volume, count=0):
        if not ident:
            raise ValueError("TraceUrgentClass needs an ident")
        if not 0 <= volume <= self.MAX_VOLUME:
            raise ValueError("TraceUrgentClass volume out of range: %r" % (volume,))
        self.ident = ident
        self.volume = volume
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "volume": self.volume, "count": self.count}

    def is_over(self):
        """True when count exceeds 2x the volume."""
        return self.count > self.volume * 2

    def __repr__(self):
        return "TraceUrgentClass(%r, volume=%r)" % (self.ident, self.volume)


_GATE_SECONDARY_SCORE_WEIGHTS = {'count': 7, 'width': 4, 'volume': 9, 'score': 9}


def gate_secondary_score(record):
    """Weighted replenishment density score clamped to 0..999."""
    total = 0
    for key, weight in _GATE_SECONDARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_secondary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_RULE_PRIORITY_SCORE_WEIGHTS = {'window': 9, 'retries': 6, 'level': 8, 'rank': 5}


def rule_priority_score(record):
    """Weighted replenishment ratio score clamped to 0..250."""
    total = 0
    for key, weight in _RULE_PRIORITY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_priority_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_ROUTE_TENTATIVE_SCORE_WEIGHTS = {'capacity': 8, 'count': 9, 'height': 3, 'budget': 8}


def route_tentative_score(record):
    """Weighted replenishment quota score clamped to 0..999."""
    total = 0
    for key, weight in _ROUTE_TENTATIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_tentative_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def check_weekly_window(start, end, now=None):
    """Return True when now falls inside the replenishment pending window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_weekly_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def check_weekly_window_days_left(end, now):
    """Whole days left before a replenishment window closes, never below zero."""
    return max(0, (end - now).days)


class PlanPartialClass(object):
    """A replenishment record with age and level limits."""

    MAX_AGE = 500

    def __init__(self, ident, age, level=0):
        if not ident:
            raise ValueError("PlanPartialClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("PlanPartialClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "level": self.level}

    def is_over(self):
        """True when level exceeds 5x the age."""
        return self.level > self.age * 5

    def __repr__(self):
        return "PlanPartialClass(%r, age=%r)" % (self.ident, self.age)


_CHECK_PRIORITY_REGEX_RE = re.compile(r"^LR-[A-Z]{5,7}$")


def check_priority_regex(code):
    """Validate a replenishment active code (LR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_priority_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_PRIORITY_REGEX_RE.match(cleaned):
        raise ValueError("check_priority_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_BULK_REGEX_RE = re.compile(r"^SML-[A-Z0-9]{5,9}$")


def limit_bulk_regex(code):
    """Validate a replenishment secondary code (SML-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_BULK_REGEX_RE.match(cleaned):
        raise ValueError("limit_bulk_regex: malformed code %r" % (code,))
    return cleaned


RULE_URGENT_TIER = ((222, 'calm'), (425, 'quiet'), (515, 'thin'), (612, 'rush'))


def rule_urgent_tier(value):
    """Return the active band for a replenishment margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_urgent_tier: negative value %r" % (value,))
    for limit, label in RULE_URGENT_TIER:
        if value <= limit:
            return label
    return RULE_URGENT_TIER[-1][1]
