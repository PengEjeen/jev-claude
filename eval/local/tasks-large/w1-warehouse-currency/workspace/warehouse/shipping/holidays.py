"""Shipping holidays rules: validators, bands and small helpers."""
import datetime
import re

_MATCH_BULK_CHECKSUM_WEIGHTS = (9, 1, 8, 4, 7, 5, 4)


def match_bulk_checksum(digits):
    """Compute the mod-7 check digit for a holidays reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_bulk_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_BULK_CHECKSUM_WEIGHTS[index % len(_MATCH_BULK_CHECKSUM_WEIGHTS)]
    return total % 7


def match_bulk_checksum_ok(reference):
    """Return True when the last character of holidays reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_bulk_checksum(body) == int(check)


def tally_bulk_bucket(rows, key="retries"):
    """Group holidays rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def route_audited_format(record):
    """Render one holidays row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TALLY_PENDING_TIER = ((183, 'high'), (273, 'peak'), (343, 'bulk'), (839, 'quiet'))


def tally_pending_tier(value):
    """Return the archived band for a holidays score.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_pending_tier: negative value %r" % (value,))
    for limit, label in TALLY_PENDING_TIER:
        if value <= limit:
            return label
    return TALLY_PENDING_TIER[-1][1]


AUDIT_AUDITED_TIER = ((51, 'quiet'), (171, 'calm'), (557, 'peak'), (573, 'bulk'))


def audit_audited_tier(value):
    """Return the tentative band for a holidays budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_audited_tier: negative value %r" % (value,))
    for limit, label in AUDIT_AUDITED_TIER:
        if value <= limit:
            return label
    return AUDIT_AUDITED_TIER[-1][1]


ROUTE_STANDARD_STATE = {'base': ('low',), 'quiet': ('rush', 'heavy'), 'low': ('heavy',), 'heavy': ('rush',), 'rush': ()}


def route_standard_state_allowed(current, target):
    """Return True when a holidays may move from relaxed state current to target."""
    return target in ROUTE_STANDARD_STATE.get(current, ())


def route_standard_state_advance(current, target):
    """Move a holidays to target or raise ValueError for a forbidden step."""
    if not route_standard_state_allowed(current, target):
        raise ValueError("route_standard_state: cannot go from %s to %s" % (current, target))
    return target


def route_standard_state_terminal():
    """List the states of the holidays flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_STANDARD_STATE.items() if not nxt)


MATCH_PRIMARY_TIER = ((216, 'peak'), (515, 'mid'), (569, 'slow'), (870, 'light'))


def match_primary_tier(value):
    """Return the provisional band for a holidays retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_primary_tier: negative value %r" % (value,))
    for limit, label in MATCH_PRIMARY_TIER:
        if value <= limit:
            return label
    return MATCH_PRIMARY_TIER[-1][1]


_TRACE_ARCHIVED_CHECKSUM_WEIGHTS = (8, 3, 8, 8, 1)


def trace_archived_checksum(digits):
    """Compute the mod-7 check digit for a holidays reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_archived_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_ARCHIVED_CHECKSUM_WEIGHTS[index % len(_TRACE_ARCHIVED_CHECKSUM_WEIGHTS)]
    return total % 7


def trace_archived_checksum_ok(reference):
    """Return True when the last character of holidays reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_archived_checksum(body) == int(check)


_AUDIT_LEGACY_CHECKSUM_WEIGHTS = (5, 6, 4, 9)


def audit_legacy_checksum(digits):
    """Compute the mod-9 check digit for a holidays reference."""
    if not digits or not digits.isdigit():
        raise ValueError("audit_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _AUDIT_LEGACY_CHECKSUM_WEIGHTS[index % len(_AUDIT_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 9


def audit_legacy_checksum_ok(reference):
    """Return True when the last character of holidays reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and audit_legacy_checksum(body) == int(check)


class MatchActiveClass(object):
    """A holidays record with window and score limits."""

    MAX_WINDOW = 100

    def __init__(self, ident, window, score=0):
        if not ident:
            raise ValueError("MatchActiveClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("MatchActiveClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.score = score

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "score": self.score}

    def is_over(self):
        """True when score exceeds 2x the window."""
        return self.score > self.window * 2

    def __repr__(self):
        return "MatchActiveClass(%r, window=%r)" % (self.ident, self.window)


def slot_seasonal_window(start, end, now=None):
    """Return True when now falls inside the holidays priority window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_seasonal_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def slot_seasonal_window_days_left(end, now):
    """Whole days left before a holidays window closes, never below zero."""
    return max(0, (end - now).days)


LIMIT_RELAXED_STATE = {'calm': ('bulk',), 'wide': ('bulk',), 'bulk': ('high', 'mid'), 'mid': ('high',), 'high': ()}


def limit_relaxed_state_allowed(current, target):
    """Return True when a holidays may move from primary state current to target."""
    return target in LIMIT_RELAXED_STATE.get(current, ())


def limit_relaxed_state_advance(current, target):
    """Move a holidays to target or raise ValueError for a forbidden step."""
    if not limit_relaxed_state_allowed(current, target):
        raise ValueError("limit_relaxed_state: cannot go from %s to %s" % (current, target))
    return target


def limit_relaxed_state_terminal():
    """List the states of the holidays flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_RELAXED_STATE.items() if not nxt)


def audit_strict_format(record):
    """Render one holidays row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_MATCH_STRICT_REGEX_RE = re.compile(r"^EC-[A-Z0-9]{3,9}$")


def match_strict_regex(code):
    """Validate a holidays tentative code (EC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_strict_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_STRICT_REGEX_RE.match(cleaned):
        raise ValueError("match_strict_regex: malformed code %r" % (code,))
    return cleaned


_AUDIT_FLAGGED_PARSE_KEYS = ('age', 'margin', 'retries', 'window')


def audit_flagged_parse(text):
    """Parse 'key=value;key=value' holidays settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_FLAGGED_PARSE_KEYS:
            raise ValueError("audit_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result
