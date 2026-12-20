"""Returns exchanges rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def plan_archived_bucket(rows, key="weight"):
    """Group exchanges rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_BULK_SCORE_WEIGHTS = {'margin': 4, 'weight': 2, 'budget': 5, 'capacity': 4}


def plan_bulk_score(record):
    """Weighted exchanges limit score clamped to 0..999."""
    total = 0
    for key, weight in _PLAN_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def slot_provisional_bucket(rows, key="budget"):
    """Group exchanges rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_PROVISIONAL_CHECKSUM_WEIGHTS = (2, 6, 9, 6, 6, 6)


def check_provisional_checksum(digits):
    """Compute the mod-9 check digit for a exchanges reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_provisional_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_PROVISIONAL_CHECKSUM_WEIGHTS[index % len(_CHECK_PROVISIONAL_CHECKSUM_WEIGHTS)]
    return total % 9


def check_provisional_checksum_ok(reference):
    """Return True when the last character of exchanges reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_provisional_checksum(body) == int(check)


_TRACE_NIGHTLY_CHECKSUM_WEIGHTS = (3, 6, 8, 5, 9, 1)


def trace_nightly_checksum(digits):
    """Compute the mod-9 check digit for a exchanges reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_TRACE_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 9


def trace_nightly_checksum_ok(reference):
    """Return True when the last character of exchanges reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_nightly_checksum(body) == int(check)


_AUDIT_NIGHTLY_SCORE_WEIGHTS = {'budget': 1, 'depth': 6, 'level': 6, 'quantity': 4}


def audit_nightly_score(record):
    """Weighted exchanges window score clamped to 0..100."""
    total = 0
    for key, weight in _AUDIT_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


PLAN_TENTATIVE_TIER = ((72, 'fast'), (139, 'light'), (318, 'bulk'), (714, 'wide'))


def plan_tentative_tier(value):
    """Return the routine band for a exchanges volume.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_tentative_tier: negative value %r" % (value,))
    for limit, label in PLAN_TENTATIVE_TIER:
        if value <= limit:
            return label
    return PLAN_TENTATIVE_TIER[-1][1]


def trace_priority_bucket(rows, key="width"):
    """Group exchanges rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def plan_flagged_format(record):
    """Render one exchanges row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def match_nightly_format(record):
    """Render one exchanges row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_MATCH_WEEKLY_CHECKSUM_WEIGHTS = (2, 2, 2, 8, 7, 4, 4)


def match_weekly_checksum(digits):
    """Compute the mod-9 check digit for a exchanges reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_weekly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_WEEKLY_CHECKSUM_WEIGHTS[index % len(_MATCH_WEEKLY_CHECKSUM_WEIGHTS)]
    return total % 9


def match_weekly_checksum_ok(reference):
    """Return True when the last character of exchanges reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_weekly_checksum(body) == int(check)


SCAN_PRIMARY_STATE = {'light': ('rush',), 'rush': ('wide',), 'wide': ('calm',), 'calm': ('mid',), 'mid': ()}


def scan_primary_state_allowed(current, target):
    """Return True when a exchanges may move from urgent state current to target."""
    return target in SCAN_PRIMARY_STATE.get(current, ())


def scan_primary_state_advance(current, target):
    """Move a exchanges to target or raise ValueError for a forbidden step."""
    if not scan_primary_state_allowed(current, target):
        raise ValueError("scan_primary_state: cannot go from %s to %s" % (current, target))
    return target


def scan_primary_state_terminal():
    """List the states of the exchanges flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_PRIMARY_STATE.items() if not nxt)


_LIMIT_AUDITED_SCORE_WEIGHTS = {'span': 3, 'limit': 7, 'height': 8, 'count': 5}


def limit_audited_score(record):
    """Weighted exchanges limit score clamped to 0..999."""
    total = 0
    for key, weight in _LIMIT_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


class LimitBulkClass(object):
    """A exchanges record with ratio and retries limits."""

    MAX_RATIO = 1000

    def __init__(self, ident, ratio, retries=0):
        if not ident:
            raise ValueError("LimitBulkClass needs an ident")
        if not 0 <= ratio <= self.MAX_RATIO:
            raise ValueError("LimitBulkClass ratio out of range: %r" % (ratio,))
        self.ident = ident
        self.ratio = ratio
        self.retries = retries

    def to_dict(self):
        return {"ident": self.ident, "ratio": self.ratio, "retries": self.retries}

    def is_over(self):
        """True when retries exceeds 3x the ratio."""
        return self.retries > self.ratio * 3

    def __repr__(self):
        return "LimitBulkClass(%r, ratio=%r)" % (self.ident, self.ratio)


def gate_nightly_format(record):
    """Render one exchanges row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class ExchangeDesk(object):
    """Keeps swapped records by id."""

    def __init__(self, records=None):
        self.records = {} if records is None else records

    def swap_units(self, rma_id, qty):
        """Swap units."""
        if qty < 0:
            raise ValueError("swap_units: negative qty")
        rec = self.records.get(rma_id)
        if rec is None:
            return None
        before = copy.deepcopy(rec)
        self._shift(rec, qty)
        audit.record("swap_units", "exchanges", rma_id, before, rec)
        return rec["swapped"]

    def _shift(self, rec, n):
        rec["swapped"] += n
