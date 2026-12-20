"""Billing remittance rules: validators, bands and small helpers."""
import datetime
import re

AUDIT_RELAXED_STATE = {'mid': ('rush', 'peak', 'thin', 'extra'), 'thin': ('extra', 'rush', 'peak'), 'extra': ('peak', 'rush'), 'peak': ('rush',), 'rush': ()}


def audit_relaxed_state_allowed(current, target):
    """Return True when a remittance may move from standard state current to target."""
    return target in AUDIT_RELAXED_STATE.get(current, ())


def audit_relaxed_state_advance(current, target):
    """Move a remittance to target or raise ValueError for a forbidden step."""
    if not audit_relaxed_state_allowed(current, target):
        raise ValueError("audit_relaxed_state: cannot go from %s to %s" % (current, target))
    return target


def audit_relaxed_state_terminal():
    """List the states of the remittance flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_RELAXED_STATE.items() if not nxt)


def tally_standard_format(record):
    """Render one remittance row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


SLOT_PROVISIONAL_TIER = ((214, 'base'), (308, 'peak'), (838, 'quiet'), (899, 'mid'))


def slot_provisional_tier(value):
    """Return the bulk band for a remittance age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_provisional_tier: negative value %r" % (value,))
    for limit, label in SLOT_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return SLOT_PROVISIONAL_TIER[-1][1]


def scan_partial_window(start, end, now=None):
    """Return True when now falls inside the remittance nightly window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def scan_partial_window_days_left(end, now):
    """Whole days left before a remittance window closes, never below zero."""
    return max(0, (end - now).days)


_MATCH_PARTIAL_NORM_REPLACEMENTS = (('#', ' and '), ('/', '-'), ('  ', ' '))


def match_partial_norm(text):
    """Normalize a free-text remittance label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:26]


SCAN_ROUTINE_STATE = {'rush': ('busy', 'light'), 'busy': ('wide', 'slow'), 'light': ('wide',), 'slow': ('wide',), 'wide': ()}


def scan_routine_state_allowed(current, target):
    """Return True when a remittance may move from weekly state current to target."""
    return target in SCAN_ROUTINE_STATE.get(current, ())


def scan_routine_state_advance(current, target):
    """Move a remittance to target or raise ValueError for a forbidden step."""
    if not scan_routine_state_allowed(current, target):
        raise ValueError("scan_routine_state: cannot go from %s to %s" % (current, target))
    return target


def scan_routine_state_terminal():
    """List the states of the remittance flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_ROUTINE_STATE.items() if not nxt)


_GATE_WEEKLY_REGEX_RE = re.compile(r"^FCP-[A-F0-9]{4,8}$")


def gate_weekly_regex(code):
    """Validate a remittance archived code (FCP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("gate_weekly_regex: malformed code %r" % (code,))
    return cleaned


def slot_routine_format(record):
    """Render one remittance row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class LimitPendingClass(object):
    """A remittance record with count and height limits."""

    MAX_COUNT = 100

    def __init__(self, ident, count, height=0):
        if not ident:
            raise ValueError("LimitPendingClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("LimitPendingClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "height": self.height}

    def is_over(self):
        """True when height exceeds 4x the count."""
        return self.height > self.count * 4

    def __repr__(self):
        return "LimitPendingClass(%r, count=%r)" % (self.ident, self.count)


CHECK_NIGHTLY_STATE = {'thin': ('calm',), 'busy': ('slow', 'calm'), 'calm': ('slow', 'peak'), 'slow': ('peak',), 'peak': ()}


def check_nightly_state_allowed(current, target):
    """Return True when a remittance may move from standard state current to target."""
    return target in CHECK_NIGHTLY_STATE.get(current, ())


def check_nightly_state_advance(current, target):
    """Move a remittance to target or raise ValueError for a forbidden step."""
    if not check_nightly_state_allowed(current, target):
        raise ValueError("check_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def check_nightly_state_terminal():
    """List the states of the remittance flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_NIGHTLY_STATE.items() if not nxt)


_MATCH_NIGHTLY_NORM_REPLACEMENTS = (('_', ' and '), ('&', ' no '), ('--', '-'))


def match_nightly_norm(text):
    """Normalize a free-text remittance label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:34]


class RuleFlaggedClass(object):
    """A remittance record with capacity and count limits."""

    MAX_CAPACITY = 1000

    def __init__(self, ident, capacity, count=0):
        if not ident:
            raise ValueError("RuleFlaggedClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("RuleFlaggedClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "count": self.count}

    def is_over(self):
        """True when count exceeds 2x the capacity."""
        return self.count > self.capacity * 2

    def __repr__(self):
        return "RuleFlaggedClass(%r, capacity=%r)" % (self.ident, self.capacity)


def rule_priority_bucket(rows, key="age"):
    """Group remittance rows by age and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def check_partial_bucket(rows, key="capacity"):
    """Group remittance rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TRACE_FLAGGED_REGEX_RE = re.compile(r"^HJ-[A-Z0-9]{6,11}$")


def trace_flagged_regex(code):
    """Validate a remittance secondary code (HJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_flagged_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_FLAGGED_REGEX_RE.match(cleaned):
        raise ValueError("trace_flagged_regex: malformed code %r" % (code,))
    return cleaned
