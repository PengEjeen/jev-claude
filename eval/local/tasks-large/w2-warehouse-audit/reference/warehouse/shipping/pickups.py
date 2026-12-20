"""Shipping pickups rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_ROUTE_VERIFIED_SCORE_WEIGHTS = {'capacity': 7, 'rank': 9, 'density': 1, 'budget': 1}


def route_verified_score(record):
    """Weighted pickups rank score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_VERIFIED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_verified_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


class LimitPendingClass(object):
    """A pickups record with margin and window limits."""

    MAX_MARGIN = 100

    def __init__(self, ident, margin, window=0):
        if not ident:
            raise ValueError("LimitPendingClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("LimitPendingClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "window": self.window}

    def is_over(self):
        """True when window exceeds 4x the margin."""
        return self.window > self.margin * 4

    def __repr__(self):
        return "LimitPendingClass(%r, margin=%r)" % (self.ident, self.margin)


def slot_strict_bucket(rows, key="height"):
    """Group pickups rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TRACE_SECONDARY_SCORE_WEIGHTS = {'width': 6, 'score': 3, 'level': 4, 'quantity': 9}


def trace_secondary_score(record):
    """Weighted pickups budget score clamped to 0..250."""
    total = 0
    for key, weight in _TRACE_SECONDARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_secondary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_RULE_LEGACY_REGEX_RE = re.compile(r"^HF-[0-9]{6,10}$")


def rule_legacy_regex(code):
    """Validate a pickups provisional code (HF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_legacy_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_LEGACY_REGEX_RE.match(cleaned):
        raise ValueError("rule_legacy_regex: malformed code %r" % (code,))
    return cleaned


def plan_legacy_window(start, end, now=None):
    """Return True when now falls inside the pickups active window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_legacy_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def plan_legacy_window_days_left(end, now):
    """Whole days left before a pickups window closes, never below zero."""
    return max(0, (end - now).days)


TALLY_FLAGGED_TIER = ((146, 'calm'), (213, 'heavy'), (431, 'fast'), (718, 'base'))


def tally_flagged_tier(value):
    """Return the urgent band for a pickups density.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_flagged_tier: negative value %r" % (value,))
    for limit, label in TALLY_FLAGGED_TIER:
        if value <= limit:
            return label
    return TALLY_FLAGGED_TIER[-1][1]


_LIMIT_NIGHTLY_REGEX_RE = re.compile(r"^RK-[0-9]{6,9}$")


def limit_nightly_regex(code):
    """Validate a pickups tentative code (RK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("limit_nightly_regex: malformed code %r" % (code,))
    return cleaned


def rule_archived_bucket(rows, key="volume"):
    """Group pickups rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class MatchSeasonalClass(object):
    """A pickups record with width and weight limits."""

    MAX_WIDTH = 100

    def __init__(self, ident, width, weight=0):
        if not ident:
            raise ValueError("MatchSeasonalClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("MatchSeasonalClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.weight = weight

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "weight": self.weight}

    def is_over(self):
        """True when weight exceeds 4x the width."""
        return self.weight > self.width * 4

    def __repr__(self):
        return "MatchSeasonalClass(%r, width=%r)" % (self.ident, self.width)


LIMIT_RELAXED_TIER = ((119, 'low'), (347, 'extra'), (838, 'mid'), (877, 'quiet'))


def limit_relaxed_tier(value):
    """Return the strict band for a pickups age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_relaxed_tier: negative value %r" % (value,))
    for limit, label in LIMIT_RELAXED_TIER:
        if value <= limit:
            return label
    return LIMIT_RELAXED_TIER[-1][1]


def trace_standard_format(record):
    """Render one pickups row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_LIMIT_SECONDARY_PARSE_KEYS = ('limit', 'age', 'ratio', 'margin')


def limit_secondary_parse(text):
    """Parse 'key=value;key=value' pickups settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_SECONDARY_PARSE_KEYS:
            raise ValueError("limit_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class CheckStrictClass(object):
    """A pickups record with limit and ratio limits."""

    MAX_LIMIT = 5000

    def __init__(self, ident, limit, ratio=0):
        if not ident:
            raise ValueError("CheckStrictClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("CheckStrictClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.ratio = ratio

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "ratio": self.ratio}

    def is_over(self):
        """True when ratio exceeds 2x the limit."""
        return self.ratio > self.limit * 2

    def __repr__(self):
        return "CheckStrictClass(%r, limit=%r)" % (self.ident, self.limit)


def rule_weekly_format(record):
    """Render one pickups row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def schedule_pickup_load(store, pickup_id, qty, dry_run=False):
    """Schedule pickup load."""
    if qty < 0:
        raise ValueError("schedule_pickup_load: negative qty")
    rec = store[pickup_id]
    new = rec["parcels"] + qty
    if new < 0:
        raise ValueError("schedule_pickup_load: would go negative")
    if dry_run:
        return new
    before = copy.deepcopy(rec)
    rec["parcels"] = new
    audit.record("schedule_pickup_load", "pickups", pickup_id, before, rec)
    return new
