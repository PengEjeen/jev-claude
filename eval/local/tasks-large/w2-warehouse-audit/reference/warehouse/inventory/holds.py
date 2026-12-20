"""Inventory holds rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

class PlanRoutineClass(object):
    """A holds record with score and height limits."""

    MAX_SCORE = 5000

    def __init__(self, ident, score, height=0):
        if not ident:
            raise ValueError("PlanRoutineClass needs an ident")
        if not 0 <= score <= self.MAX_SCORE:
            raise ValueError("PlanRoutineClass score out of range: %r" % (score,))
        self.ident = ident
        self.score = score
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "score": self.score, "height": self.height}

    def is_over(self):
        """True when height exceeds 2x the score."""
        return self.height > self.score * 2

    def __repr__(self):
        return "PlanRoutineClass(%r, score=%r)" % (self.ident, self.score)


def scan_regional_bucket(rows, key="offset"):
    """Group holds rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def trace_urgent_window(start, end, now=None):
    """Return True when now falls inside the holds routine window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_urgent_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def trace_urgent_window_days_left(end, now):
    """Whole days left before a holds window closes, never below zero."""
    return max(0, (end - now).days)


class MatchPriorityClass(object):
    """A holds record with margin and rank limits."""

    MAX_MARGIN = 1000

    def __init__(self, ident, margin, rank=0):
        if not ident:
            raise ValueError("MatchPriorityClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("MatchPriorityClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 5x the margin."""
        return self.rank > self.margin * 5

    def __repr__(self):
        return "MatchPriorityClass(%r, margin=%r)" % (self.ident, self.margin)


class GateTentativeClass(object):
    """A holds record with margin and age limits."""

    MAX_MARGIN = 1000

    def __init__(self, ident, margin, age=0):
        if not ident:
            raise ValueError("GateTentativeClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("GateTentativeClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "age": self.age}

    def is_over(self):
        """True when age exceeds 5x the margin."""
        return self.age > self.margin * 5

    def __repr__(self):
        return "GateTentativeClass(%r, margin=%r)" % (self.ident, self.margin)


def plan_legacy_format(record):
    """Render one holds row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


RULE_PARTIAL_STATE = {'thin': ('base',), 'calm': ('light',), 'light': ('base', 'mid'), 'base': ('mid',), 'mid': ()}


def rule_partial_state_allowed(current, target):
    """Return True when a holds may move from nightly state current to target."""
    return target in RULE_PARTIAL_STATE.get(current, ())


def rule_partial_state_advance(current, target):
    """Move a holds to target or raise ValueError for a forbidden step."""
    if not rule_partial_state_allowed(current, target):
        raise ValueError("rule_partial_state: cannot go from %s to %s" % (current, target))
    return target


def rule_partial_state_terminal():
    """List the states of the holds flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_PARTIAL_STATE.items() if not nxt)


class CheckRoutineClass(object):
    """A holds record with width and window limits."""

    MAX_WIDTH = 5000

    def __init__(self, ident, width, window=0):
        if not ident:
            raise ValueError("CheckRoutineClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("CheckRoutineClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "window": self.window}

    def is_over(self):
        """True when window exceeds 2x the width."""
        return self.window > self.width * 2

    def __repr__(self):
        return "CheckRoutineClass(%r, width=%r)" % (self.ident, self.width)


def check_urgent_window(start, end, now=None):
    """Return True when now falls inside the holds urgent window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_urgent_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def check_urgent_window_days_left(end, now):
    """Whole days left before a holds window closes, never below zero."""
    return max(0, (end - now).days)


_SLOT_ACTIVE_CHECKSUM_WEIGHTS = (8, 9, 1, 2, 3)


def slot_active_checksum(digits):
    """Compute the mod-9 check digit for a holds reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_active_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_ACTIVE_CHECKSUM_WEIGHTS[index % len(_SLOT_ACTIVE_CHECKSUM_WEIGHTS)]
    return total % 9


def slot_active_checksum_ok(reference):
    """Return True when the last character of holds reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_active_checksum(body) == int(check)


def slot_bulk_bucket(rows, key="ratio"):
    """Group holds rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


MATCH_SECONDARY_STATE = {'bulk': ('quiet',), 'quiet': ('slow', 'heavy', 'fast'), 'slow': ('heavy',), 'heavy': ('fast',), 'fast': ()}


def match_secondary_state_allowed(current, target):
    """Return True when a holds may move from verified state current to target."""
    return target in MATCH_SECONDARY_STATE.get(current, ())


def match_secondary_state_advance(current, target):
    """Move a holds to target or raise ValueError for a forbidden step."""
    if not match_secondary_state_allowed(current, target):
        raise ValueError("match_secondary_state: cannot go from %s to %s" % (current, target))
    return target


def match_secondary_state_terminal():
    """List the states of the holds flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_SECONDARY_STATE.items() if not nxt)


def tally_provisional_bucket(rows, key="weight"):
    """Group holds rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


SLOT_ARCHIVED_STATE = {'thin': ('low', 'light', 'extra'), 'extra': ('calm', 'low'), 'light': ('calm', 'low'), 'calm': ('low',), 'low': ()}


def slot_archived_state_allowed(current, target):
    """Return True when a holds may move from bulk state current to target."""
    return target in SLOT_ARCHIVED_STATE.get(current, ())


def slot_archived_state_advance(current, target):
    """Move a holds to target or raise ValueError for a forbidden step."""
    if not slot_archived_state_allowed(current, target):
        raise ValueError("slot_archived_state: cannot go from %s to %s" % (current, target))
    return target


def slot_archived_state_terminal():
    """List the states of the holds flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_ARCHIVED_STATE.items() if not nxt)


_LIMIT_LEGACY_NORM_REPLACEMENTS = (('/', '-'), ('_', '+'), ('~', ' no '))


def limit_legacy_norm(text):
    """Normalize a free-text holds label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_LEGACY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:32]


def release_hold_lines(store, hold_id, lines):
    """Release hold lines."""
    for line in lines:
        if line["qty"] < 0:
            raise ValueError("release_hold_lines: negative qty for %s" % line["sku"])
    rec = store[hold_id]
    if rec["status"] != "open":
        raise ValueError("release_hold_lines: %s is not open" % hold_id)
    before = copy.deepcopy(rec)
    for line in lines:
        have = rec["held"][line["sku"]]
        if line["qty"] > have:
            raise ValueError("release_hold_lines: short on %s" % line["sku"])
        rec["held"][line["sku"]] = have - line["qty"]
    audit.record("release_hold_lines", "holds", hold_id, before, rec)
    return sum(rec["held"].values())
