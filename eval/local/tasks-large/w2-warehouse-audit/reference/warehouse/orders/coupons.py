"""Orders coupons rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_SLOT_URGENT_SCORE_WEIGHTS = {'window': 2, 'count': 9, 'score': 9, 'density': 6}


def slot_urgent_score(record):
    """Weighted coupons height score clamped to 0..999."""
    total = 0
    for key, weight in _SLOT_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_MATCH_TENTATIVE_NORM_REPLACEMENTS = (('--', '+'), ('~', ' and '), ('_', ' no '))


def match_tentative_norm(text):
    """Normalize a free-text coupons label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_TENTATIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:25]


_RULE_STANDARD_NORM_REPLACEMENTS = (('&', ' no '), ('  ', ' and '), ('_', ' '))


def rule_standard_norm(text):
    """Normalize a free-text coupons label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_STANDARD_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:37]


GATE_ACTIVE_STATE = {'rush': ('extra', 'peak', 'slow'), 'peak': ('extra', 'slow', 'mid'), 'mid': ('extra',), 'slow': ('extra',), 'extra': ()}


def gate_active_state_allowed(current, target):
    """Return True when a coupons may move from partial state current to target."""
    return target in GATE_ACTIVE_STATE.get(current, ())


def gate_active_state_advance(current, target):
    """Move a coupons to target or raise ValueError for a forbidden step."""
    if not gate_active_state_allowed(current, target):
        raise ValueError("gate_active_state: cannot go from %s to %s" % (current, target))
    return target


def gate_active_state_terminal():
    """List the states of the coupons flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_ACTIVE_STATE.items() if not nxt)


def slot_primary_bucket(rows, key="span"):
    """Group coupons rows by span and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def audit_standard_window(start, end, now=None):
    """Return True when now falls inside the coupons archived window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def audit_standard_window_days_left(end, now):
    """Whole days left before a coupons window closes, never below zero."""
    return max(0, (end - now).days)


class ScanPriorityClass(object):
    """A coupons record with density and weight limits."""

    MAX_DENSITY = 5000

    def __init__(self, ident, density, weight=0):
        if not ident:
            raise ValueError("ScanPriorityClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("ScanPriorityClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.weight = weight

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "weight": self.weight}

    def is_over(self):
        """True when weight exceeds 4x the density."""
        return self.weight > self.density * 4

    def __repr__(self):
        return "ScanPriorityClass(%r, density=%r)" % (self.ident, self.density)


def scan_bulk_format(record):
    """Render one coupons row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


LIMIT_ACTIVE_TIER = ((30, 'calm'), (523, 'mid'), (849, 'busy'), (891, 'quiet'))


def limit_active_tier(value):
    """Return the primary band for a coupons retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_active_tier: negative value %r" % (value,))
    for limit, label in LIMIT_ACTIVE_TIER:
        if value <= limit:
            return label
    return LIMIT_ACTIVE_TIER[-1][1]


def limit_priority_window(start, end, now=None):
    """Return True when now falls inside the coupons primary window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def limit_priority_window_days_left(end, now):
    """Whole days left before a coupons window closes, never below zero."""
    return max(0, (end - now).days)


def route_regional_format(record):
    """Render one coupons row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_LIMIT_ARCHIVED_SCORE_WEIGHTS = {'window': 7, 'offset': 5, 'weight': 2, 'capacity': 7}


def limit_archived_score(record):
    """Weighted coupons rank score clamped to 0..250."""
    total = 0
    for key, weight in _LIMIT_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def plan_tentative_format(record):
    """Render one coupons row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_GATE_PRIMARY_CHECKSUM_WEIGHTS = (4, 2, 5, 1)


def gate_primary_checksum(digits):
    """Compute the mod-9 check digit for a coupons reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_PRIMARY_CHECKSUM_WEIGHTS[index % len(_GATE_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 9


def gate_primary_checksum_ok(reference):
    """Return True when the last character of coupons reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_primary_checksum(body) == int(check)


GATE_ARCHIVED_STATE = {'quiet': ('mid', 'extra'), 'busy': ('extra', 'rush', 'mid'), 'mid': ('extra', 'rush'), 'extra': ('rush',), 'rush': ()}


def gate_archived_state_allowed(current, target):
    """Return True when a coupons may move from legacy state current to target."""
    return target in GATE_ARCHIVED_STATE.get(current, ())


def gate_archived_state_advance(current, target):
    """Move a coupons to target or raise ValueError for a forbidden step."""
    if not gate_archived_state_allowed(current, target):
        raise ValueError("gate_archived_state: cannot go from %s to %s" % (current, target))
    return target


def gate_archived_state_terminal():
    """List the states of the coupons flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_ARCHIVED_STATE.items() if not nxt)


def redeem_coupon(store, coupon_id, uses):
    """Redeem coupon."""
    if uses < 0:
        raise ValueError("redeem_coupon: negative uses")
    rec = store.get(coupon_id)
    if rec is None or rec["status"] != "open":
        return False
    if uses > rec["uses_left"]:
        return False
    before = copy.deepcopy(rec)
    rec["uses_left"] -= uses
    audit.record("redeem_coupon", "coupons", coupon_id, before, rec)
    return True


def describe_coupon(rec):
    """One display line for a record."""
    return "%-8s %6d %s" % (rec["status"], rec["on_hand"], "*" if rec.get("reserved") else "-")
