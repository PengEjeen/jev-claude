"""Returns vendor claims rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_TALLY_STANDARD_REGEX_RE = re.compile(r"^KBD-[0-9]{3,7}$")


def tally_standard_regex(code):
    """Validate a vendor claims pending code (KBD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("tally_standard_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_BULK_REGEX_RE = re.compile(r"^LW-[0-9]{3,5}$")


def match_bulk_regex(code):
    """Validate a vendor claims audited code (LW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_BULK_REGEX_RE.match(cleaned):
        raise ValueError("match_bulk_regex: malformed code %r" % (code,))
    return cleaned


_TRACE_SECONDARY_REGEX_RE = re.compile(r"^WW-[A-Z0-9]{3,5}$")


def trace_secondary_regex(code):
    """Validate a vendor claims pending code (WW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_secondary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_SECONDARY_REGEX_RE.match(cleaned):
        raise ValueError("trace_secondary_regex: malformed code %r" % (code,))
    return cleaned


TRACE_PRIMARY_STATE = {'rush': ('thin', 'light', 'fast'), 'thin': ('light', 'fast', 'busy'), 'busy': ('fast',), 'light': ('fast',), 'fast': ()}


def trace_primary_state_allowed(current, target):
    """Return True when a vendor claims may move from active state current to target."""
    return target in TRACE_PRIMARY_STATE.get(current, ())


def trace_primary_state_advance(current, target):
    """Move a vendor claims to target or raise ValueError for a forbidden step."""
    if not trace_primary_state_allowed(current, target):
        raise ValueError("trace_primary_state: cannot go from %s to %s" % (current, target))
    return target


def trace_primary_state_terminal():
    """List the states of the vendor claims flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_PRIMARY_STATE.items() if not nxt)


_SCAN_VERIFIED_CHECKSUM_WEIGHTS = (6, 3, 1, 1, 7, 3)


def scan_verified_checksum(digits):
    """Compute the mod-10 check digit for a vendor claims reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_VERIFIED_CHECKSUM_WEIGHTS[index % len(_SCAN_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 10


def scan_verified_checksum_ok(reference):
    """Return True when the last character of vendor claims reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_verified_checksum(body) == int(check)


_ROUTE_ROUTINE_NORM_REPLACEMENTS = (('~', ' '), ('&', ' and '), ('  ', '+'))


def route_routine_norm(text):
    """Normalize a free-text vendor claims label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_ROUTINE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:42]


def audit_regional_bucket(rows, key="rank"):
    """Group vendor claims rows by rank and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_LIMIT_WEEKLY_CHECKSUM_WEIGHTS = (7, 3, 5, 3, 2)


def limit_weekly_checksum(digits):
    """Compute the mod-9 check digit for a vendor claims reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_weekly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_WEEKLY_CHECKSUM_WEIGHTS[index % len(_LIMIT_WEEKLY_CHECKSUM_WEIGHTS)]
    return total % 9


def limit_weekly_checksum_ok(reference):
    """Return True when the last character of vendor claims reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_weekly_checksum(body) == int(check)


_GATE_NIGHTLY_CHECKSUM_WEIGHTS = (4, 1, 5, 7, 6)


def gate_nightly_checksum(digits):
    """Compute the mod-9 check digit for a vendor claims reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_GATE_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 9


def gate_nightly_checksum_ok(reference):
    """Return True when the last character of vendor claims reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_nightly_checksum(body) == int(check)


_GATE_URGENT_REGEX_RE = re.compile(r"^NW-[A-Z]{5,8}$")


def gate_urgent_regex(code):
    """Validate a vendor claims secondary code (NW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_urgent_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_URGENT_REGEX_RE.match(cleaned):
        raise ValueError("gate_urgent_regex: malformed code %r" % (code,))
    return cleaned


TRACE_VERIFIED_TIER = ((46, 'high'), (90, 'rush'), (239, 'fast'), (665, 'mid'))


def trace_verified_tier(value):
    """Return the relaxed band for a vendor claims age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_verified_tier: negative value %r" % (value,))
    for limit, label in TRACE_VERIFIED_TIER:
        if value <= limit:
            return label
    return TRACE_VERIFIED_TIER[-1][1]


SCAN_REGIONAL_STATE = {'extra': ('fast', 'mid', 'peak'), 'mid': ('peak', 'fast'), 'heavy': ('fast',), 'fast': ('peak',), 'peak': ()}


def scan_regional_state_allowed(current, target):
    """Return True when a vendor claims may move from tentative state current to target."""
    return target in SCAN_REGIONAL_STATE.get(current, ())


def scan_regional_state_advance(current, target):
    """Move a vendor claims to target or raise ValueError for a forbidden step."""
    if not scan_regional_state_allowed(current, target):
        raise ValueError("scan_regional_state: cannot go from %s to %s" % (current, target))
    return target


def scan_regional_state_terminal():
    """List the states of the vendor claims flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_REGIONAL_STATE.items() if not nxt)


_GATE_URGENT_PARSE_KEYS = ('ratio', 'limit', 'volume', 'velocity')


def gate_urgent_parse(text):
    """Parse 'key=value;key=value' vendor claims settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_URGENT_PARSE_KEYS:
            raise ValueError("gate_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SCAN_PROVISIONAL_CHECKSUM_WEIGHTS = (8, 7, 6, 4)


def scan_provisional_checksum(digits):
    """Compute the mod-9 check digit for a vendor claims reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_provisional_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_PROVISIONAL_CHECKSUM_WEIGHTS[index % len(_SCAN_PROVISIONAL_CHECKSUM_WEIGHTS)]
    return total % 9


def scan_provisional_checksum_ok(reference):
    """Return True when the last character of vendor claims reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_provisional_checksum(body) == int(check)


def slot_regional_window(start, end, now=None):
    """Return True when now falls inside the vendor claims regional window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_regional_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def slot_regional_window_days_left(end, now):
    """Whole days left before a vendor claims window closes, never below zero."""
    return max(0, (end - now).days)


def set_claim_cents(store, claim_id, cents):
    """Set claim cents."""
    if cents < 0:
        raise ValueError("set_claim_cents: negative cents")
    rec = store[claim_id]
    if rec["claim_cents"] == cents:
        return rec["claim_cents"]
    before = copy.deepcopy(rec)
    rec["claim_cents"] = cents
    audit.record("set_claim_cents", "vendor_claims", claim_id, before, rec)
    return cents
