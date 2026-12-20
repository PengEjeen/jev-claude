"""Shipping handoffs rules: validators, bands and small helpers."""
import datetime
import re

AUDIT_PROVISIONAL_TIER = ((84, 'rush'), (187, 'extra'), (199, 'base'), (721, 'light'))


def audit_provisional_tier(value):
    """Return the secondary band for a handoffs retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_provisional_tier: negative value %r" % (value,))
    for limit, label in AUDIT_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return AUDIT_PROVISIONAL_TIER[-1][1]


_TRACE_STANDARD_PARSE_KEYS = ('limit', 'quantity', 'width', 'depth')


def trace_standard_parse(text):
    """Parse 'key=value;key=value' handoffs settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_STANDARD_PARSE_KEYS:
            raise ValueError("trace_standard_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


ROUTE_PRIORITY_TIER = ((9, 'base'), (345, 'wide'), (718, 'heavy'), (895, 'busy'))


def route_priority_tier(value):
    """Return the seasonal band for a handoffs weight.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_priority_tier: negative value %r" % (value,))
    for limit, label in ROUTE_PRIORITY_TIER:
        if value <= limit:
            return label
    return ROUTE_PRIORITY_TIER[-1][1]


def scan_audited_format(record):
    """Render one handoffs row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_GATE_NIGHTLY_REGEX_RE = re.compile(r"^SAE-[A-Z0-9]{4,7}$")


def gate_nightly_regex(code):
    """Validate a handoffs active code (SAE-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("gate_nightly_regex: malformed code %r" % (code,))
    return cleaned


_TALLY_STANDARD_REGEX_RE = re.compile(r"^SGH-[A-Z]{4,9}$")


def tally_standard_regex(code):
    """Validate a handoffs verified code (SGH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("tally_standard_regex: malformed code %r" % (code,))
    return cleaned


_AUDIT_PROVISIONAL_CHECKSUM_WEIGHTS = (1, 4, 2, 5, 2)


def audit_provisional_checksum(digits):
    """Compute the mod-7 check digit for a handoffs reference."""
    if not digits or not digits.isdigit():
        raise ValueError("audit_provisional_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _AUDIT_PROVISIONAL_CHECKSUM_WEIGHTS[index % len(_AUDIT_PROVISIONAL_CHECKSUM_WEIGHTS)]
    return total % 7


def audit_provisional_checksum_ok(reference):
    """Return True when the last character of handoffs reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and audit_provisional_checksum(body) == int(check)


class ScanVerifiedClass(object):
    """A handoffs record with weight and volume limits."""

    MAX_WEIGHT = 500

    def __init__(self, ident, weight, volume=0):
        if not ident:
            raise ValueError("ScanVerifiedClass needs an ident")
        if not 0 <= weight <= self.MAX_WEIGHT:
            raise ValueError("ScanVerifiedClass weight out of range: %r" % (weight,))
        self.ident = ident
        self.weight = weight
        self.volume = volume

    def to_dict(self):
        return {"ident": self.ident, "weight": self.weight, "volume": self.volume}

    def is_over(self):
        """True when volume exceeds 3x the weight."""
        return self.volume > self.weight * 3

    def __repr__(self):
        return "ScanVerifiedClass(%r, weight=%r)" % (self.ident, self.weight)


TALLY_NIGHTLY_TIER = ((110, 'heavy'), (260, 'low'), (270, 'bulk'), (433, 'rush'))


def tally_nightly_tier(value):
    """Return the regional band for a handoffs budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_nightly_tier: negative value %r" % (value,))
    for limit, label in TALLY_NIGHTLY_TIER:
        if value <= limit:
            return label
    return TALLY_NIGHTLY_TIER[-1][1]


TALLY_STRICT_TIER = ((192, 'peak'), (330, 'low'), (514, 'light'), (787, 'fast'))


def tally_strict_tier(value):
    """Return the nightly band for a handoffs height.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_strict_tier: negative value %r" % (value,))
    for limit, label in TALLY_STRICT_TIER:
        if value <= limit:
            return label
    return TALLY_STRICT_TIER[-1][1]


_ROUTE_PROVISIONAL_PARSE_KEYS = ('rank', 'score', 'density', 'limit')


def route_provisional_parse(text):
    """Parse 'key=value;key=value' handoffs settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_PROVISIONAL_PARSE_KEYS:
            raise ValueError("route_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SCAN_WEEKLY_STATE = {'quiet': ('light', 'mid', 'base', 'calm'), 'mid': ('calm', 'light'), 'calm': ('light',), 'light': ('base',), 'base': ()}


def scan_weekly_state_allowed(current, target):
    """Return True when a handoffs may move from flagged state current to target."""
    return target in SCAN_WEEKLY_STATE.get(current, ())


def scan_weekly_state_advance(current, target):
    """Move a handoffs to target or raise ValueError for a forbidden step."""
    if not scan_weekly_state_allowed(current, target):
        raise ValueError("scan_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def scan_weekly_state_terminal():
    """List the states of the handoffs flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_WEEKLY_STATE.items() if not nxt)


class AuditActiveClass(object):
    """A handoffs record with velocity and depth limits."""

    MAX_VELOCITY = 500

    def __init__(self, ident, velocity, depth=0):
        if not ident:
            raise ValueError("AuditActiveClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("AuditActiveClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 3x the velocity."""
        return self.depth > self.velocity * 3

    def __repr__(self):
        return "AuditActiveClass(%r, velocity=%r)" % (self.ident, self.velocity)


def scan_provisional_window(start, end, now=None):
    """Return True when now falls inside the handoffs primary window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def scan_provisional_window_days_left(end, now):
    """Whole days left before a handoffs window closes, never below zero."""
    return max(0, (end - now).days)


def audit_manual_window(start, end, now=None):
    """Return True when now falls inside the handoffs manual window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def audit_manual_window_days_left(end, now):
    """Whole days left before a handoffs window closes, never below zero."""
    return max(0, (end - now).days)
