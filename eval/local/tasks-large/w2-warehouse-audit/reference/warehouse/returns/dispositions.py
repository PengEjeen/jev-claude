"""Returns dispositions rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def plan_weekly_window(start, end, now=None):
    """Return True when now falls inside the dispositions active window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_weekly_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def plan_weekly_window_days_left(end, now):
    """Whole days left before a dispositions window closes, never below zero."""
    return max(0, (end - now).days)


TALLY_SECONDARY_TIER = ((200, 'fast'), (425, 'high'), (569, 'low'), (784, 'bulk'))


def tally_secondary_tier(value):
    """Return the secondary band for a dispositions rank.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_secondary_tier: negative value %r" % (value,))
    for limit, label in TALLY_SECONDARY_TIER:
        if value <= limit:
            return label
    return TALLY_SECONDARY_TIER[-1][1]


class CheckNightlyClass(object):
    """A dispositions record with depth and count limits."""

    MAX_DEPTH = 1000

    def __init__(self, ident, depth, count=0):
        if not ident:
            raise ValueError("CheckNightlyClass needs an ident")
        if not 0 <= depth <= self.MAX_DEPTH:
            raise ValueError("CheckNightlyClass depth out of range: %r" % (depth,))
        self.ident = ident
        self.depth = depth
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "depth": self.depth, "count": self.count}

    def is_over(self):
        """True when count exceeds 4x the depth."""
        return self.count > self.depth * 4

    def __repr__(self):
        return "CheckNightlyClass(%r, depth=%r)" % (self.ident, self.depth)


_LIMIT_MANUAL_NORM_REPLACEMENTS = (('~', ' no '), ('  ', '-'), ('_', ' '))


def limit_manual_norm(text):
    """Normalize a free-text dispositions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:37]


AUDIT_PRIMARY_STATE = {'slow': ('base',), 'peak': ('mid', 'rush', 'base'), 'base': ('mid', 'rush'), 'mid': ('rush',), 'rush': ()}


def audit_primary_state_allowed(current, target):
    """Return True when a dispositions may move from routine state current to target."""
    return target in AUDIT_PRIMARY_STATE.get(current, ())


def audit_primary_state_advance(current, target):
    """Move a dispositions to target or raise ValueError for a forbidden step."""
    if not audit_primary_state_allowed(current, target):
        raise ValueError("audit_primary_state: cannot go from %s to %s" % (current, target))
    return target


def audit_primary_state_terminal():
    """List the states of the dispositions flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_PRIMARY_STATE.items() if not nxt)


def plan_seasonal_format(record):
    """Render one dispositions row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_PLAN_PARTIAL_CHECKSUM_WEIGHTS = (7, 2, 6, 7, 7)


def plan_partial_checksum(digits):
    """Compute the mod-7 check digit for a dispositions reference."""
    if not digits or not digits.isdigit():
        raise ValueError("plan_partial_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _PLAN_PARTIAL_CHECKSUM_WEIGHTS[index % len(_PLAN_PARTIAL_CHECKSUM_WEIGHTS)]
    return total % 7


def plan_partial_checksum_ok(reference):
    """Return True when the last character of dispositions reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and plan_partial_checksum(body) == int(check)


def audit_legacy_window(start, end, now=None):
    """Return True when now falls inside the dispositions audited window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_legacy_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def audit_legacy_window_days_left(end, now):
    """Whole days left before a dispositions window closes, never below zero."""
    return max(0, (end - now).days)


def audit_standard_format(record):
    """Render one dispositions row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_LIMIT_NIGHTLY_SCORE_WEIGHTS = {'weight': 9, 'quantity': 4, 'span': 2, 'volume': 3}


def limit_nightly_score(record):
    """Weighted dispositions budget score clamped to 0..50."""
    total = 0
    for key, weight in _LIMIT_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


CHECK_NIGHTLY_TIER = ((283, 'heavy'), (290, 'slow'), (354, 'quiet'), (442, 'thin'))


def check_nightly_tier(value):
    """Return the partial band for a dispositions offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_nightly_tier: negative value %r" % (value,))
    for limit, label in CHECK_NIGHTLY_TIER:
        if value <= limit:
            return label
    return CHECK_NIGHTLY_TIER[-1][1]


TALLY_NIGHTLY_TIER = ((402, 'extra'), (435, 'light'), (496, 'wide'), (820, 'peak'))


def tally_nightly_tier(value):
    """Return the nightly band for a dispositions quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_nightly_tier: negative value %r" % (value,))
    for limit, label in TALLY_NIGHTLY_TIER:
        if value <= limit:
            return label
    return TALLY_NIGHTLY_TIER[-1][1]


_GATE_NIGHTLY_CHECKSUM_WEIGHTS = (9, 5, 7, 2)


def gate_nightly_checksum(digits):
    """Compute the mod-10 check digit for a dispositions reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_GATE_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 10


def gate_nightly_checksum_ok(reference):
    """Return True when the last character of dispositions reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_nightly_checksum(body) == int(check)


class SlotPriorityClass(object):
    """A dispositions record with quota and window limits."""

    MAX_QUOTA = 500

    def __init__(self, ident, quota, window=0):
        if not ident:
            raise ValueError("SlotPriorityClass needs an ident")
        if not 0 <= quota <= self.MAX_QUOTA:
            raise ValueError("SlotPriorityClass quota out of range: %r" % (quota,))
        self.ident = ident
        self.quota = quota
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "quota": self.quota, "window": self.window}

    def is_over(self):
        """True when window exceeds 5x the quota."""
        return self.window > self.quota * 5

    def __repr__(self):
        return "SlotPriorityClass(%r, quota=%r)" % (self.ident, self.quota)


def tally_partial_bucket(rows, key="weight"):
    """Group dispositions rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def _apply_disposition_recv(rec, n):
    rec["disposed"] += n


def _apply_disposition_take(rec, n):
    if n > rec["disposed"]:
        raise ValueError("apply_disposition: only %d left" % rec["disposed"])
    rec["disposed"] -= n


_APPLY_DISPOSITION_HANDLERS = {"recv": _apply_disposition_recv, "take": _apply_disposition_take}


def apply_disposition(store, rma_id, kind, qty):
    """Apply disposition."""
    if qty < 0:
        raise ValueError("apply_disposition: negative qty")
    handler = _APPLY_DISPOSITION_HANDLERS[kind]
    rec = store[rma_id]
    before = copy.deepcopy(rec)
    handler(rec, qty)
    audit.record("apply_disposition", "dispositions", rma_id, before, rec)
    return rec["disposed"]
