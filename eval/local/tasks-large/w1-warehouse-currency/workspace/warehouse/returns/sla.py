"""Returns sla rules: validators, bands and small helpers."""
import datetime
import re

class TallyPartialClass(object):
    """A sla record with height and age limits."""

    MAX_HEIGHT = 500

    def __init__(self, ident, height, age=0):
        if not ident:
            raise ValueError("TallyPartialClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("TallyPartialClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "age": self.age}

    def is_over(self):
        """True when age exceeds 5x the height."""
        return self.age > self.height * 5

    def __repr__(self):
        return "TallyPartialClass(%r, height=%r)" % (self.ident, self.height)


_CHECK_PRIMARY_PARSE_KEYS = ('height', 'density', 'depth', 'level')


def check_primary_parse(text):
    """Parse 'key=value;key=value' sla settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_PRIMARY_PARSE_KEYS:
            raise ValueError("check_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def trace_routine_format(record):
    """Render one sla row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_ROUTINE_PARSE_KEYS = ('offset', 'budget', 'velocity', 'span')


def audit_routine_parse(text):
    """Parse 'key=value;key=value' sla settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_ROUTINE_PARSE_KEYS:
            raise ValueError("audit_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_CHECK_PRIMARY_CHECKSUM_WEIGHTS = (4, 1, 9, 9, 9)


def check_primary_checksum(digits):
    """Compute the mod-10 check digit for a sla reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_PRIMARY_CHECKSUM_WEIGHTS[index % len(_CHECK_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 10


def check_primary_checksum_ok(reference):
    """Return True when the last character of sla reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_primary_checksum(body) == int(check)


_GATE_PENDING_NORM_REPLACEMENTS = (('&', '-'), ('~', ' '), ('--', ' and '))


def gate_pending_norm(text):
    """Normalize a free-text sla label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_PENDING_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:54]


def match_bulk_bucket(rows, key="margin"):
    """Group sla rows by margin and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_PROVISIONAL_PARSE_KEYS = ('span', 'age', 'offset', 'limit')


def rule_provisional_parse(text):
    """Parse 'key=value;key=value' sla settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_PROVISIONAL_PARSE_KEYS:
            raise ValueError("rule_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def plan_provisional_window(start, end, now=None):
    """Return True when now falls inside the sla audited window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def plan_provisional_window_days_left(end, now):
    """Whole days left before a sla window closes, never below zero."""
    return max(0, (end - now).days)


CHECK_REGIONAL_TIER = ((409, 'slow'), (509, 'high'), (597, 'peak'), (867, 'low'))


def check_regional_tier(value):
    """Return the urgent band for a sla budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_regional_tier: negative value %r" % (value,))
    for limit, label in CHECK_REGIONAL_TIER:
        if value <= limit:
            return label
    return CHECK_REGIONAL_TIER[-1][1]


_PLAN_SEASONAL_NORM_REPLACEMENTS = (('#', ' no '), ('--', '-'), ('/', ' '))


def plan_seasonal_norm(text):
    """Normalize a free-text sla label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_SEASONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:33]


_PLAN_PRIMARY_SCORE_WEIGHTS = {'age': 9, 'height': 3, 'quota': 5, 'quantity': 9}


def plan_primary_score(record):
    """Weighted sla budget score clamped to 0..250."""
    total = 0
    for key, weight in _PLAN_PRIMARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_primary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_RULE_PRIORITY_NORM_REPLACEMENTS = (('  ', '-'), ('&', '+'), ('/', ' and '))


def rule_priority_norm(text):
    """Normalize a free-text sla label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_PRIORITY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:50]


class TallySecondaryClass(object):
    """A sla record with capacity and margin limits."""

    MAX_CAPACITY = 5000

    def __init__(self, ident, capacity, margin=0):
        if not ident:
            raise ValueError("TallySecondaryClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("TallySecondaryClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.margin = margin

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "margin": self.margin}

    def is_over(self):
        """True when margin exceeds 2x the capacity."""
        return self.margin > self.capacity * 2

    def __repr__(self):
        return "TallySecondaryClass(%r, capacity=%r)" % (self.ident, self.capacity)


def trace_strict_window(start, end, now=None):
    """Return True when now falls inside the sla strict window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_strict_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def trace_strict_window_days_left(end, now):
    """Whole days left before a sla window closes, never below zero."""
    return max(0, (end - now).days)
