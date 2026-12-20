"""Returns scrap rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_ROUTE_URGENT_PARSE_KEYS = ('volume', 'width', 'limit', 'height')


def route_urgent_parse(text):
    """Parse 'key=value;key=value' scrap settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_URGENT_PARSE_KEYS:
            raise ValueError("route_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_PLAN_PRIMARY_PARSE_KEYS = ('offset', 'density', 'weight', 'limit')


def plan_primary_parse(text):
    """Parse 'key=value;key=value' scrap settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_PRIMARY_PARSE_KEYS:
            raise ValueError("plan_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


CHECK_MANUAL_TIER = ((441, 'high'), (478, 'quiet'), (541, 'calm'), (770, 'wide'))


def check_manual_tier(value):
    """Return the flagged band for a scrap age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_manual_tier: negative value %r" % (value,))
    for limit, label in CHECK_MANUAL_TIER:
        if value <= limit:
            return label
    return CHECK_MANUAL_TIER[-1][1]


_SCAN_BULK_SCORE_WEIGHTS = {'margin': 3, 'retries': 5, 'span': 2, 'height': 2}


def scan_bulk_score(record):
    """Weighted scrap offset score clamped to 0..250."""
    total = 0
    for key, weight in _SCAN_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_GATE_PARTIAL_NORM_REPLACEMENTS = (('~', ' and '), ('  ', ' '), ('_', '+'))


def gate_partial_norm(text):
    """Normalize a free-text scrap label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:31]


def match_priority_window(start, end, now=None):
    """Return True when now falls inside the scrap priority window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def match_priority_window_days_left(end, now):
    """Whole days left before a scrap window closes, never below zero."""
    return max(0, (end - now).days)


_TRACE_SECONDARY_CHECKSUM_WEIGHTS = (6, 9, 3, 6, 3, 9, 1)


def trace_secondary_checksum(digits):
    """Compute the mod-10 check digit for a scrap reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_secondary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_SECONDARY_CHECKSUM_WEIGHTS[index % len(_TRACE_SECONDARY_CHECKSUM_WEIGHTS)]
    return total % 10


def trace_secondary_checksum_ok(reference):
    """Return True when the last character of scrap reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_secondary_checksum(body) == int(check)


class RouteRoutineClass(object):
    """A scrap record with score and capacity limits."""

    MAX_SCORE = 5000

    def __init__(self, ident, score, capacity=0):
        if not ident:
            raise ValueError("RouteRoutineClass needs an ident")
        if not 0 <= score <= self.MAX_SCORE:
            raise ValueError("RouteRoutineClass score out of range: %r" % (score,))
        self.ident = ident
        self.score = score
        self.capacity = capacity

    def to_dict(self):
        return {"ident": self.ident, "score": self.score, "capacity": self.capacity}

    def is_over(self):
        """True when capacity exceeds 2x the score."""
        return self.capacity > self.score * 2

    def __repr__(self):
        return "RouteRoutineClass(%r, score=%r)" % (self.ident, self.score)


def rule_primary_format(record):
    """Render one scrap row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def trace_weekly_bucket(rows, key="margin"):
    """Group scrap rows by margin and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_AUDIT_PRIMARY_SCORE_WEIGHTS = {'density': 6, 'limit': 6, 'score': 5, 'velocity': 5}


def audit_primary_score(record):
    """Weighted scrap limit score clamped to 0..100."""
    total = 0
    for key, weight in _AUDIT_PRIMARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_primary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


class CheckVerifiedClass(object):
    """A scrap record with rank and budget limits."""

    MAX_RANK = 5000

    def __init__(self, ident, rank, budget=0):
        if not ident:
            raise ValueError("CheckVerifiedClass needs an ident")
        if not 0 <= rank <= self.MAX_RANK:
            raise ValueError("CheckVerifiedClass rank out of range: %r" % (rank,))
        self.ident = ident
        self.rank = rank
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "rank": self.rank, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 3x the rank."""
        return self.budget > self.rank * 3

    def __repr__(self):
        return "CheckVerifiedClass(%r, rank=%r)" % (self.ident, self.rank)


GATE_MANUAL_TIER = ((72, 'bulk'), (312, 'rush'), (497, 'base'), (535, 'extra'))


def gate_manual_tier(value):
    """Return the active band for a scrap quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_manual_tier: negative value %r" % (value,))
    for limit, label in GATE_MANUAL_TIER:
        if value <= limit:
            return label
    return GATE_MANUAL_TIER[-1][1]


MATCH_PRIORITY_STATE = {'peak': ('slow', 'calm'), 'slow': ('heavy',), 'light': ('heavy', 'calm'), 'calm': ('heavy',), 'heavy': ()}


def match_priority_state_allowed(current, target):
    """Return True when a scrap may move from flagged state current to target."""
    return target in MATCH_PRIORITY_STATE.get(current, ())


def match_priority_state_advance(current, target):
    """Move a scrap to target or raise ValueError for a forbidden step."""
    if not match_priority_state_allowed(current, target):
        raise ValueError("match_priority_state: cannot go from %s to %s" % (current, target))
    return target


def match_priority_state_terminal():
    """List the states of the scrap flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_PRIORITY_STATE.items() if not nxt)


def trace_archived_bucket(rows, key="depth"):
    """Group scrap rows by depth and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def scrap_units(store, scrap_id, qty):
    """Scrap units."""
    if qty < 0:
        raise ValueError("scrap_units: negative qty")
    rec = store.get(scrap_id)
    if rec is None or rec["status"] != "open":
        return False
    before = copy.deepcopy(rec)
    rec["scrapped"] += qty
    audit.record("scrap_units", "scrap", scrap_id, before, rec)
    return True
