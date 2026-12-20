"""Reporting csv writer rules: validators, bands and small helpers."""
import datetime
import re

_PLAN_VERIFIED_SCORE_WEIGHTS = {'limit': 5, 'velocity': 8, 'margin': 6, 'height': 1}


def plan_verified_score(record):
    """Weighted csv writer window score clamped to 0..50."""
    total = 0
    for key, weight in _PLAN_VERIFIED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_verified_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


SCAN_PROVISIONAL_STATE = {'wide': ('low',), 'low': ('extra',), 'bulk': ('slow', 'extra'), 'slow': ('extra',), 'extra': ()}


def scan_provisional_state_allowed(current, target):
    """Return True when a csv writer may move from tentative state current to target."""
    return target in SCAN_PROVISIONAL_STATE.get(current, ())


def scan_provisional_state_advance(current, target):
    """Move a csv writer to target or raise ValueError for a forbidden step."""
    if not scan_provisional_state_allowed(current, target):
        raise ValueError("scan_provisional_state: cannot go from %s to %s" % (current, target))
    return target


def scan_provisional_state_terminal():
    """List the states of the csv writer flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_PROVISIONAL_STATE.items() if not nxt)


class GateTentativeClass(object):
    """A csv writer record with offset and margin limits."""

    MAX_OFFSET = 5000

    def __init__(self, ident, offset, margin=0):
        if not ident:
            raise ValueError("GateTentativeClass needs an ident")
        if not 0 <= offset <= self.MAX_OFFSET:
            raise ValueError("GateTentativeClass offset out of range: %r" % (offset,))
        self.ident = ident
        self.offset = offset
        self.margin = margin

    def to_dict(self):
        return {"ident": self.ident, "offset": self.offset, "margin": self.margin}

    def is_over(self):
        """True when margin exceeds 5x the offset."""
        return self.margin > self.offset * 5

    def __repr__(self):
        return "GateTentativeClass(%r, offset=%r)" % (self.ident, self.offset)


_SLOT_SECONDARY_NORM_REPLACEMENTS = (('  ', ' '), ('~', '-'), ('_', ' no '))


def slot_secondary_norm(text):
    """Normalize a free-text csv writer label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:41]


SLOT_REGIONAL_STATE = {'thin': ('wide', 'busy', 'calm', 'bulk'), 'bulk': ('calm',), 'busy': ('calm',), 'calm': ('wide',), 'wide': ()}


def slot_regional_state_allowed(current, target):
    """Return True when a csv writer may move from urgent state current to target."""
    return target in SLOT_REGIONAL_STATE.get(current, ())


def slot_regional_state_advance(current, target):
    """Move a csv writer to target or raise ValueError for a forbidden step."""
    if not slot_regional_state_allowed(current, target):
        raise ValueError("slot_regional_state: cannot go from %s to %s" % (current, target))
    return target


def slot_regional_state_terminal():
    """List the states of the csv writer flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_REGIONAL_STATE.items() if not nxt)


GATE_NIGHTLY_STATE = {'calm': ('high', 'quiet'), 'quiet': ('fast',), 'high': ('thin',), 'fast': ('thin',), 'thin': ()}


def gate_nightly_state_allowed(current, target):
    """Return True when a csv writer may move from primary state current to target."""
    return target in GATE_NIGHTLY_STATE.get(current, ())


def gate_nightly_state_advance(current, target):
    """Move a csv writer to target or raise ValueError for a forbidden step."""
    if not gate_nightly_state_allowed(current, target):
        raise ValueError("gate_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def gate_nightly_state_terminal():
    """List the states of the csv writer flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_NIGHTLY_STATE.items() if not nxt)


def scan_weekly_bucket(rows, key="width"):
    """Group csv writer rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_WEEKLY_PARSE_KEYS = ('margin', 'capacity', 'span', 'level')


def rule_weekly_parse(text):
    """Parse 'key=value;key=value' csv writer settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_WEEKLY_PARSE_KEYS:
            raise ValueError("rule_weekly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def gate_partial_bucket(rows, key="level"):
    """Group csv writer rows by level and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_ROUTE_LEGACY_CHECKSUM_WEIGHTS = (5, 5, 3, 1, 2, 6, 7)


def route_legacy_checksum(digits):
    """Compute the mod-9 check digit for a csv writer reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_LEGACY_CHECKSUM_WEIGHTS[index % len(_ROUTE_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 9


def route_legacy_checksum_ok(reference):
    """Return True when the last character of csv writer reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_legacy_checksum(body) == int(check)


_CHECK_PARTIAL_CHECKSUM_WEIGHTS = (4, 4, 3, 2)


def check_partial_checksum(digits):
    """Compute the mod-7 check digit for a csv writer reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_partial_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_PARTIAL_CHECKSUM_WEIGHTS[index % len(_CHECK_PARTIAL_CHECKSUM_WEIGHTS)]
    return total % 7


def check_partial_checksum_ok(reference):
    """Return True when the last character of csv writer reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_partial_checksum(body) == int(check)


_TALLY_LEGACY_PARSE_KEYS = ('level', 'velocity', 'margin', 'depth')


def tally_legacy_parse(text):
    """Parse 'key=value;key=value' csv writer settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_LEGACY_PARSE_KEYS:
            raise ValueError("tally_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class TraceTentativeClass(object):
    """A csv writer record with rank and retries limits."""

    MAX_RANK = 100

    def __init__(self, ident, rank, retries=0):
        if not ident:
            raise ValueError("TraceTentativeClass needs an ident")
        if not 0 <= rank <= self.MAX_RANK:
            raise ValueError("TraceTentativeClass rank out of range: %r" % (rank,))
        self.ident = ident
        self.rank = rank
        self.retries = retries

    def to_dict(self):
        return {"ident": self.ident, "rank": self.rank, "retries": self.retries}

    def is_over(self):
        """True when retries exceeds 5x the rank."""
        return self.retries > self.rank * 5

    def __repr__(self):
        return "TraceTentativeClass(%r, rank=%r)" % (self.ident, self.rank)


def trace_priority_window(start, end, now=None):
    """Return True when now falls inside the csv writer relaxed window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def trace_priority_window_days_left(end, now):
    """Whole days left before a csv writer window closes, never below zero."""
    return max(0, (end - now).days)


SLOT_NIGHTLY_STATE = {'thin': ('bulk', 'busy', 'mid', 'calm'), 'bulk': ('mid',), 'busy': ('mid', 'calm'), 'calm': ('mid',), 'mid': ()}


def slot_nightly_state_allowed(current, target):
    """Return True when a csv writer may move from routine state current to target."""
    return target in SLOT_NIGHTLY_STATE.get(current, ())


def slot_nightly_state_advance(current, target):
    """Move a csv writer to target or raise ValueError for a forbidden step."""
    if not slot_nightly_state_allowed(current, target):
        raise ValueError("slot_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def slot_nightly_state_terminal():
    """List the states of the csv writer flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_NIGHTLY_STATE.items() if not nxt)


def format_csv_cell(rec):
    """One display line for a record."""
    return "%-8s %6d %s" % (rec["status"], rec["on_hand"], "*" if rec.get("reserved") else "-")
