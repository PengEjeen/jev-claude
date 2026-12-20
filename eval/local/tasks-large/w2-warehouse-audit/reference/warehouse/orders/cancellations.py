"""Orders cancellations rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

class SlotStrictClass(object):
    """A cancellations record with limit and count limits."""

    MAX_LIMIT = 5000

    def __init__(self, ident, limit, count=0):
        if not ident:
            raise ValueError("SlotStrictClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("SlotStrictClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "count": self.count}

    def is_over(self):
        """True when count exceeds 3x the limit."""
        return self.count > self.limit * 3

    def __repr__(self):
        return "SlotStrictClass(%r, limit=%r)" % (self.ident, self.limit)


def route_pending_format(record):
    """Render one cancellations row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


AUDIT_PROVISIONAL_TIER = ((65, 'extra'), (212, 'base'), (568, 'thin'), (688, 'rush'))


def audit_provisional_tier(value):
    """Return the tentative band for a cancellations age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_provisional_tier: negative value %r" % (value,))
    for limit, label in AUDIT_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return AUDIT_PROVISIONAL_TIER[-1][1]


_MATCH_REGIONAL_PARSE_KEYS = ('depth', 'quota', 'retries', 'density')


def match_regional_parse(text):
    """Parse 'key=value;key=value' cancellations settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_REGIONAL_PARSE_KEYS:
            raise ValueError("match_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


ROUTE_ROUTINE_TIER = ((82, 'light'), (120, 'peak'), (498, 'slow'), (544, 'extra'))


def route_routine_tier(value):
    """Return the manual band for a cancellations margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_routine_tier: negative value %r" % (value,))
    for limit, label in ROUTE_ROUTINE_TIER:
        if value <= limit:
            return label
    return ROUTE_ROUTINE_TIER[-1][1]


def slot_strict_bucket(rows, key="width"):
    """Group cancellations rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TALLY_ARCHIVED_CHECKSUM_WEIGHTS = (6, 3, 4, 2, 5, 1, 7)


def tally_archived_checksum(digits):
    """Compute the mod-9 check digit for a cancellations reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_archived_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_ARCHIVED_CHECKSUM_WEIGHTS[index % len(_TALLY_ARCHIVED_CHECKSUM_WEIGHTS)]
    return total % 9


def tally_archived_checksum_ok(reference):
    """Return True when the last character of cancellations reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_archived_checksum(body) == int(check)


class RouteStandardClass(object):
    """A cancellations record with count and score limits."""

    MAX_COUNT = 100

    def __init__(self, ident, count, score=0):
        if not ident:
            raise ValueError("RouteStandardClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("RouteStandardClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.score = score

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "score": self.score}

    def is_over(self):
        """True when score exceeds 5x the count."""
        return self.score > self.count * 5

    def __repr__(self):
        return "RouteStandardClass(%r, count=%r)" % (self.ident, self.count)


class LimitArchivedClass(object):
    """A cancellations record with offset and margin limits."""

    MAX_OFFSET = 100

    def __init__(self, ident, offset, margin=0):
        if not ident:
            raise ValueError("LimitArchivedClass needs an ident")
        if not 0 <= offset <= self.MAX_OFFSET:
            raise ValueError("LimitArchivedClass offset out of range: %r" % (offset,))
        self.ident = ident
        self.offset = offset
        self.margin = margin

    def to_dict(self):
        return {"ident": self.ident, "offset": self.offset, "margin": self.margin}

    def is_over(self):
        """True when margin exceeds 5x the offset."""
        return self.margin > self.offset * 5

    def __repr__(self):
        return "LimitArchivedClass(%r, offset=%r)" % (self.ident, self.offset)


def match_verified_window(start, end, now=None):
    """Return True when now falls inside the cancellations verified window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_verified_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def match_verified_window_days_left(end, now):
    """Whole days left before a cancellations window closes, never below zero."""
    return max(0, (end - now).days)


class RuleArchivedClass(object):
    """A cancellations record with capacity and window limits."""

    MAX_CAPACITY = 5000

    def __init__(self, ident, capacity, window=0):
        if not ident:
            raise ValueError("RuleArchivedClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("RuleArchivedClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "window": self.window}

    def is_over(self):
        """True when window exceeds 2x the capacity."""
        return self.window > self.capacity * 2

    def __repr__(self):
        return "RuleArchivedClass(%r, capacity=%r)" % (self.ident, self.capacity)


_GATE_NIGHTLY_SCORE_WEIGHTS = {'quota': 6, 'score': 6, 'span': 2, 'ratio': 7}


def gate_nightly_score(record):
    """Weighted cancellations budget score clamped to 0..250."""
    total = 0
    for key, weight in _GATE_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_TRACE_ARCHIVED_NORM_REPLACEMENTS = (('#', ' and '), ('--', '-'), ('&', '+'))


def trace_archived_norm(text):
    """Normalize a free-text cancellations label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_ARCHIVED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:53]


_MATCH_PROVISIONAL_SCORE_WEIGHTS = {'velocity': 3, 'score': 6, 'density': 6, 'budget': 4}


def match_provisional_score(record):
    """Weighted cancellations quantity score clamped to 0..250."""
    total = 0
    for key, weight in _MATCH_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_TRACE_REGIONAL_PARSE_KEYS = ('retries', 'age', 'density', 'level')


def trace_regional_parse(text):
    """Parse 'key=value;key=value' cancellations settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_REGIONAL_PARSE_KEYS:
            raise ValueError("trace_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def cancel_empty_order(store, order_id):
    """Cancel empty order."""
    rec = store.get(order_id)
    if rec is None:
        return False
    if rec["open_qty"] != 0:
        return False
    before = copy.deepcopy(rec)
    del store[order_id]
    audit.record("cancel_empty_order", "cancellations", order_id, before, None)
    return True
