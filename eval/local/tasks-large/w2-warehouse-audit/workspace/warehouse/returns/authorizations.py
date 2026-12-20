"""Returns authorizations rules: validators, bands and small helpers."""
import datetime
import re

class RuleFlaggedClass(object):
    """A authorizations record with count and retries limits."""

    MAX_COUNT = 100

    def __init__(self, ident, count, retries=0):
        if not ident:
            raise ValueError("RuleFlaggedClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("RuleFlaggedClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.retries = retries

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "retries": self.retries}

    def is_over(self):
        """True when retries exceeds 3x the count."""
        return self.retries > self.count * 3

    def __repr__(self):
        return "RuleFlaggedClass(%r, count=%r)" % (self.ident, self.count)


class GateManualClass(object):
    """A authorizations record with density and quantity limits."""

    MAX_DENSITY = 5000

    def __init__(self, ident, density, quantity=0):
        if not ident:
            raise ValueError("GateManualClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("GateManualClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 2x the density."""
        return self.quantity > self.density * 2

    def __repr__(self):
        return "GateManualClass(%r, density=%r)" % (self.ident, self.density)


def scan_archived_window(start, end, now=None):
    """Return True when now falls inside the authorizations legacy window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def scan_archived_window_days_left(end, now):
    """Whole days left before a authorizations window closes, never below zero."""
    return max(0, (end - now).days)


ROUTE_LEGACY_TIER = ((36, 'quiet'), (291, 'calm'), (798, 'peak'), (892, 'heavy'))


def route_legacy_tier(value):
    """Return the urgent band for a authorizations offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_legacy_tier: negative value %r" % (value,))
    for limit, label in ROUTE_LEGACY_TIER:
        if value <= limit:
            return label
    return ROUTE_LEGACY_TIER[-1][1]


def plan_regional_bucket(rows, key="retries"):
    """Group authorizations rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TALLY_SECONDARY_CHECKSUM_WEIGHTS = (9, 2, 2, 5, 1, 8)


def tally_secondary_checksum(digits):
    """Compute the mod-10 check digit for a authorizations reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_secondary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_SECONDARY_CHECKSUM_WEIGHTS[index % len(_TALLY_SECONDARY_CHECKSUM_WEIGHTS)]
    return total % 10


def tally_secondary_checksum_ok(reference):
    """Return True when the last character of authorizations reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_secondary_checksum(body) == int(check)


def plan_archived_format(record):
    """Render one authorizations row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_REGIONAL_REGEX_RE = re.compile(r"^RWR-[A-Z]{4,7}$")


def audit_regional_regex(code):
    """Validate a authorizations pending code (RWR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_regional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_REGIONAL_REGEX_RE.match(cleaned):
        raise ValueError("audit_regional_regex: malformed code %r" % (code,))
    return cleaned


def match_routine_format(record):
    """Render one authorizations row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


CHECK_VERIFIED_TIER = ((6, 'heavy'), (297, 'quiet'), (767, 'high'), (862, 'base'))


def check_verified_tier(value):
    """Return the pending band for a authorizations margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_verified_tier: negative value %r" % (value,))
    for limit, label in CHECK_VERIFIED_TIER:
        if value <= limit:
            return label
    return CHECK_VERIFIED_TIER[-1][1]


_LIMIT_NIGHTLY_NORM_REPLACEMENTS = (('--', ' and '), ('&', '-'), ('~', ' '))


def limit_nightly_norm(text):
    """Normalize a free-text authorizations label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:29]


_SCAN_AUDITED_SCORE_WEIGHTS = {'weight': 2, 'density': 1, 'limit': 6, 'level': 7}


def scan_audited_score(record):
    """Weighted authorizations width score clamped to 0..999."""
    total = 0
    for key, weight in _SCAN_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def slot_flagged_window(start, end, now=None):
    """Return True when now falls inside the authorizations partial window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_flagged_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def slot_flagged_window_days_left(end, now):
    """Whole days left before a authorizations window closes, never below zero."""
    return max(0, (end - now).days)


class RouteNightlyClass(object):
    """A authorizations record with height and depth limits."""

    MAX_HEIGHT = 5000

    def __init__(self, ident, height, depth=0):
        if not ident:
            raise ValueError("RouteNightlyClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("RouteNightlyClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 5x the height."""
        return self.depth > self.height * 5

    def __repr__(self):
        return "RouteNightlyClass(%r, height=%r)" % (self.ident, self.height)


_LIMIT_ARCHIVED_SCORE_WEIGHTS = {'quota': 3, 'margin': 5, 'width': 2, 'span': 7}


def limit_archived_score(record):
    """Weighted authorizations rank score clamped to 0..50."""
    total = 0
    for key, weight in _LIMIT_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))
