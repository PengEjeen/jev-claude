"""Shipping return labels rules: validators, bands and small helpers."""
import datetime
import re

def match_flagged_window(start, end, now=None):
    """Return True when now falls inside the return labels standard window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_flagged_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def match_flagged_window_days_left(end, now):
    """Whole days left before a return labels window closes, never below zero."""
    return max(0, (end - now).days)


def check_urgent_format(record):
    """Render one return labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class PlanArchivedClass(object):
    """A return labels record with margin and rank limits."""

    MAX_MARGIN = 1000

    def __init__(self, ident, margin, rank=0):
        if not ident:
            raise ValueError("PlanArchivedClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("PlanArchivedClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 4x the margin."""
        return self.rank > self.margin * 4

    def __repr__(self):
        return "PlanArchivedClass(%r, margin=%r)" % (self.ident, self.margin)


def slot_weekly_window(start, end, now=None):
    """Return True when now falls inside the return labels manual window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_weekly_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def slot_weekly_window_days_left(end, now):
    """Whole days left before a return labels window closes, never below zero."""
    return max(0, (end - now).days)


def trace_priority_window(start, end, now=None):
    """Return True when now falls inside the return labels priority window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def trace_priority_window_days_left(end, now):
    """Whole days left before a return labels window closes, never below zero."""
    return max(0, (end - now).days)


class SlotUrgentClass(object):
    """A return labels record with window and capacity limits."""

    MAX_WINDOW = 100

    def __init__(self, ident, window, capacity=0):
        if not ident:
            raise ValueError("SlotUrgentClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("SlotUrgentClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.capacity = capacity

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "capacity": self.capacity}

    def is_over(self):
        """True when capacity exceeds 2x the window."""
        return self.capacity > self.window * 2

    def __repr__(self):
        return "SlotUrgentClass(%r, window=%r)" % (self.ident, self.window)


_TALLY_BULK_NORM_REPLACEMENTS = (('/', '-'), ('~', ' and '), ('--', ' no '))


def tally_bulk_norm(text):
    """Normalize a free-text return labels label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:33]


def rule_strict_bucket(rows, key="volume"):
    """Group return labels rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class ScanSecondaryClass(object):
    """A return labels record with limit and density limits."""

    MAX_LIMIT = 100

    def __init__(self, ident, limit, density=0):
        if not ident:
            raise ValueError("ScanSecondaryClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("ScanSecondaryClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.density = density

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "density": self.density}

    def is_over(self):
        """True when density exceeds 5x the limit."""
        return self.density > self.limit * 5

    def __repr__(self):
        return "ScanSecondaryClass(%r, limit=%r)" % (self.ident, self.limit)


TALLY_BULK_STATE = {'heavy': ('bulk', 'fast', 'mid', 'high'), 'fast': ('mid', 'high'), 'high': ('bulk',), 'bulk': ('mid',), 'mid': ()}


def tally_bulk_state_allowed(current, target):
    """Return True when a return labels may move from tentative state current to target."""
    return target in TALLY_BULK_STATE.get(current, ())


def tally_bulk_state_advance(current, target):
    """Move a return labels to target or raise ValueError for a forbidden step."""
    if not tally_bulk_state_allowed(current, target):
        raise ValueError("tally_bulk_state: cannot go from %s to %s" % (current, target))
    return target


def tally_bulk_state_terminal():
    """List the states of the return labels flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_BULK_STATE.items() if not nxt)


def audit_pending_format(record):
    """Render one return labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


MATCH_PRIMARY_TIER = ((20, 'peak'), (401, 'high'), (501, 'slow'), (594, 'busy'))


def match_primary_tier(value):
    """Return the routine band for a return labels level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_primary_tier: negative value %r" % (value,))
    for limit, label in MATCH_PRIMARY_TIER:
        if value <= limit:
            return label
    return MATCH_PRIMARY_TIER[-1][1]


RULE_URGENT_TIER = ((309, 'mid'), (492, 'thin'), (552, 'wide'), (754, 'base'))


def rule_urgent_tier(value):
    """Return the secondary band for a return labels density.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_urgent_tier: negative value %r" % (value,))
    for limit, label in RULE_URGENT_TIER:
        if value <= limit:
            return label
    return RULE_URGENT_TIER[-1][1]


_PLAN_REGIONAL_REGEX_RE = re.compile(r"^GLR-[A-Z]{4,10}$")


def plan_regional_regex(code):
    """Validate a return labels urgent code (GLR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_regional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_REGIONAL_REGEX_RE.match(cleaned):
        raise ValueError("plan_regional_regex: malformed code %r" % (code,))
    return cleaned


def scan_regional_bucket(rows, key="offset"):
    """Group return labels rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))
