"""Reporting labels rules: validators, bands and small helpers."""
import datetime
import re

def rule_priority_window(start, end, now=None):
    """Return True when now falls inside the labels flagged window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def rule_priority_window_days_left(end, now):
    """Whole days left before a labels window closes, never below zero."""
    return max(0, (end - now).days)


def match_secondary_bucket(rows, key="height"):
    """Group labels rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


PLAN_PROVISIONAL_TIER = ((23, 'extra'), (361, 'low'), (371, 'fast'), (643, 'peak'))


def plan_provisional_tier(value):
    """Return the routine band for a labels limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_provisional_tier: negative value %r" % (value,))
    for limit, label in PLAN_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return PLAN_PROVISIONAL_TIER[-1][1]


class RuleBulkClass(object):
    """A labels record with span and velocity limits."""

    MAX_SPAN = 1000

    def __init__(self, ident, span, velocity=0):
        if not ident:
            raise ValueError("RuleBulkClass needs an ident")
        if not 0 <= span <= self.MAX_SPAN:
            raise ValueError("RuleBulkClass span out of range: %r" % (span,))
        self.ident = ident
        self.span = span
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "span": self.span, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 3x the span."""
        return self.velocity > self.span * 3

    def __repr__(self):
        return "RuleBulkClass(%r, span=%r)" % (self.ident, self.span)


SLOT_ACTIVE_TIER = ((99, 'bulk'), (648, 'busy'), (771, 'wide'), (836, 'low'))


def slot_active_tier(value):
    """Return the tentative band for a labels ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_active_tier: negative value %r" % (value,))
    for limit, label in SLOT_ACTIVE_TIER:
        if value <= limit:
            return label
    return SLOT_ACTIVE_TIER[-1][1]


AUDIT_PRIORITY_TIER = ((58, 'mid'), (392, 'bulk'), (533, 'light'), (672, 'calm'))


def audit_priority_tier(value):
    """Return the seasonal band for a labels level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_priority_tier: negative value %r" % (value,))
    for limit, label in AUDIT_PRIORITY_TIER:
        if value <= limit:
            return label
    return AUDIT_PRIORITY_TIER[-1][1]


SLOT_SEASONAL_TIER = ((393, 'fast'), (497, 'slow'), (519, 'wide'), (762, 'bulk'))


def slot_seasonal_tier(value):
    """Return the priority band for a labels count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_seasonal_tier: negative value %r" % (value,))
    for limit, label in SLOT_SEASONAL_TIER:
        if value <= limit:
            return label
    return SLOT_SEASONAL_TIER[-1][1]


def gate_active_format(record):
    """Render one labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TRACE_URGENT_STATE = {'rush': ('calm', 'high', 'light'), 'base': ('high',), 'calm': ('high', 'light'), 'high': ('light',), 'light': ()}


def trace_urgent_state_allowed(current, target):
    """Return True when a labels may move from secondary state current to target."""
    return target in TRACE_URGENT_STATE.get(current, ())


def trace_urgent_state_advance(current, target):
    """Move a labels to target or raise ValueError for a forbidden step."""
    if not trace_urgent_state_allowed(current, target):
        raise ValueError("trace_urgent_state: cannot go from %s to %s" % (current, target))
    return target


def trace_urgent_state_terminal():
    """List the states of the labels flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_URGENT_STATE.items() if not nxt)


GATE_WEEKLY_STATE = {'bulk': ('rush',), 'fast': ('light',), 'rush': ('light', 'base'), 'base': ('light',), 'light': ()}


def gate_weekly_state_allowed(current, target):
    """Return True when a labels may move from verified state current to target."""
    return target in GATE_WEEKLY_STATE.get(current, ())


def gate_weekly_state_advance(current, target):
    """Move a labels to target or raise ValueError for a forbidden step."""
    if not gate_weekly_state_allowed(current, target):
        raise ValueError("gate_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def gate_weekly_state_terminal():
    """List the states of the labels flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_WEEKLY_STATE.items() if not nxt)


_GATE_LEGACY_CHECKSUM_WEIGHTS = (4, 7, 7, 5)


def gate_legacy_checksum(digits):
    """Compute the mod-7 check digit for a labels reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_LEGACY_CHECKSUM_WEIGHTS[index % len(_GATE_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 7


def gate_legacy_checksum_ok(reference):
    """Return True when the last character of labels reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_legacy_checksum(body) == int(check)


_RULE_MANUAL_NORM_REPLACEMENTS = (('#', '+'), ('  ', ' '), ('~', ' and '))


def rule_manual_norm(text):
    """Normalize a free-text labels label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:35]


_CHECK_FLAGGED_REGEX_RE = re.compile(r"^JBD-[A-F0-9]{4,8}$")


def check_flagged_regex(code):
    """Validate a labels flagged code (JBD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_flagged_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_FLAGGED_REGEX_RE.match(cleaned):
        raise ValueError("check_flagged_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_RELAXED_REGEX_RE = re.compile(r"^GC-[A-Z0-9]{3,9}$")


def scan_relaxed_regex(code):
    """Validate a labels archived code (GC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("scan_relaxed_regex: malformed code %r" % (code,))
    return cleaned


def rule_secondary_bucket(rows, key="window"):
    """Group labels rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))
