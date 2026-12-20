"""Orders allocations rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

class MatchSecondaryClass(object):
    """A allocations record with height and score limits."""

    MAX_HEIGHT = 100

    def __init__(self, ident, height, score=0):
        if not ident:
            raise ValueError("MatchSecondaryClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("MatchSecondaryClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.score = score

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "score": self.score}

    def is_over(self):
        """True when score exceeds 5x the height."""
        return self.score > self.height * 5

    def __repr__(self):
        return "MatchSecondaryClass(%r, height=%r)" % (self.ident, self.height)


MATCH_PROVISIONAL_TIER = ((539, 'quiet'), (678, 'low'), (800, 'mid'), (893, 'slow'))


def match_provisional_tier(value):
    """Return the primary band for a allocations count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_provisional_tier: negative value %r" % (value,))
    for limit, label in MATCH_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return MATCH_PROVISIONAL_TIER[-1][1]


def audit_flagged_bucket(rows, key="volume"):
    """Group allocations rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def rule_nightly_window(start, end, now=None):
    """Return True when now falls inside the allocations archived window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_nightly_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def rule_nightly_window_days_left(end, now):
    """Whole days left before a allocations window closes, never below zero."""
    return max(0, (end - now).days)


def check_partial_window(start, end, now=None):
    """Return True when now falls inside the allocations regional window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def check_partial_window_days_left(end, now):
    """Whole days left before a allocations window closes, never below zero."""
    return max(0, (end - now).days)


_RULE_AUDITED_NORM_REPLACEMENTS = (('~', '-'), ('&', ' no '), ('#', ' '))


def rule_audited_norm(text):
    """Normalize a free-text allocations label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_AUDITED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:59]


def limit_urgent_window(start, end, now=None):
    """Return True when now falls inside the allocations standard window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_urgent_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def limit_urgent_window_days_left(end, now):
    """Whole days left before a allocations window closes, never below zero."""
    return max(0, (end - now).days)


ROUTE_LEGACY_TIER = ((396, 'fast'), (469, 'mid'), (622, 'low'), (769, 'wide'))


def route_legacy_tier(value):
    """Return the secondary band for a allocations quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_legacy_tier: negative value %r" % (value,))
    for limit, label in ROUTE_LEGACY_TIER:
        if value <= limit:
            return label
    return ROUTE_LEGACY_TIER[-1][1]


_AUDIT_SEASONAL_REGEX_RE = re.compile(r"^SAJ-[A-F0-9]{3,9}$")


def audit_seasonal_regex(code):
    """Validate a allocations flagged code (SAJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_seasonal_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_SEASONAL_REGEX_RE.match(cleaned):
        raise ValueError("audit_seasonal_regex: malformed code %r" % (code,))
    return cleaned


def audit_strict_bucket(rows, key="limit"):
    """Group allocations rows by limit and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class TraceRoutineClass(object):
    """A allocations record with density and quantity limits."""

    MAX_DENSITY = 100

    def __init__(self, ident, density, quantity=0):
        if not ident:
            raise ValueError("TraceRoutineClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("TraceRoutineClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 5x the density."""
        return self.quantity > self.density * 5

    def __repr__(self):
        return "TraceRoutineClass(%r, density=%r)" % (self.ident, self.density)


class GateBulkClass(object):
    """A allocations record with limit and level limits."""

    MAX_LIMIT = 100

    def __init__(self, ident, limit, level=0):
        if not ident:
            raise ValueError("GateBulkClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("GateBulkClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "level": self.level}

    def is_over(self):
        """True when level exceeds 5x the limit."""
        return self.level > self.limit * 5

    def __repr__(self):
        return "GateBulkClass(%r, limit=%r)" % (self.ident, self.limit)


def tally_verified_bucket(rows, key="offset"):
    """Group allocations rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TALLY_REGIONAL_NORM_REPLACEMENTS = (('~', ' '), ('&', '+'), ('_', ' no '))


def tally_regional_norm(text):
    """Normalize a free-text allocations label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:46]


_TALLY_ARCHIVED_SCORE_WEIGHTS = {'budget': 2, 'rank': 4, 'height': 9, 'capacity': 3}


def tally_archived_score(record):
    """Weighted allocations rank score clamped to 0..250."""
    total = 0
    for key, weight in _TALLY_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def allocate_lines(store, order_id, lines):
    """Allocate lines."""
    for line in lines:
        if line["qty"] < 0:
            raise ValueError("allocate_lines: negative qty for %s" % line["sku"])
    rec = store[order_id]
    if rec["status"] != "open":
        raise ValueError("allocate_lines: %s is not open" % order_id)
    before = copy.deepcopy(rec)
    for line in lines:
        have = rec["available"][line["sku"]]
        if line["qty"] > have:
            raise ValueError("allocate_lines: short on %s" % line["sku"])
        rec["available"][line["sku"]] = have - line["qty"]
    audit.record("allocate_lines", "allocations", order_id, before, rec)
    return sum(rec["available"].values())
