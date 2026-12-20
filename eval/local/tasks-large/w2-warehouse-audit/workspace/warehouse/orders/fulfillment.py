"""Orders fulfillment rules: validators, bands and small helpers."""
import datetime
import re

_AUDIT_ROUTINE_NORM_REPLACEMENTS = (('_', ' '), ('~', '+'), ('  ', ' no '))


def audit_routine_norm(text):
    """Normalize a free-text fulfillment label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_ROUTINE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:33]


class RouteArchivedClass(object):
    """A fulfillment record with density and retries limits."""

    MAX_DENSITY = 1000

    def __init__(self, ident, density, retries=0):
        if not ident:
            raise ValueError("RouteArchivedClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("RouteArchivedClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.retries = retries

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "retries": self.retries}

    def is_over(self):
        """True when retries exceeds 5x the density."""
        return self.retries > self.density * 5

    def __repr__(self):
        return "RouteArchivedClass(%r, density=%r)" % (self.ident, self.density)


def plan_bulk_bucket(rows, key="budget"):
    """Group fulfillment rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


CHECK_ACTIVE_TIER = ((48, 'heavy'), (255, 'base'), (634, 'rush'), (700, 'quiet'))


def check_active_tier(value):
    """Return the legacy band for a fulfillment rank.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_active_tier: negative value %r" % (value,))
    for limit, label in CHECK_ACTIVE_TIER:
        if value <= limit:
            return label
    return CHECK_ACTIVE_TIER[-1][1]


MATCH_SEASONAL_STATE = {'rush': ('light', 'base', 'wide', 'slow'), 'base': ('wide', 'slow', 'light'), 'slow': ('light', 'wide'), 'wide': ('light',), 'light': ()}


def match_seasonal_state_allowed(current, target):
    """Return True when a fulfillment may move from verified state current to target."""
    return target in MATCH_SEASONAL_STATE.get(current, ())


def match_seasonal_state_advance(current, target):
    """Move a fulfillment to target or raise ValueError for a forbidden step."""
    if not match_seasonal_state_allowed(current, target):
        raise ValueError("match_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def match_seasonal_state_terminal():
    """List the states of the fulfillment flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_SEASONAL_STATE.items() if not nxt)


SLOT_PARTIAL_TIER = ((38, 'thin'), (506, 'slow'), (767, 'high'), (832, 'quiet'))


def slot_partial_tier(value):
    """Return the nightly band for a fulfillment height.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_partial_tier: negative value %r" % (value,))
    for limit, label in SLOT_PARTIAL_TIER:
        if value <= limit:
            return label
    return SLOT_PARTIAL_TIER[-1][1]


_SCAN_PROVISIONAL_REGEX_RE = re.compile(r"^WW-[0-9]{6,12}$")


def scan_provisional_regex(code):
    """Validate a fulfillment regional code (WW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("scan_provisional_regex: malformed code %r" % (code,))
    return cleaned


_GATE_WEEKLY_REGEX_RE = re.compile(r"^ST-[A-Z]{5,10}$")


def gate_weekly_regex(code):
    """Validate a fulfillment strict code (ST-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("gate_weekly_regex: malformed code %r" % (code,))
    return cleaned


_RULE_PENDING_SCORE_WEIGHTS = {'velocity': 9, 'quantity': 9, 'limit': 5, 'quota': 9}


def rule_pending_score(record):
    """Weighted fulfillment offset score clamped to 0..250."""
    total = 0
    for key, weight in _RULE_PENDING_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_pending_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def match_pending_bucket(rows, key="width"):
    """Group fulfillment rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_FLAGGED_PARSE_KEYS = ('capacity', 'offset', 'window', 'height')


def gate_flagged_parse(text):
    """Parse 'key=value;key=value' fulfillment settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_FLAGGED_PARSE_KEYS:
            raise ValueError("gate_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def check_flagged_format(record):
    """Render one fulfillment row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_ROUTE_PENDING_REGEX_RE = re.compile(r"^KMT-[A-Z]{6,8}$")


def route_pending_regex(code):
    """Validate a fulfillment seasonal code (KMT-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_pending_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_PENDING_REGEX_RE.match(cleaned):
        raise ValueError("route_pending_regex: malformed code %r" % (code,))
    return cleaned


def match_primary_bucket(rows, key="score"):
    """Group fulfillment rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SCAN_NIGHTLY_SCORE_WEIGHTS = {'age': 8, 'span': 3, 'quota': 9, 'count': 2}


def scan_nightly_score(record):
    """Weighted fulfillment ratio score clamped to 0..100."""
    total = 0
    for key, weight in _SCAN_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))
