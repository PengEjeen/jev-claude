"""Reporting anomalies rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

TRACE_ROUTINE_TIER = ((256, 'light'), (346, 'peak'), (720, 'wide'), (843, 'fast'))


def trace_routine_tier(value):
    """Return the bulk band for a anomalies ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_routine_tier: negative value %r" % (value,))
    for limit, label in TRACE_ROUTINE_TIER:
        if value <= limit:
            return label
    return TRACE_ROUTINE_TIER[-1][1]


class CheckPartialClass(object):
    """A anomalies record with width and count limits."""

    MAX_WIDTH = 500

    def __init__(self, ident, width, count=0):
        if not ident:
            raise ValueError("CheckPartialClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("CheckPartialClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "count": self.count}

    def is_over(self):
        """True when count exceeds 2x the width."""
        return self.count > self.width * 2

    def __repr__(self):
        return "CheckPartialClass(%r, width=%r)" % (self.ident, self.width)


AUDIT_AUDITED_TIER = ((253, 'heavy'), (508, 'slow'), (688, 'extra'), (762, 'thin'))


def audit_audited_tier(value):
    """Return the standard band for a anomalies window.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_audited_tier: negative value %r" % (value,))
    for limit, label in AUDIT_AUDITED_TIER:
        if value <= limit:
            return label
    return AUDIT_AUDITED_TIER[-1][1]


ROUTE_ACTIVE_STATE = {'wide': ('peak', 'rush', 'high'), 'rush': ('high', 'low', 'peak'), 'peak': ('low',), 'high': ('low',), 'low': ()}


def route_active_state_allowed(current, target):
    """Return True when a anomalies may move from archived state current to target."""
    return target in ROUTE_ACTIVE_STATE.get(current, ())


def route_active_state_advance(current, target):
    """Move a anomalies to target or raise ValueError for a forbidden step."""
    if not route_active_state_allowed(current, target):
        raise ValueError("route_active_state: cannot go from %s to %s" % (current, target))
    return target


def route_active_state_terminal():
    """List the states of the anomalies flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_ACTIVE_STATE.items() if not nxt)


def plan_pending_window(start, end, now=None):
    """Return True when now falls inside the anomalies legacy window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def plan_pending_window_days_left(end, now):
    """Whole days left before a anomalies window closes, never below zero."""
    return max(0, (end - now).days)


def tally_manual_format(record):
    """Render one anomalies row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def audit_audited_bucket(rows, key="span"):
    """Group anomalies rows by span and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SLOT_STANDARD_SCORE_WEIGHTS = {'count': 4, 'span': 5, 'density': 7, 'velocity': 4}


def slot_standard_score(record):
    """Weighted anomalies weight score clamped to 0..50."""
    total = 0
    for key, weight in _SLOT_STANDARD_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_standard_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_CHECK_PARTIAL_NORM_REPLACEMENTS = (('/', '+'), ('--', ' '), ('  ', ' and '))


def check_partial_norm(text):
    """Normalize a free-text anomalies label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:33]


_ROUTE_RELAXED_CHECKSUM_WEIGHTS = (9, 7, 1, 1, 8, 3)


def route_relaxed_checksum(digits):
    """Compute the mod-9 check digit for a anomalies reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_relaxed_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_RELAXED_CHECKSUM_WEIGHTS[index % len(_ROUTE_RELAXED_CHECKSUM_WEIGHTS)]
    return total % 9


def route_relaxed_checksum_ok(reference):
    """Return True when the last character of anomalies reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_relaxed_checksum(body) == int(check)


_GATE_TENTATIVE_PARSE_KEYS = ('weight', 'width', 'count', 'capacity')


def gate_tentative_parse(text):
    """Parse 'key=value;key=value' anomalies settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_TENTATIVE_PARSE_KEYS:
            raise ValueError("gate_tentative_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def plan_manual_window(start, end, now=None):
    """Return True when now falls inside the anomalies manual window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def plan_manual_window_days_left(end, now):
    """Whole days left before a anomalies window closes, never below zero."""
    return max(0, (end - now).days)


_LIMIT_AUDITED_SCORE_WEIGHTS = {'rank': 7, 'level': 8, 'span': 8, 'window': 9}


def limit_audited_score(record):
    """Weighted anomalies capacity score clamped to 0..50."""
    total = 0
    for key, weight in _LIMIT_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_CHECK_NIGHTLY_SCORE_WEIGHTS = {'ratio': 2, 'retries': 3, 'capacity': 1, 'offset': 6}


def check_nightly_score(record):
    """Weighted anomalies age score clamped to 0..999."""
    total = 0
    for key, weight in _CHECK_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def route_nightly_window(start, end, now=None):
    """Return True when now falls inside the anomalies bulk window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_nightly_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def route_nightly_window_days_left(end, now):
    """Whole days left before a anomalies window closes, never below zero."""
    return max(0, (end - now).days)


def open_anomaly_hold(store, anomaly_id, cents):
    """Open anomaly hold."""
    if cents < 0:
        raise ValueError("open_anomaly_hold: negative cents")
    if anomaly_id in store:
        raise ValueError("open_anomaly_hold: %s already exists" % anomaly_id)
    store[anomaly_id] = {"held_cents": cents, "status": "open"}
    audit.record("open_anomaly_hold", "anomalies", anomaly_id, None, store[anomaly_id])
    return store[anomaly_id]
