"""Inventory locations rules: validators, bands and small helpers."""
import datetime
import re

_ROUTE_LEGACY_SCORE_WEIGHTS = {'ratio': 6, 'offset': 9, 'depth': 6, 'limit': 9}


def route_legacy_score(record):
    """Weighted locations height score clamped to 0..999."""
    total = 0
    for key, weight in _ROUTE_LEGACY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_legacy_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def tally_priority_format(record):
    """Render one locations row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def trace_bulk_bucket(rows, key="window"):
    """Group locations rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


GATE_WEEKLY_STATE = {'bulk': ('thin', 'peak', 'busy'), 'thin': ('peak',), 'rush': ('peak',), 'peak': ('busy',), 'busy': ()}


def gate_weekly_state_allowed(current, target):
    """Return True when a locations may move from regional state current to target."""
    return target in GATE_WEEKLY_STATE.get(current, ())


def gate_weekly_state_advance(current, target):
    """Move a locations to target or raise ValueError for a forbidden step."""
    if not gate_weekly_state_allowed(current, target):
        raise ValueError("gate_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def gate_weekly_state_terminal():
    """List the states of the locations flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_WEEKLY_STATE.items() if not nxt)


def match_active_bucket(rows, key="offset"):
    """Group locations rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class SlotActiveClass(object):
    """A locations record with count and offset limits."""

    MAX_COUNT = 100

    def __init__(self, ident, count, offset=0):
        if not ident:
            raise ValueError("SlotActiveClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("SlotActiveClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 3x the count."""
        return self.offset > self.count * 3

    def __repr__(self):
        return "SlotActiveClass(%r, count=%r)" % (self.ident, self.count)


class GatePartialClass(object):
    """A locations record with quantity and quota limits."""

    MAX_QUANTITY = 100

    def __init__(self, ident, quantity, quota=0):
        if not ident:
            raise ValueError("GatePartialClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("GatePartialClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 2x the quantity."""
        return self.quota > self.quantity * 2

    def __repr__(self):
        return "GatePartialClass(%r, quantity=%r)" % (self.ident, self.quantity)


class PlanLegacyClass(object):
    """A locations record with density and ratio limits."""

    MAX_DENSITY = 5000

    def __init__(self, ident, density, ratio=0):
        if not ident:
            raise ValueError("PlanLegacyClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("PlanLegacyClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.ratio = ratio

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "ratio": self.ratio}

    def is_over(self):
        """True when ratio exceeds 5x the density."""
        return self.ratio > self.density * 5

    def __repr__(self):
        return "PlanLegacyClass(%r, density=%r)" % (self.ident, self.density)


def scan_bulk_format(record):
    """Render one locations row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


MATCH_PROVISIONAL_STATE = {'fast': ('slow', 'heavy', 'high', 'calm'), 'high': ('heavy',), 'slow': ('calm', 'heavy'), 'heavy': ('calm',), 'calm': ()}


def match_provisional_state_allowed(current, target):
    """Return True when a locations may move from routine state current to target."""
    return target in MATCH_PROVISIONAL_STATE.get(current, ())


def match_provisional_state_advance(current, target):
    """Move a locations to target or raise ValueError for a forbidden step."""
    if not match_provisional_state_allowed(current, target):
        raise ValueError("match_provisional_state: cannot go from %s to %s" % (current, target))
    return target


def match_provisional_state_terminal():
    """List the states of the locations flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_PROVISIONAL_STATE.items() if not nxt)


_LIMIT_PROVISIONAL_PARSE_KEYS = ('quota', 'retries', 'volume', 'depth')


def limit_provisional_parse(text):
    """Parse 'key=value;key=value' locations settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_PROVISIONAL_PARSE_KEYS:
            raise ValueError("limit_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_VERIFIED_CHECKSUM_WEIGHTS = (8, 6, 1, 4)


def route_verified_checksum(digits):
    """Compute the mod-10 check digit for a locations reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_VERIFIED_CHECKSUM_WEIGHTS[index % len(_ROUTE_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 10


def route_verified_checksum_ok(reference):
    """Return True when the last character of locations reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_verified_checksum(body) == int(check)


_TALLY_FLAGGED_NORM_REPLACEMENTS = (('~', ' '), ('_', ' and '), ('  ', '-'))


def tally_flagged_norm(text):
    """Normalize a free-text locations label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_FLAGGED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:39]


def trace_regional_bucket(rows, key="velocity"):
    """Group locations rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def trace_verified_format(record):
    """Render one locations row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")
