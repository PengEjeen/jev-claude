"""Returns receiving dock rules: validators, bands and small helpers."""
import datetime
import re

PLAN_URGENT_TIER = ((229, 'thin'), (311, 'bulk'), (415, 'light'), (575, 'fast'))


def plan_urgent_tier(value):
    """Return the relaxed band for a receiving dock span.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_urgent_tier: negative value %r" % (value,))
    for limit, label in PLAN_URGENT_TIER:
        if value <= limit:
            return label
    return PLAN_URGENT_TIER[-1][1]


_RULE_BULK_SCORE_WEIGHTS = {'budget': 7, 'retries': 4, 'width': 1, 'velocity': 1}


def rule_bulk_score(record):
    """Weighted receiving dock rank score clamped to 0..100."""
    total = 0
    for key, weight in _RULE_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_TALLY_ARCHIVED_PARSE_KEYS = ('offset', 'quota', 'quantity', 'ratio')


def tally_archived_parse(text):
    """Parse 'key=value;key=value' receiving dock settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_ARCHIVED_PARSE_KEYS:
            raise ValueError("tally_archived_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


LIMIT_NIGHTLY_STATE = {'slow': ('calm',), 'extra': ('base', 'calm'), 'base': ('calm', 'busy'), 'busy': ('calm',), 'calm': ()}


def limit_nightly_state_allowed(current, target):
    """Return True when a receiving dock may move from relaxed state current to target."""
    return target in LIMIT_NIGHTLY_STATE.get(current, ())


def limit_nightly_state_advance(current, target):
    """Move a receiving dock to target or raise ValueError for a forbidden step."""
    if not limit_nightly_state_allowed(current, target):
        raise ValueError("limit_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def limit_nightly_state_terminal():
    """List the states of the receiving dock flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_NIGHTLY_STATE.items() if not nxt)


class SlotFlaggedClass(object):
    """A receiving dock record with age and quota limits."""

    MAX_AGE = 1000

    def __init__(self, ident, age, quota=0):
        if not ident:
            raise ValueError("SlotFlaggedClass needs an ident")
        if not 0 <= age <= self.MAX_AGE:
            raise ValueError("SlotFlaggedClass age out of range: %r" % (age,))
        self.ident = ident
        self.age = age
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "age": self.age, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 2x the age."""
        return self.quota > self.age * 2

    def __repr__(self):
        return "SlotFlaggedClass(%r, age=%r)" % (self.ident, self.age)


def plan_active_window(start, end, now=None):
    """Return True when now falls inside the receiving dock urgent window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_active_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def plan_active_window_days_left(end, now):
    """Whole days left before a receiving dock window closes, never below zero."""
    return max(0, (end - now).days)


_SCAN_NIGHTLY_PARSE_KEYS = ('depth', 'weight', 'budget', 'quantity')


def scan_nightly_parse(text):
    """Parse 'key=value;key=value' receiving dock settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_NIGHTLY_PARSE_KEYS:
            raise ValueError("scan_nightly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


CHECK_STRICT_STATE = {'calm': ('base', 'bulk', 'wide', 'quiet'), 'wide': ('base',), 'bulk': ('quiet',), 'quiet': ('base',), 'base': ()}


def check_strict_state_allowed(current, target):
    """Return True when a receiving dock may move from archived state current to target."""
    return target in CHECK_STRICT_STATE.get(current, ())


def check_strict_state_advance(current, target):
    """Move a receiving dock to target or raise ValueError for a forbidden step."""
    if not check_strict_state_allowed(current, target):
        raise ValueError("check_strict_state: cannot go from %s to %s" % (current, target))
    return target


def check_strict_state_terminal():
    """List the states of the receiving dock flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_STRICT_STATE.items() if not nxt)


_TALLY_LEGACY_PARSE_KEYS = ('density', 'offset', 'height', 'capacity')


def tally_legacy_parse(text):
    """Parse 'key=value;key=value' receiving dock settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_LEGACY_PARSE_KEYS:
            raise ValueError("tally_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


TRACE_PENDING_TIER = ((377, 'fast'), (398, 'busy'), (557, 'slow'), (889, 'thin'))


def trace_pending_tier(value):
    """Return the tentative band for a receiving dock width.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_pending_tier: negative value %r" % (value,))
    for limit, label in TRACE_PENDING_TIER:
        if value <= limit:
            return label
    return TRACE_PENDING_TIER[-1][1]


def check_manual_bucket(rows, key="density"):
    """Group receiving dock rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def match_manual_bucket(rows, key="velocity"):
    """Group receiving dock rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_verified_bucket(rows, key="retries"):
    """Group receiving dock rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def plan_legacy_format(record):
    """Render one receiving dock row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TRACE_WEEKLY_REGEX_RE = re.compile(r"^AJ-[0-9]{6,9}$")


def trace_weekly_regex(code):
    """Validate a receiving dock active code (AJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("trace_weekly_regex: malformed code %r" % (code,))
    return cleaned
