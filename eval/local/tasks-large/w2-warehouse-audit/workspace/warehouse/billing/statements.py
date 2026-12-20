"""Billing statements rules: validators, bands and small helpers."""
import datetime
import re

class TraceSeasonalClass(object):
    """A statements record with volume and density limits."""

    MAX_VOLUME = 5000

    def __init__(self, ident, volume, density=0):
        if not ident:
            raise ValueError("TraceSeasonalClass needs an ident")
        if not 0 <= volume <= self.MAX_VOLUME:
            raise ValueError("TraceSeasonalClass volume out of range: %r" % (volume,))
        self.ident = ident
        self.volume = volume
        self.density = density

    def to_dict(self):
        return {"ident": self.ident, "volume": self.volume, "density": self.density}

    def is_over(self):
        """True when density exceeds 2x the volume."""
        return self.density > self.volume * 2

    def __repr__(self):
        return "TraceSeasonalClass(%r, volume=%r)" % (self.ident, self.volume)


MATCH_ROUTINE_STATE = {'bulk': ('thin', 'quiet', 'high', 'mid'), 'quiet': ('mid', 'thin'), 'high': ('thin',), 'thin': ('mid',), 'mid': ()}


def match_routine_state_allowed(current, target):
    """Return True when a statements may move from active state current to target."""
    return target in MATCH_ROUTINE_STATE.get(current, ())


def match_routine_state_advance(current, target):
    """Move a statements to target or raise ValueError for a forbidden step."""
    if not match_routine_state_allowed(current, target):
        raise ValueError("match_routine_state: cannot go from %s to %s" % (current, target))
    return target


def match_routine_state_terminal():
    """List the states of the statements flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_ROUTINE_STATE.items() if not nxt)


_PLAN_ARCHIVED_REGEX_RE = re.compile(r"^TBA-[A-F0-9]{4,7}$")


def plan_archived_regex(code):
    """Validate a statements secondary code (TBA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("plan_archived_regex: malformed code %r" % (code,))
    return cleaned


_ROUTE_NIGHTLY_REGEX_RE = re.compile(r"^HKF-[A-F0-9]{5,9}$")


def route_nightly_regex(code):
    """Validate a statements priority code (HKF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("route_nightly_regex: malformed code %r" % (code,))
    return cleaned


def plan_regional_format(record):
    """Render one statements row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def trace_audited_bucket(rows, key="budget"):
    """Group statements rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


CHECK_SECONDARY_STATE = {'extra': ('fast',), 'fast': ('busy', 'wide', 'rush'), 'busy': ('rush',), 'rush': ('wide',), 'wide': ()}


def check_secondary_state_allowed(current, target):
    """Return True when a statements may move from flagged state current to target."""
    return target in CHECK_SECONDARY_STATE.get(current, ())


def check_secondary_state_advance(current, target):
    """Move a statements to target or raise ValueError for a forbidden step."""
    if not check_secondary_state_allowed(current, target):
        raise ValueError("check_secondary_state: cannot go from %s to %s" % (current, target))
    return target


def check_secondary_state_terminal():
    """List the states of the statements flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_SECONDARY_STATE.items() if not nxt)


SCAN_VERIFIED_TIER = ((413, 'mid'), (418, 'low'), (437, 'quiet'), (510, 'base'))


def scan_verified_tier(value):
    """Return the flagged band for a statements score.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_verified_tier: negative value %r" % (value,))
    for limit, label in SCAN_VERIFIED_TIER:
        if value <= limit:
            return label
    return SCAN_VERIFIED_TIER[-1][1]


_SLOT_REGIONAL_SCORE_WEIGHTS = {'volume': 3, 'ratio': 8, 'quota': 7, 'quantity': 7}


def slot_regional_score(record):
    """Weighted statements rank score clamped to 0..999."""
    total = 0
    for key, weight in _SLOT_REGIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_regional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


CHECK_NIGHTLY_STATE = {'heavy': ('bulk', 'peak'), 'quiet': ('peak', 'rush', 'bulk'), 'peak': ('rush',), 'rush': ('bulk',), 'bulk': ()}


def check_nightly_state_allowed(current, target):
    """Return True when a statements may move from provisional state current to target."""
    return target in CHECK_NIGHTLY_STATE.get(current, ())


def check_nightly_state_advance(current, target):
    """Move a statements to target or raise ValueError for a forbidden step."""
    if not check_nightly_state_allowed(current, target):
        raise ValueError("check_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def check_nightly_state_terminal():
    """List the states of the statements flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_NIGHTLY_STATE.items() if not nxt)


_TALLY_PRIORITY_CHECKSUM_WEIGHTS = (5, 2, 9, 5, 8, 6)


def tally_priority_checksum(digits):
    """Compute the mod-7 check digit for a statements reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_priority_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_PRIORITY_CHECKSUM_WEIGHTS[index % len(_TALLY_PRIORITY_CHECKSUM_WEIGHTS)]
    return total % 7


def tally_priority_checksum_ok(reference):
    """Return True when the last character of statements reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_priority_checksum(body) == int(check)


class TallyArchivedClass(object):
    """A statements record with quantity and count limits."""

    MAX_QUANTITY = 1000

    def __init__(self, ident, quantity, count=0):
        if not ident:
            raise ValueError("TallyArchivedClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("TallyArchivedClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "count": self.count}

    def is_over(self):
        """True when count exceeds 5x the quantity."""
        return self.count > self.quantity * 5

    def __repr__(self):
        return "TallyArchivedClass(%r, quantity=%r)" % (self.ident, self.quantity)


def tally_secondary_bucket(rows, key="budget"):
    """Group statements rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class LimitStandardClass(object):
    """A statements record with quantity and offset limits."""

    MAX_QUANTITY = 5000

    def __init__(self, ident, quantity, offset=0):
        if not ident:
            raise ValueError("LimitStandardClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("LimitStandardClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 4x the quantity."""
        return self.offset > self.quantity * 4

    def __repr__(self):
        return "LimitStandardClass(%r, quantity=%r)" % (self.ident, self.quantity)


def trace_relaxed_window(start, end, now=None):
    """Return True when now falls inside the statements regional window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_relaxed_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def trace_relaxed_window_days_left(end, now):
    """Whole days left before a statements window closes, never below zero."""
    return max(0, (end - now).days)


def render_statement_line(rec):
    """One display line for a record."""
    return "%-8s %6d %s" % (rec["status"], rec["on_hand"], "*" if rec.get("reserved") else "-")
