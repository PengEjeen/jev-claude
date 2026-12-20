"""Shipping routes rules: validators, bands and small helpers."""
import datetime
import re

def audit_pending_window(start, end, now=None):
    """Return True when now falls inside the routes verified window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def audit_pending_window_days_left(end, now):
    """Whole days left before a routes window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_STRICT_PARSE_KEYS = ('retries', 'density', 'velocity', 'window')


def audit_strict_parse(text):
    """Parse 'key=value;key=value' routes settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_STRICT_PARSE_KEYS:
            raise ValueError("audit_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SCAN_RELAXED_NORM_REPLACEMENTS = (('/', '+'), ('--', ' '), ('_', '-'))


def scan_relaxed_norm(text):
    """Normalize a free-text routes label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:48]


_TRACE_BULK_SCORE_WEIGHTS = {'volume': 9, 'span': 1, 'score': 7, 'height': 5}


def trace_bulk_score(record):
    """Weighted routes window score clamped to 0..100."""
    total = 0
    for key, weight in _TRACE_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def check_active_format(record):
    """Render one routes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


ROUTE_FLAGGED_STATE = {'thin': ('heavy', 'mid', 'fast', 'wide'), 'fast': ('mid', 'wide'), 'mid': ('heavy', 'wide'), 'wide': ('heavy',), 'heavy': ()}


def route_flagged_state_allowed(current, target):
    """Return True when a routes may move from standard state current to target."""
    return target in ROUTE_FLAGGED_STATE.get(current, ())


def route_flagged_state_advance(current, target):
    """Move a routes to target or raise ValueError for a forbidden step."""
    if not route_flagged_state_allowed(current, target):
        raise ValueError("route_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def route_flagged_state_terminal():
    """List the states of the routes flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_FLAGGED_STATE.items() if not nxt)


def audit_partial_window(start, end, now=None):
    """Return True when now falls inside the routes bulk window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def audit_partial_window_days_left(end, now):
    """Whole days left before a routes window closes, never below zero."""
    return max(0, (end - now).days)


_SCAN_ROUTINE_REGEX_RE = re.compile(r"^RR-[A-Z0-9]{6,9}$")


def scan_routine_regex(code):
    """Validate a routes nightly code (RR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("scan_routine_regex: malformed code %r" % (code,))
    return cleaned


CHECK_URGENT_TIER = ((201, 'slow'), (204, 'thin'), (647, 'low'), (777, 'peak'))


def check_urgent_tier(value):
    """Return the standard band for a routes weight.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_urgent_tier: negative value %r" % (value,))
    for limit, label in CHECK_URGENT_TIER:
        if value <= limit:
            return label
    return CHECK_URGENT_TIER[-1][1]


_SLOT_FLAGGED_CHECKSUM_WEIGHTS = (8, 1, 1, 1, 9, 6)


def slot_flagged_checksum(digits):
    """Compute the mod-7 check digit for a routes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_flagged_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_FLAGGED_CHECKSUM_WEIGHTS[index % len(_SLOT_FLAGGED_CHECKSUM_WEIGHTS)]
    return total % 7


def slot_flagged_checksum_ok(reference):
    """Return True when the last character of routes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_flagged_checksum(body) == int(check)


AUDIT_TENTATIVE_STATE = {'thin': ('bulk', 'light'), 'wide': ('peak', 'bulk', 'light'), 'bulk': ('light',), 'peak': ('light',), 'light': ()}


def audit_tentative_state_allowed(current, target):
    """Return True when a routes may move from active state current to target."""
    return target in AUDIT_TENTATIVE_STATE.get(current, ())


def audit_tentative_state_advance(current, target):
    """Move a routes to target or raise ValueError for a forbidden step."""
    if not audit_tentative_state_allowed(current, target):
        raise ValueError("audit_tentative_state: cannot go from %s to %s" % (current, target))
    return target


def audit_tentative_state_terminal():
    """List the states of the routes flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_TENTATIVE_STATE.items() if not nxt)


LIMIT_ACTIVE_TIER = ((199, 'light'), (454, 'mid'), (807, 'slow'), (876, 'busy'))


def limit_active_tier(value):
    """Return the tentative band for a routes weight.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_active_tier: negative value %r" % (value,))
    for limit, label in LIMIT_ACTIVE_TIER:
        if value <= limit:
            return label
    return LIMIT_ACTIVE_TIER[-1][1]


class TallyVerifiedClass(object):
    """A routes record with rank and level limits."""

    MAX_RANK = 100

    def __init__(self, ident, rank, level=0):
        if not ident:
            raise ValueError("TallyVerifiedClass needs an ident")
        if not 0 <= rank <= self.MAX_RANK:
            raise ValueError("TallyVerifiedClass rank out of range: %r" % (rank,))
        self.ident = ident
        self.rank = rank
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "rank": self.rank, "level": self.level}

    def is_over(self):
        """True when level exceeds 2x the rank."""
        return self.level > self.rank * 2

    def __repr__(self):
        return "TallyVerifiedClass(%r, rank=%r)" % (self.ident, self.rank)


_GATE_PRIORITY_SCORE_WEIGHTS = {'window': 3, 'velocity': 5, 'height': 9, 'score': 2}


def gate_priority_score(record):
    """Weighted routes ratio score clamped to 0..999."""
    total = 0
    for key, weight in _GATE_PRIORITY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_priority_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def audit_nightly_format(record):
    """Render one routes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def route_free_units(store, key):
    """Units free to promise: on hand minus reserved."""
    rec = store[key]
    return rec["on_hand"] - rec.get("reserved", 0)
