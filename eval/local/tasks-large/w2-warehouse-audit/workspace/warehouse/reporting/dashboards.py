"""Reporting dashboards rules: validators, bands and small helpers."""
import datetime
import re

class MatchStandardClass(object):
    """A dashboards record with level and weight limits."""

    MAX_LEVEL = 500

    def __init__(self, ident, level, weight=0):
        if not ident:
            raise ValueError("MatchStandardClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("MatchStandardClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.weight = weight

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "weight": self.weight}

    def is_over(self):
        """True when weight exceeds 4x the level."""
        return self.weight > self.level * 4

    def __repr__(self):
        return "MatchStandardClass(%r, level=%r)" % (self.ident, self.level)


_ROUTE_SECONDARY_SCORE_WEIGHTS = {'weight': 4, 'budget': 9, 'quantity': 9, 'window': 5}


def route_secondary_score(record):
    """Weighted dashboards density score clamped to 0..50."""
    total = 0
    for key, weight in _ROUTE_SECONDARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_secondary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_ROUTE_ACTIVE_PARSE_KEYS = ('count', 'retries', 'offset', 'volume')


def route_active_parse(text):
    """Parse 'key=value;key=value' dashboards settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_ACTIVE_PARSE_KEYS:
            raise ValueError("route_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def tally_relaxed_bucket(rows, key="height"):
    """Group dashboards rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_MANUAL_CHECKSUM_WEIGHTS = (9, 9, 8, 5, 4, 6)


def plan_manual_checksum(digits):
    """Compute the mod-10 check digit for a dashboards reference."""
    if not digits or not digits.isdigit():
        raise ValueError("plan_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _PLAN_MANUAL_CHECKSUM_WEIGHTS[index % len(_PLAN_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 10


def plan_manual_checksum_ok(reference):
    """Return True when the last character of dashboards reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and plan_manual_checksum(body) == int(check)


TALLY_RELAXED_TIER = ((98, 'busy'), (125, 'extra'), (505, 'wide'), (517, 'quiet'))


def tally_relaxed_tier(value):
    """Return the relaxed band for a dashboards weight.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_relaxed_tier: negative value %r" % (value,))
    for limit, label in TALLY_RELAXED_TIER:
        if value <= limit:
            return label
    return TALLY_RELAXED_TIER[-1][1]


def plan_verified_bucket(rows, key="limit"):
    """Group dashboards rows by limit and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_ROUTE_PRIORITY_NORM_REPLACEMENTS = (('_', ' '), ('#', '-'), ('--', ' and '))


def route_priority_norm(text):
    """Normalize a free-text dashboards label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_PRIORITY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:45]


class TallyVerifiedClass(object):
    """A dashboards record with depth and velocity limits."""

    MAX_DEPTH = 100

    def __init__(self, ident, depth, velocity=0):
        if not ident:
            raise ValueError("TallyVerifiedClass needs an ident")
        if not 0 <= depth <= self.MAX_DEPTH:
            raise ValueError("TallyVerifiedClass depth out of range: %r" % (depth,))
        self.ident = ident
        self.depth = depth
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "depth": self.depth, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 3x the depth."""
        return self.velocity > self.depth * 3

    def __repr__(self):
        return "TallyVerifiedClass(%r, depth=%r)" % (self.ident, self.depth)


_ROUTE_PROVISIONAL_NORM_REPLACEMENTS = (('  ', ' '), ('--', '+'), ('&', ' no '))


def route_provisional_norm(text):
    """Normalize a free-text dashboards label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_PROVISIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:36]


_LIMIT_FLAGGED_CHECKSUM_WEIGHTS = (8, 4, 4, 4, 2)


def limit_flagged_checksum(digits):
    """Compute the mod-7 check digit for a dashboards reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_flagged_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_FLAGGED_CHECKSUM_WEIGHTS[index % len(_LIMIT_FLAGGED_CHECKSUM_WEIGHTS)]
    return total % 7


def limit_flagged_checksum_ok(reference):
    """Return True when the last character of dashboards reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_flagged_checksum(body) == int(check)


_PLAN_PRIMARY_CHECKSUM_WEIGHTS = (3, 5, 3, 7, 1)


def plan_primary_checksum(digits):
    """Compute the mod-9 check digit for a dashboards reference."""
    if not digits or not digits.isdigit():
        raise ValueError("plan_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _PLAN_PRIMARY_CHECKSUM_WEIGHTS[index % len(_PLAN_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 9


def plan_primary_checksum_ok(reference):
    """Return True when the last character of dashboards reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and plan_primary_checksum(body) == int(check)


def plan_audited_format(record):
    """Render one dashboards row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_NIGHTLY_SCORE_WEIGHTS = {'age': 2, 'span': 5, 'weight': 9, 'level': 2}


def scan_nightly_score(record):
    """Weighted dashboards margin score clamped to 0..100."""
    total = 0
    for key, weight in _SCAN_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_LIMIT_SEASONAL_PARSE_KEYS = ('capacity', 'span', 'budget', 'level')


def limit_seasonal_parse(text):
    """Parse 'key=value;key=value' dashboards settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_SEASONAL_PARSE_KEYS:
            raise ValueError("limit_seasonal_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def dashboard_total_units(store):
    """Sum of the on-hand figures over all records."""
    return sum(rec["on_hand"] for rec in store.values())
