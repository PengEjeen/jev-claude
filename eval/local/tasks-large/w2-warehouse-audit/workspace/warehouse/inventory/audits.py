"""Inventory audits rules: validators, bands and small helpers."""
import datetime
import re

CHECK_REGIONAL_STATE = {'peak': ('high', 'thin', 'light', 'quiet'), 'quiet': ('thin',), 'high': ('light',), 'thin': ('light',), 'light': ()}


def check_regional_state_allowed(current, target):
    """Return True when a audits may move from regional state current to target."""
    return target in CHECK_REGIONAL_STATE.get(current, ())


def check_regional_state_advance(current, target):
    """Move a audits to target or raise ValueError for a forbidden step."""
    if not check_regional_state_allowed(current, target):
        raise ValueError("check_regional_state: cannot go from %s to %s" % (current, target))
    return target


def check_regional_state_terminal():
    """List the states of the audits flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_REGIONAL_STATE.items() if not nxt)


_PLAN_SEASONAL_REGEX_RE = re.compile(r"^EFJ-[A-Z]{4,6}$")


def plan_seasonal_regex(code):
    """Validate a audits active code (EFJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_seasonal_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_SEASONAL_REGEX_RE.match(cleaned):
        raise ValueError("plan_seasonal_regex: malformed code %r" % (code,))
    return cleaned


GATE_TENTATIVE_TIER = ((83, 'low'), (416, 'busy'), (522, 'high'), (584, 'heavy'))


def gate_tentative_tier(value):
    """Return the priority band for a audits capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_tentative_tier: negative value %r" % (value,))
    for limit, label in GATE_TENTATIVE_TIER:
        if value <= limit:
            return label
    return GATE_TENTATIVE_TIER[-1][1]


def rule_weekly_format(record):
    """Render one audits row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def rule_flagged_bucket(rows, key="ratio"):
    """Group audits rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_LIMIT_STANDARD_REGEX_RE = re.compile(r"^HNK-[A-Z0-9]{3,7}$")


def limit_standard_regex(code):
    """Validate a audits provisional code (HNK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("limit_standard_regex: malformed code %r" % (code,))
    return cleaned


def route_nightly_format(record):
    """Render one audits row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_ROUTE_ROUTINE_PARSE_KEYS = ('height', 'limit', 'margin', 'retries')


def route_routine_parse(text):
    """Parse 'key=value;key=value' audits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_ROUTINE_PARSE_KEYS:
            raise ValueError("route_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def match_provisional_format(record):
    """Render one audits row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TRACE_STRICT_STATE = {'base': ('calm', 'bulk'), 'calm': ('quiet', 'bulk'), 'bulk': ('peak',), 'peak': ('quiet',), 'quiet': ()}


def trace_strict_state_allowed(current, target):
    """Return True when a audits may move from manual state current to target."""
    return target in TRACE_STRICT_STATE.get(current, ())


def trace_strict_state_advance(current, target):
    """Move a audits to target or raise ValueError for a forbidden step."""
    if not trace_strict_state_allowed(current, target):
        raise ValueError("trace_strict_state: cannot go from %s to %s" % (current, target))
    return target


def trace_strict_state_terminal():
    """List the states of the audits flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_STRICT_STATE.items() if not nxt)


_TRACE_WEEKLY_CHECKSUM_WEIGHTS = (1, 2, 5, 9, 3, 6)


def trace_weekly_checksum(digits):
    """Compute the mod-10 check digit for a audits reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_weekly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_WEEKLY_CHECKSUM_WEIGHTS[index % len(_TRACE_WEEKLY_CHECKSUM_WEIGHTS)]
    return total % 10


def trace_weekly_checksum_ok(reference):
    """Return True when the last character of audits reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_weekly_checksum(body) == int(check)


def plan_bulk_window(start, end, now=None):
    """Return True when now falls inside the audits archived window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def plan_bulk_window_days_left(end, now):
    """Whole days left before a audits window closes, never below zero."""
    return max(0, (end - now).days)


_SCAN_SEASONAL_PARSE_KEYS = ('quantity', 'velocity', 'level', 'limit')


def scan_seasonal_parse(text):
    """Parse 'key=value;key=value' audits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_SEASONAL_PARSE_KEYS:
            raise ValueError("scan_seasonal_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def tally_legacy_bucket(rows, key="count"):
    """Group audits rows by count and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class CheckPriorityClass(object):
    """A audits record with density and velocity limits."""

    MAX_DENSITY = 100

    def __init__(self, ident, density, velocity=0):
        if not ident:
            raise ValueError("CheckPriorityClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("CheckPriorityClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 3x the density."""
        return self.velocity > self.density * 3

    def __repr__(self):
        return "CheckPriorityClass(%r, density=%r)" % (self.ident, self.density)
