"""Billing credit notes rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

PLAN_PARTIAL_STATE = {'heavy': ('light', 'busy'), 'fast': ('light', 'high'), 'high': ('busy',), 'busy': ('light',), 'light': ()}


def plan_partial_state_allowed(current, target):
    """Return True when a credit notes may move from pending state current to target."""
    return target in PLAN_PARTIAL_STATE.get(current, ())


def plan_partial_state_advance(current, target):
    """Move a credit notes to target or raise ValueError for a forbidden step."""
    if not plan_partial_state_allowed(current, target):
        raise ValueError("plan_partial_state: cannot go from %s to %s" % (current, target))
    return target


def plan_partial_state_terminal():
    """List the states of the credit notes flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_PARTIAL_STATE.items() if not nxt)


_RULE_ROUTINE_NORM_REPLACEMENTS = (('#', ' '), ('--', ' and '), ('/', '+'))


def rule_routine_norm(text):
    """Normalize a free-text credit notes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_ROUTINE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:43]


def match_urgent_window(start, end, now=None):
    """Return True when now falls inside the credit notes urgent window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_urgent_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def match_urgent_window_days_left(end, now):
    """Whole days left before a credit notes window closes, never below zero."""
    return max(0, (end - now).days)


def limit_routine_bucket(rows, key="budget"):
    """Group credit notes rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def check_archived_window(start, end, now=None):
    """Return True when now falls inside the credit notes seasonal window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def check_archived_window_days_left(end, now):
    """Whole days left before a credit notes window closes, never below zero."""
    return max(0, (end - now).days)


def trace_provisional_format(record):
    """Render one credit notes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


MATCH_ARCHIVED_STATE = {'fast': ('rush', 'light', 'high'), 'heavy': ('light', 'high', 'rush'), 'high': ('light',), 'light': ('rush',), 'rush': ()}


def match_archived_state_allowed(current, target):
    """Return True when a credit notes may move from flagged state current to target."""
    return target in MATCH_ARCHIVED_STATE.get(current, ())


def match_archived_state_advance(current, target):
    """Move a credit notes to target or raise ValueError for a forbidden step."""
    if not match_archived_state_allowed(current, target):
        raise ValueError("match_archived_state: cannot go from %s to %s" % (current, target))
    return target


def match_archived_state_terminal():
    """List the states of the credit notes flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_ARCHIVED_STATE.items() if not nxt)


class GateRoutineClass(object):
    """A credit notes record with quantity and height limits."""

    MAX_QUANTITY = 500

    def __init__(self, ident, quantity, height=0):
        if not ident:
            raise ValueError("GateRoutineClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("GateRoutineClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "height": self.height}

    def is_over(self):
        """True when height exceeds 4x the quantity."""
        return self.height > self.quantity * 4

    def __repr__(self):
        return "GateRoutineClass(%r, quantity=%r)" % (self.ident, self.quantity)


_ROUTE_URGENT_SCORE_WEIGHTS = {'weight': 7, 'rank': 7, 'span': 7, 'capacity': 2}


def route_urgent_score(record):
    """Weighted credit notes weight score clamped to 0..250."""
    total = 0
    for key, weight in _ROUTE_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def check_active_format(record):
    """Render one credit notes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def plan_manual_format(record):
    """Render one credit notes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_RULE_REGIONAL_PARSE_KEYS = ('velocity', 'count', 'margin', 'weight')


def rule_regional_parse(text):
    """Parse 'key=value;key=value' credit notes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_REGIONAL_PARSE_KEYS:
            raise ValueError("rule_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


AUDIT_MANUAL_TIER = ((272, 'low'), (377, 'calm'), (554, 'slow'), (686, 'extra'))


def audit_manual_tier(value):
    """Return the relaxed band for a credit notes limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_manual_tier: negative value %r" % (value,))
    for limit, label in AUDIT_MANUAL_TIER:
        if value <= limit:
            return label
    return AUDIT_MANUAL_TIER[-1][1]


def slot_manual_format(record):
    """Render one credit notes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_FLAGGED_SCORE_WEIGHTS = {'budget': 8, 'volume': 8, 'age': 3, 'margin': 8}


def tally_flagged_score(record):
    """Weighted credit notes offset score clamped to 0..50."""
    total = 0
    for key, weight in _TALLY_FLAGGED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_flagged_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_ISSUE_CREDIT_NOTE = {}


def issue_credit_note(note_id, amount_cents):
    """Issue credit note."""
    if amount_cents < 0:
        raise ValueError("issue_credit_note: negative amount_cents")
    rec = _ISSUE_CREDIT_NOTE[note_id]
    before = copy.deepcopy(rec)
    rec["credit_cents"] += amount_cents
    audit.record("issue_credit_note", "credit_notes", note_id, before, rec)
    return rec["credit_cents"]
