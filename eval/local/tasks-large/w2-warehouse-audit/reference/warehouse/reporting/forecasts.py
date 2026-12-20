"""Reporting forecasts rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

TALLY_SEASONAL_STATE = {'quiet': ('thin', 'peak', 'high'), 'thin': ('peak', 'busy', 'high'), 'high': ('peak', 'busy'), 'busy': ('peak',), 'peak': ()}


def tally_seasonal_state_allowed(current, target):
    """Return True when a forecasts may move from manual state current to target."""
    return target in TALLY_SEASONAL_STATE.get(current, ())


def tally_seasonal_state_advance(current, target):
    """Move a forecasts to target or raise ValueError for a forbidden step."""
    if not tally_seasonal_state_allowed(current, target):
        raise ValueError("tally_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def tally_seasonal_state_terminal():
    """List the states of the forecasts flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_SEASONAL_STATE.items() if not nxt)


def gate_provisional_window(start, end, now=None):
    """Return True when now falls inside the forecasts relaxed window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def gate_provisional_window_days_left(end, now):
    """Whole days left before a forecasts window closes, never below zero."""
    return max(0, (end - now).days)


CHECK_MANUAL_STATE = {'high': ('rush', 'wide'), 'heavy': ('wide',), 'wide': ('rush', 'slow'), 'rush': ('slow',), 'slow': ()}


def check_manual_state_allowed(current, target):
    """Return True when a forecasts may move from strict state current to target."""
    return target in CHECK_MANUAL_STATE.get(current, ())


def check_manual_state_advance(current, target):
    """Move a forecasts to target or raise ValueError for a forbidden step."""
    if not check_manual_state_allowed(current, target):
        raise ValueError("check_manual_state: cannot go from %s to %s" % (current, target))
    return target


def check_manual_state_terminal():
    """List the states of the forecasts flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_MANUAL_STATE.items() if not nxt)


_SCAN_STANDARD_CHECKSUM_WEIGHTS = (8, 9, 8, 5)


def scan_standard_checksum(digits):
    """Compute the mod-9 check digit for a forecasts reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_standard_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_STANDARD_CHECKSUM_WEIGHTS[index % len(_SCAN_STANDARD_CHECKSUM_WEIGHTS)]
    return total % 9


def scan_standard_checksum_ok(reference):
    """Return True when the last character of forecasts reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_standard_checksum(body) == int(check)


def match_tentative_window(start, end, now=None):
    """Return True when now falls inside the forecasts secondary window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_tentative_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def match_tentative_window_days_left(end, now):
    """Whole days left before a forecasts window closes, never below zero."""
    return max(0, (end - now).days)


_MATCH_WEEKLY_REGEX_RE = re.compile(r"^FGD-[A-F0-9]{5,7}$")


def match_weekly_regex(code):
    """Validate a forecasts provisional code (FGD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("match_weekly_regex: malformed code %r" % (code,))
    return cleaned


CHECK_WEEKLY_TIER = ((180, 'mid'), (329, 'fast'), (537, 'wide'), (769, 'low'))


def check_weekly_tier(value):
    """Return the weekly band for a forecasts margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_weekly_tier: negative value %r" % (value,))
    for limit, label in CHECK_WEEKLY_TIER:
        if value <= limit:
            return label
    return CHECK_WEEKLY_TIER[-1][1]


def tally_secondary_window(start, end, now=None):
    """Return True when now falls inside the forecasts weekly window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_secondary_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def tally_secondary_window_days_left(end, now):
    """Whole days left before a forecasts window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_FLAGGED_NORM_REPLACEMENTS = (('--', '-'), ('~', '+'), ('_', ' and '))


def audit_flagged_norm(text):
    """Normalize a free-text forecasts label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_FLAGGED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:60]


_MATCH_PRIMARY_REGEX_RE = re.compile(r"^KW-[A-F0-9]{6,8}$")


def match_primary_regex(code):
    """Validate a forecasts audited code (KW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("match_primary_regex: malformed code %r" % (code,))
    return cleaned


def scan_relaxed_window(start, end, now=None):
    """Return True when now falls inside the forecasts legacy window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_relaxed_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def scan_relaxed_window_days_left(end, now):
    """Whole days left before a forecasts window closes, never below zero."""
    return max(0, (end - now).days)


_TRACE_PENDING_REGEX_RE = re.compile(r"^TM-[A-Z]{4,7}$")


def trace_pending_regex(code):
    """Validate a forecasts weekly code (TM-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_pending_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_PENDING_REGEX_RE.match(cleaned):
        raise ValueError("trace_pending_regex: malformed code %r" % (code,))
    return cleaned


_RULE_PRIMARY_PARSE_KEYS = ('level', 'limit', 'span', 'velocity')


def rule_primary_parse(text):
    """Parse 'key=value;key=value' forecasts settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_PRIMARY_PARSE_KEYS:
            raise ValueError("rule_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_CHECK_VERIFIED_REGEX_RE = re.compile(r"^TFH-[A-Z0-9]{3,6}$")


def check_verified_regex(code):
    """Validate a forecasts urgent code (TFH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("check_verified_regex: malformed code %r" % (code,))
    return cleaned


_RULE_LEGACY_SCORE_WEIGHTS = {'count': 5, 'height': 6, 'offset': 1, 'retries': 5}


def rule_legacy_score(record):
    """Weighted forecasts margin score clamped to 0..999."""
    total = 0
    for key, weight in _RULE_LEGACY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_legacy_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def adjust_forecast_units(store, fc_id, units, dry_run=False):
    """Adjust forecast units."""
    if units < 0:
        raise ValueError("adjust_forecast_units: negative units")
    rec = store[fc_id]
    new = rec["units"] + units
    if new < 0:
        raise ValueError("adjust_forecast_units: would go negative")
    if dry_run:
        return new
    before = copy.deepcopy(rec)
    rec["units"] = new
    audit.record("adjust_forecast_units", "forecasts", fc_id, before, rec)
    return new
