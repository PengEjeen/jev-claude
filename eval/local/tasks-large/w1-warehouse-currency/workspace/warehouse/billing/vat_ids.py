"""Billing vat ids rules: validators, bands and small helpers."""
import datetime
import re

def tally_priority_window(start, end, now=None):
    """Return True when now falls inside the vat ids seasonal window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def tally_priority_window_days_left(end, now):
    """Whole days left before a vat ids window closes, never below zero."""
    return max(0, (end - now).days)


_RULE_RELAXED_NORM_REPLACEMENTS = (('#', ' and '), ('  ', ' no '), ('--', '+'))


def rule_relaxed_norm(text):
    """Normalize a free-text vat ids label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:38]


_MATCH_NIGHTLY_NORM_REPLACEMENTS = (('/', '+'), ('&', ' and '), ('--', ' '))


def match_nightly_norm(text):
    """Normalize a free-text vat ids label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:60]


def check_pending_format(record):
    """Render one vat ids row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_NIGHTLY_REGEX_RE = re.compile(r"^HSA-[A-Z]{3,5}$")


def tally_nightly_regex(code):
    """Validate a vat ids strict code (HSA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("tally_nightly_regex: malformed code %r" % (code,))
    return cleaned


_PLAN_ROUTINE_SCORE_WEIGHTS = {'capacity': 9, 'limit': 6, 'retries': 4, 'velocity': 6}


def plan_routine_score(record):
    """Weighted vat ids ratio score clamped to 0..250."""
    total = 0
    for key, weight in _PLAN_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_AUDIT_RELAXED_CHECKSUM_WEIGHTS = (2, 3, 3, 7, 6)


def audit_relaxed_checksum(digits):
    """Compute the mod-9 check digit for a vat ids reference."""
    if not digits or not digits.isdigit():
        raise ValueError("audit_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _AUDIT_RELAXED_CHECKSUM_WEIGHTS[index % len(_AUDIT_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 9


def audit_relaxed_checksum_ok(reference):
    """Return True when the last character of vat ids reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and audit_relaxed_checksum(body) == int(check)


_GATE_PROVISIONAL_REGEX_RE = re.compile(r"^NT-[A-Z0-9]{6,11}$")


def gate_provisional_regex(code):
    """Validate a vat ids tentative code (NT-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("gate_provisional_regex: malformed code %r" % (code,))
    return cleaned


def tally_partial_window(start, end, now=None):
    """Return True when now falls inside the vat ids verified window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def tally_partial_window_days_left(end, now):
    """Whole days left before a vat ids window closes, never below zero."""
    return max(0, (end - now).days)


class TraceWeeklyClass(object):
    """A vat ids record with age and rank limits."""

    MAX_AGE = 100

    def __init__(self, ident, age, rank=0):
        if not ident:
            raise ValueError("TraceWeeklyClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("TraceWeeklyClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 3x the age."""
        return self.rank > self.age * 3

    def __repr__(self):
        return "TraceWeeklyClass(%r, age=%r)" % (self.ident, self.age)


_PLAN_PRIORITY_SCORE_WEIGHTS = {'weight': 9, 'height': 9, 'density': 7, 'score': 4}


def plan_priority_score(record):
    """Weighted vat ids budget score clamped to 0..250."""
    total = 0
    for key, weight in _PLAN_PRIORITY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_priority_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_PLAN_LEGACY_SCORE_WEIGHTS = {'limit': 1, 'volume': 9, 'weight': 6, 'quota': 5}


def plan_legacy_score(record):
    """Weighted vat ids capacity score clamped to 0..50."""
    total = 0
    for key, weight in _PLAN_LEGACY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_legacy_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_GATE_PARTIAL_SCORE_WEIGHTS = {'offset': 3, 'weight': 5, 'window': 7, 'density': 9}


def gate_partial_score(record):
    """Weighted vat ids margin score clamped to 0..250."""
    total = 0
    for key, weight in _GATE_PARTIAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_partial_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


TALLY_SEASONAL_STATE = {'fast': ('busy', 'high'), 'wide': ('busy', 'high', 'light'), 'busy': ('light', 'high'), 'light': ('high',), 'high': ()}


def tally_seasonal_state_allowed(current, target):
    """Return True when a vat ids may move from bulk state current to target."""
    return target in TALLY_SEASONAL_STATE.get(current, ())


def tally_seasonal_state_advance(current, target):
    """Move a vat ids to target or raise ValueError for a forbidden step."""
    if not tally_seasonal_state_allowed(current, target):
        raise ValueError("tally_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def tally_seasonal_state_terminal():
    """List the states of the vat ids flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_SEASONAL_STATE.items() if not nxt)


def match_legacy_format(record):
    """Render one vat ids row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")
