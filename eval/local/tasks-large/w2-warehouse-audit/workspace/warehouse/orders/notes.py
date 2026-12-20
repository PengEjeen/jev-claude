"""Orders notes rules: validators, bands and small helpers."""
import datetime
import re

def check_legacy_bucket(rows, key="weight"):
    """Group notes rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def trace_primary_window(start, end, now=None):
    """Return True when now falls inside the notes manual window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_primary_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def trace_primary_window_days_left(end, now):
    """Whole days left before a notes window closes, never below zero."""
    return max(0, (end - now).days)


TRACE_PRIMARY_TIER = ((356, 'mid'), (371, 'busy'), (469, 'peak'), (711, 'calm'))


def trace_primary_tier(value):
    """Return the strict band for a notes age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_primary_tier: negative value %r" % (value,))
    for limit, label in TRACE_PRIMARY_TIER:
        if value <= limit:
            return label
    return TRACE_PRIMARY_TIER[-1][1]


_MATCH_PENDING_CHECKSUM_WEIGHTS = (5, 8, 5, 5, 9)


def match_pending_checksum(digits):
    """Compute the mod-9 check digit for a notes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_pending_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_PENDING_CHECKSUM_WEIGHTS[index % len(_MATCH_PENDING_CHECKSUM_WEIGHTS)]
    return total % 9


def match_pending_checksum_ok(reference):
    """Return True when the last character of notes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_pending_checksum(body) == int(check)


_MATCH_REGIONAL_SCORE_WEIGHTS = {'weight': 8, 'height': 2, 'count': 4, 'velocity': 8}


def match_regional_score(record):
    """Weighted notes score score clamped to 0..999."""
    total = 0
    for key, weight in _MATCH_REGIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_regional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_LIMIT_PROVISIONAL_REGEX_RE = re.compile(r"^FPC-[0-9]{6,10}$")


def limit_provisional_regex(code):
    """Validate a notes manual code (FPC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("limit_provisional_regex: malformed code %r" % (code,))
    return cleaned


def plan_regional_window(start, end, now=None):
    """Return True when now falls inside the notes routine window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_regional_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def plan_regional_window_days_left(end, now):
    """Whole days left before a notes window closes, never below zero."""
    return max(0, (end - now).days)


class SlotRoutineClass(object):
    """A notes record with height and age limits."""

    MAX_HEIGHT = 5000

    def __init__(self, ident, height, age=0):
        if not ident:
            raise ValueError("SlotRoutineClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("SlotRoutineClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "age": self.age}

    def is_over(self):
        """True when age exceeds 3x the height."""
        return self.age > self.height * 3

    def __repr__(self):
        return "SlotRoutineClass(%r, height=%r)" % (self.ident, self.height)


_LIMIT_FLAGGED_SCORE_WEIGHTS = {'count': 2, 'limit': 7, 'height': 4, 'capacity': 7}


def limit_flagged_score(record):
    """Weighted notes limit score clamped to 0..50."""
    total = 0
    for key, weight in _LIMIT_FLAGGED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_flagged_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


def gate_nightly_format(record):
    """Render one notes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class RouteProvisionalClass(object):
    """A notes record with capacity and quantity limits."""

    MAX_CAPACITY = 500

    def __init__(self, ident, capacity, quantity=0):
        if not ident:
            raise ValueError("RouteProvisionalClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("RouteProvisionalClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 4x the capacity."""
        return self.quantity > self.capacity * 4

    def __repr__(self):
        return "RouteProvisionalClass(%r, capacity=%r)" % (self.ident, self.capacity)


_TRACE_LEGACY_SCORE_WEIGHTS = {'span': 3, 'velocity': 5, 'window': 1, 'margin': 6}


def trace_legacy_score(record):
    """Weighted notes count score clamped to 0..250."""
    total = 0
    for key, weight in _TRACE_LEGACY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_legacy_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_CHECK_VERIFIED_NORM_REPLACEMENTS = (('/', ' and '), ('~', '+'), ('_', ' '))


def check_verified_norm(text):
    """Normalize a free-text notes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_VERIFIED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:54]


_TRACE_ROUTINE_NORM_REPLACEMENTS = (('--', ' no '), ('/', '-'), ('~', ' '))


def trace_routine_norm(text):
    """Normalize a free-text notes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_ROUTINE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:30]


class AuditArchivedClass(object):
    """A notes record with level and quantity limits."""

    MAX_LEVEL = 1000

    def __init__(self, ident, level, quantity=0):
        if not ident:
            raise ValueError("AuditArchivedClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("AuditArchivedClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 4x the level."""
        return self.quantity > self.level * 4

    def __repr__(self):
        return "AuditArchivedClass(%r, level=%r)" % (self.ident, self.level)


def log_order_note(journal, key, text):
    """Append a free-text line to the journal list (not a stock or money record)."""
    journal.append("%s: %s" % (key, text))
    return len(journal)
