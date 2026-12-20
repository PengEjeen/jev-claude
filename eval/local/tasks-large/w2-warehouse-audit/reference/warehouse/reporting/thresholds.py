"""Reporting thresholds rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def plan_nightly_window(start, end, now=None):
    """Return True when now falls inside the thresholds relaxed window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_nightly_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def plan_nightly_window_days_left(end, now):
    """Whole days left before a thresholds window closes, never below zero."""
    return max(0, (end - now).days)


_SCAN_REGIONAL_SCORE_WEIGHTS = {'age': 2, 'limit': 7, 'offset': 4, 'volume': 3}


def scan_regional_score(record):
    """Weighted thresholds width score clamped to 0..50."""
    total = 0
    for key, weight in _SCAN_REGIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_regional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


class TraceTentativeClass(object):
    """A thresholds record with volume and margin limits."""

    MAX_VOLUME = 1000

    def __init__(self, ident, volume, margin=0):
        if not ident:
            raise ValueError("TraceTentativeClass needs an ident")
        if not 0 <= volume <= self.MAX_VOLUME:
            raise ValueError("TraceTentativeClass volume out of range: %r" % (volume,))
        self.ident = ident
        self.volume = volume
        self.margin = margin

    def to_dict(self):
        return {"ident": self.ident, "volume": self.volume, "margin": self.margin}

    def is_over(self):
        """True when margin exceeds 3x the volume."""
        return self.margin > self.volume * 3

    def __repr__(self):
        return "TraceTentativeClass(%r, volume=%r)" % (self.ident, self.volume)


_TALLY_TENTATIVE_CHECKSUM_WEIGHTS = (2, 4, 7, 3, 1, 2)


def tally_tentative_checksum(digits):
    """Compute the mod-7 check digit for a thresholds reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_tentative_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_TENTATIVE_CHECKSUM_WEIGHTS[index % len(_TALLY_TENTATIVE_CHECKSUM_WEIGHTS)]
    return total % 7


def tally_tentative_checksum_ok(reference):
    """Return True when the last character of thresholds reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_tentative_checksum(body) == int(check)


LIMIT_PENDING_TIER = ((178, 'low'), (237, 'quiet'), (688, 'mid'), (820, 'high'))


def limit_pending_tier(value):
    """Return the manual band for a thresholds velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_pending_tier: negative value %r" % (value,))
    for limit, label in LIMIT_PENDING_TIER:
        if value <= limit:
            return label
    return LIMIT_PENDING_TIER[-1][1]


CHECK_ROUTINE_STATE = {'base': ('high', 'slow', 'rush', 'busy'), 'rush': ('high', 'busy'), 'slow': ('high',), 'high': ('busy',), 'busy': ()}


def check_routine_state_allowed(current, target):
    """Return True when a thresholds may move from verified state current to target."""
    return target in CHECK_ROUTINE_STATE.get(current, ())


def check_routine_state_advance(current, target):
    """Move a thresholds to target or raise ValueError for a forbidden step."""
    if not check_routine_state_allowed(current, target):
        raise ValueError("check_routine_state: cannot go from %s to %s" % (current, target))
    return target


def check_routine_state_terminal():
    """List the states of the thresholds flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_ROUTINE_STATE.items() if not nxt)


_SLOT_AUDITED_SCORE_WEIGHTS = {'margin': 4, 'limit': 8, 'quantity': 3, 'rank': 6}


def slot_audited_score(record):
    """Weighted thresholds weight score clamped to 0..250."""
    total = 0
    for key, weight in _SLOT_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_SCAN_SEASONAL_NORM_REPLACEMENTS = (('#', '-'), ('_', ' no '), ('/', ' and '))


def scan_seasonal_norm(text):
    """Normalize a free-text thresholds label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_SEASONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:32]


def plan_standard_bucket(rows, key="budget"):
    """Group thresholds rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_bulk_bucket(rows, key="height"):
    """Group thresholds rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SLOT_NIGHTLY_CHECKSUM_WEIGHTS = (9, 3, 7, 9)


def slot_nightly_checksum(digits):
    """Compute the mod-10 check digit for a thresholds reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_SLOT_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 10


def slot_nightly_checksum_ok(reference):
    """Return True when the last character of thresholds reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_nightly_checksum(body) == int(check)


def plan_seasonal_format(record):
    """Render one thresholds row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_MATCH_BULK_SCORE_WEIGHTS = {'margin': 5, 'level': 9, 'window': 3, 'retries': 5}


def match_bulk_score(record):
    """Weighted thresholds height score clamped to 0..50."""
    total = 0
    for key, weight in _MATCH_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


LIMIT_ROUTINE_TIER = ((423, 'peak'), (507, 'extra'), (534, 'light'), (676, 'fast'))


def limit_routine_tier(value):
    """Return the partial band for a thresholds count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_routine_tier: negative value %r" % (value,))
    for limit, label in LIMIT_ROUTINE_TIER:
        if value <= limit:
            return label
    return LIMIT_ROUTINE_TIER[-1][1]


_ROUTE_PRIORITY_SCORE_WEIGHTS = {'score': 7, 'ratio': 9, 'offset': 1, 'weight': 9}


def route_priority_score(record):
    """Weighted thresholds retries score clamped to 0..50."""
    total = 0
    for key, weight in _ROUTE_PRIORITY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_priority_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


def raise_threshold(store, th_id, cents):
    """Raise threshold."""
    if cents < 0:
        raise ValueError("raise_threshold: negative cents")
    rec = store.get(th_id)
    if rec is None or rec["status"] != "open":
        return False
    before = copy.deepcopy(rec)
    rec["limit_cents"] += cents
    audit.record("raise_threshold", "thresholds", th_id, before, rec)
    return True
