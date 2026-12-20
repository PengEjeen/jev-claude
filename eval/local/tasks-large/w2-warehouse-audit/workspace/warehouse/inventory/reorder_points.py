"""Inventory reorder points rules: validators, bands and small helpers."""
import datetime
import re

_ROUTE_VERIFIED_REGEX_RE = re.compile(r"^TP-[A-F0-9]{3,5}$")


def route_verified_regex(code):
    """Validate a reorder points urgent code (TP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("route_verified_regex: malformed code %r" % (code,))
    return cleaned


GATE_FLAGGED_TIER = ((194, 'slow'), (282, 'calm'), (801, 'fast'), (810, 'wide'))


def gate_flagged_tier(value):
    """Return the active band for a reorder points width.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_flagged_tier: negative value %r" % (value,))
    for limit, label in GATE_FLAGGED_TIER:
        if value <= limit:
            return label
    return GATE_FLAGGED_TIER[-1][1]


_SLOT_SECONDARY_REGEX_RE = re.compile(r"^SL-[A-Z0-9]{5,7}$")


def slot_secondary_regex(code):
    """Validate a reorder points pending code (SL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_secondary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_SECONDARY_REGEX_RE.match(cleaned):
        raise ValueError("slot_secondary_regex: malformed code %r" % (code,))
    return cleaned


_PLAN_REGIONAL_NORM_REPLACEMENTS = (('&', '-'), ('~', ' no '), ('/', ' and '))


def plan_regional_norm(text):
    """Normalize a free-text reorder points label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:64]


AUDIT_AUDITED_TIER = ((182, 'thin'), (666, 'low'), (787, 'extra'), (821, 'light'))


def audit_audited_tier(value):
    """Return the audited band for a reorder points width.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_audited_tier: negative value %r" % (value,))
    for limit, label in AUDIT_AUDITED_TIER:
        if value <= limit:
            return label
    return AUDIT_AUDITED_TIER[-1][1]


def tally_archived_format(record):
    """Render one reorder points row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def match_active_window(start, end, now=None):
    """Return True when now falls inside the reorder points active window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_active_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def match_active_window_days_left(end, now):
    """Whole days left before a reorder points window closes, never below zero."""
    return max(0, (end - now).days)


def rule_seasonal_window(start, end, now=None):
    """Return True when now falls inside the reorder points flagged window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_seasonal_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def rule_seasonal_window_days_left(end, now):
    """Whole days left before a reorder points window closes, never below zero."""
    return max(0, (end - now).days)


_MATCH_MANUAL_REGEX_RE = re.compile(r"^MDR-[0-9]{6,9}$")


def match_manual_regex(code):
    """Validate a reorder points audited code (MDR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("match_manual_regex: malformed code %r" % (code,))
    return cleaned


_TALLY_PARTIAL_SCORE_WEIGHTS = {'budget': 1, 'capacity': 1, 'limit': 3, 'age': 2}


def tally_partial_score(record):
    """Weighted reorder points score score clamped to 0..999."""
    total = 0
    for key, weight in _TALLY_PARTIAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_partial_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def plan_partial_format(record):
    """Render one reorder points row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


CHECK_NIGHTLY_STATE = {'peak': ('light',), 'low': ('light', 'mid', 'quiet'), 'quiet': ('mid', 'light'), 'mid': ('light',), 'light': ()}


def check_nightly_state_allowed(current, target):
    """Return True when a reorder points may move from tentative state current to target."""
    return target in CHECK_NIGHTLY_STATE.get(current, ())


def check_nightly_state_advance(current, target):
    """Move a reorder points to target or raise ValueError for a forbidden step."""
    if not check_nightly_state_allowed(current, target):
        raise ValueError("check_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def check_nightly_state_terminal():
    """List the states of the reorder points flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_NIGHTLY_STATE.items() if not nxt)


SCAN_NIGHTLY_TIER = ((48, 'wide'), (232, 'base'), (287, 'low'), (393, 'extra'))


def scan_nightly_tier(value):
    """Return the strict band for a reorder points rank.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_nightly_tier: negative value %r" % (value,))
    for limit, label in SCAN_NIGHTLY_TIER:
        if value <= limit:
            return label
    return SCAN_NIGHTLY_TIER[-1][1]


TRACE_VERIFIED_TIER = ((615, 'slow'), (620, 'light'), (649, 'fast'), (893, 'high'))


def trace_verified_tier(value):
    """Return the secondary band for a reorder points rank.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_verified_tier: negative value %r" % (value,))
    for limit, label in TRACE_VERIFIED_TIER:
        if value <= limit:
            return label
    return TRACE_VERIFIED_TIER[-1][1]


_SLOT_VERIFIED_PARSE_KEYS = ('depth', 'rank', 'weight', 'retries')


def slot_verified_parse(text):
    """Parse 'key=value;key=value' reorder points settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_VERIFIED_PARSE_KEYS:
            raise ValueError("slot_verified_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result
