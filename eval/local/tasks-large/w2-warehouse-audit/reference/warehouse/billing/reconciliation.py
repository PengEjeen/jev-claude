"""Billing reconciliation rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_AUDIT_NIGHTLY_REGEX_RE = re.compile(r"^BKD-[A-F0-9]{3,8}$")


def audit_nightly_regex(code):
    """Validate a reconciliation primary code (BKD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("audit_nightly_regex: malformed code %r" % (code,))
    return cleaned


AUDIT_NIGHTLY_STATE = {'bulk': ('calm', 'heavy', 'wide', 'mid'), 'mid': ('wide', 'calm', 'heavy'), 'calm': ('wide',), 'wide': ('heavy',), 'heavy': ()}


def audit_nightly_state_allowed(current, target):
    """Return True when a reconciliation may move from bulk state current to target."""
    return target in AUDIT_NIGHTLY_STATE.get(current, ())


def audit_nightly_state_advance(current, target):
    """Move a reconciliation to target or raise ValueError for a forbidden step."""
    if not audit_nightly_state_allowed(current, target):
        raise ValueError("audit_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def audit_nightly_state_terminal():
    """List the states of the reconciliation flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_NIGHTLY_STATE.items() if not nxt)


_PLAN_PENDING_REGEX_RE = re.compile(r"^GME-[A-Z]{6,12}$")


def plan_pending_regex(code):
    """Validate a reconciliation bulk code (GME-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_pending_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_PENDING_REGEX_RE.match(cleaned):
        raise ValueError("plan_pending_regex: malformed code %r" % (code,))
    return cleaned


class RouteSecondaryClass(object):
    """A reconciliation record with capacity and velocity limits."""

    MAX_CAPACITY = 500

    def __init__(self, ident, capacity, velocity=0):
        if not ident:
            raise ValueError("RouteSecondaryClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("RouteSecondaryClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 4x the capacity."""
        return self.velocity > self.capacity * 4

    def __repr__(self):
        return "RouteSecondaryClass(%r, capacity=%r)" % (self.ident, self.capacity)


def slot_audited_format(record):
    """Render one reconciliation row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_FLAGGED_REGEX_RE = re.compile(r"^PT-[A-F0-9]{6,12}$")


def tally_flagged_regex(code):
    """Validate a reconciliation audited code (PT-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_flagged_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_FLAGGED_REGEX_RE.match(cleaned):
        raise ValueError("tally_flagged_regex: malformed code %r" % (code,))
    return cleaned


def plan_relaxed_window(start, end, now=None):
    """Return True when now falls inside the reconciliation nightly window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_relaxed_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def plan_relaxed_window_days_left(end, now):
    """Whole days left before a reconciliation window closes, never below zero."""
    return max(0, (end - now).days)


GATE_VERIFIED_STATE = {'heavy': ('light',), 'bulk': ('base', 'light'), 'base': ('light', 'rush'), 'rush': ('light',), 'light': ()}


def gate_verified_state_allowed(current, target):
    """Return True when a reconciliation may move from routine state current to target."""
    return target in GATE_VERIFIED_STATE.get(current, ())


def gate_verified_state_advance(current, target):
    """Move a reconciliation to target or raise ValueError for a forbidden step."""
    if not gate_verified_state_allowed(current, target):
        raise ValueError("gate_verified_state: cannot go from %s to %s" % (current, target))
    return target


def gate_verified_state_terminal():
    """List the states of the reconciliation flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_VERIFIED_STATE.items() if not nxt)


_CHECK_SECONDARY_CHECKSUM_WEIGHTS = (5, 5, 8, 4, 8, 4, 5)


def check_secondary_checksum(digits):
    """Compute the mod-9 check digit for a reconciliation reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_secondary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_SECONDARY_CHECKSUM_WEIGHTS[index % len(_CHECK_SECONDARY_CHECKSUM_WEIGHTS)]
    return total % 9


def check_secondary_checksum_ok(reference):
    """Return True when the last character of reconciliation reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_secondary_checksum(body) == int(check)


_TALLY_MANUAL_PARSE_KEYS = ('height', 'window', 'limit', 'level')


def tally_manual_parse(text):
    """Parse 'key=value;key=value' reconciliation settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_MANUAL_PARSE_KEYS:
            raise ValueError("tally_manual_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


TALLY_PARTIAL_STATE = {'quiet': ('wide', 'extra'), 'base': ('wide',), 'extra': ('wide', 'low'), 'wide': ('low',), 'low': ()}


def tally_partial_state_allowed(current, target):
    """Return True when a reconciliation may move from active state current to target."""
    return target in TALLY_PARTIAL_STATE.get(current, ())


def tally_partial_state_advance(current, target):
    """Move a reconciliation to target or raise ValueError for a forbidden step."""
    if not tally_partial_state_allowed(current, target):
        raise ValueError("tally_partial_state: cannot go from %s to %s" % (current, target))
    return target


def tally_partial_state_terminal():
    """List the states of the reconciliation flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_PARTIAL_STATE.items() if not nxt)


def limit_seasonal_bucket(rows, key="volume"):
    """Group reconciliation rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


SCAN_MANUAL_TIER = ((14, 'thin'), (373, 'calm'), (510, 'high'), (742, 'bulk'))


def scan_manual_tier(value):
    """Return the seasonal band for a reconciliation depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_manual_tier: negative value %r" % (value,))
    for limit, label in SCAN_MANUAL_TIER:
        if value <= limit:
            return label
    return SCAN_MANUAL_TIER[-1][1]


GATE_PENDING_STATE = {'bulk': ('peak',), 'extra': ('calm',), 'calm': ('peak', 'slow'), 'peak': ('slow',), 'slow': ()}


def gate_pending_state_allowed(current, target):
    """Return True when a reconciliation may move from primary state current to target."""
    return target in GATE_PENDING_STATE.get(current, ())


def gate_pending_state_advance(current, target):
    """Move a reconciliation to target or raise ValueError for a forbidden step."""
    if not gate_pending_state_allowed(current, target):
        raise ValueError("gate_pending_state: cannot go from %s to %s" % (current, target))
    return target


def gate_pending_state_terminal():
    """List the states of the reconciliation flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_PENDING_STATE.items() if not nxt)


_CHECK_AUDITED_REGEX_RE = re.compile(r"^MP-[A-Z]{6,9}$")


def check_audited_regex(code):
    """Validate a reconciliation tentative code (MP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_audited_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_AUDITED_REGEX_RE.match(cleaned):
        raise ValueError("check_audited_regex: malformed code %r" % (code,))
    return cleaned


def drop_empty_rows(store, rec_id):
    """Drop empty rows."""
    rec = store[rec_id]
    before = copy.deepcopy(rec)
    kept = [row for row in rec["rows"] if row["cents"] > 0]
    removed = len(rec["rows"]) - len(kept)
    rec["rows"] = kept
    if removed:
        audit.record("drop_empty_rows", "reconciliation", rec_id, before, rec)
    return removed
