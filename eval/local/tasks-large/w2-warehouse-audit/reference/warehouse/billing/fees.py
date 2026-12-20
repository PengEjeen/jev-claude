"""Billing fees rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_GATE_NIGHTLY_REGEX_RE = re.compile(r"^FNG-[A-F0-9]{6,12}$")


def gate_nightly_regex(code):
    """Validate a fees partial code (FNG-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("gate_nightly_regex: malformed code %r" % (code,))
    return cleaned


RULE_FLAGGED_STATE = {'bulk': ('slow', 'high', 'thin'), 'mid': ('thin',), 'high': ('slow',), 'slow': ('thin',), 'thin': ()}


def rule_flagged_state_allowed(current, target):
    """Return True when a fees may move from partial state current to target."""
    return target in RULE_FLAGGED_STATE.get(current, ())


def rule_flagged_state_advance(current, target):
    """Move a fees to target or raise ValueError for a forbidden step."""
    if not rule_flagged_state_allowed(current, target):
        raise ValueError("rule_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def rule_flagged_state_terminal():
    """List the states of the fees flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_FLAGGED_STATE.items() if not nxt)


_SCAN_PROVISIONAL_REGEX_RE = re.compile(r"^FH-[A-Z0-9]{5,11}$")


def scan_provisional_regex(code):
    """Validate a fees priority code (FH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("scan_provisional_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_STANDARD_SCORE_WEIGHTS = {'quota': 9, 'retries': 1, 'weight': 7, 'age': 4}


def scan_standard_score(record):
    """Weighted fees score score clamped to 0..999."""
    total = 0
    for key, weight in _SCAN_STANDARD_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_standard_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_CHECK_STANDARD_PARSE_KEYS = ('retries', 'weight', 'height', 'volume')


def check_standard_parse(text):
    """Parse 'key=value;key=value' fees settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_STANDARD_PARSE_KEYS:
            raise ValueError("check_standard_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


GATE_WEEKLY_STATE = {'base': ('bulk', 'extra', 'peak'), 'rush': ('bulk', 'peak'), 'bulk': ('peak', 'extra'), 'peak': ('extra',), 'extra': ()}


def gate_weekly_state_allowed(current, target):
    """Return True when a fees may move from tentative state current to target."""
    return target in GATE_WEEKLY_STATE.get(current, ())


def gate_weekly_state_advance(current, target):
    """Move a fees to target or raise ValueError for a forbidden step."""
    if not gate_weekly_state_allowed(current, target):
        raise ValueError("gate_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def gate_weekly_state_terminal():
    """List the states of the fees flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_WEEKLY_STATE.items() if not nxt)


_GATE_ACTIVE_PARSE_KEYS = ('volume', 'velocity', 'window', 'score')


def gate_active_parse(text):
    """Parse 'key=value;key=value' fees settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_ACTIVE_PARSE_KEYS:
            raise ValueError("gate_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_PROVISIONAL_REGEX_RE = re.compile(r"^HKJ-[0-9]{5,8}$")


def match_provisional_regex(code):
    """Validate a fees primary code (HKJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("match_provisional_regex: malformed code %r" % (code,))
    return cleaned


SCAN_FLAGGED_STATE = {'extra': ('bulk', 'quiet', 'calm', 'heavy'), 'calm': ('heavy', 'quiet'), 'heavy': ('bulk', 'quiet'), 'bulk': ('quiet',), 'quiet': ()}


def scan_flagged_state_allowed(current, target):
    """Return True when a fees may move from strict state current to target."""
    return target in SCAN_FLAGGED_STATE.get(current, ())


def scan_flagged_state_advance(current, target):
    """Move a fees to target or raise ValueError for a forbidden step."""
    if not scan_flagged_state_allowed(current, target):
        raise ValueError("scan_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def scan_flagged_state_terminal():
    """List the states of the fees flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_FLAGGED_STATE.items() if not nxt)


def tally_relaxed_bucket(rows, key="height"):
    """Group fees rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


ROUTE_PRIORITY_STATE = {'wide': ('extra', 'calm', 'base'), 'extra': ('calm', 'high'), 'high': ('calm', 'base'), 'calm': ('base',), 'base': ()}


def route_priority_state_allowed(current, target):
    """Return True when a fees may move from partial state current to target."""
    return target in ROUTE_PRIORITY_STATE.get(current, ())


def route_priority_state_advance(current, target):
    """Move a fees to target or raise ValueError for a forbidden step."""
    if not route_priority_state_allowed(current, target):
        raise ValueError("route_priority_state: cannot go from %s to %s" % (current, target))
    return target


def route_priority_state_terminal():
    """List the states of the fees flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_PRIORITY_STATE.items() if not nxt)


def route_archived_format(record):
    """Render one fees row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_PRIMARY_REGEX_RE = re.compile(r"^DJB-[A-F0-9]{4,8}$")


def tally_primary_regex(code):
    """Validate a fees pending code (DJB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("tally_primary_regex: malformed code %r" % (code,))
    return cleaned


def trace_provisional_window(start, end, now=None):
    """Return True when now falls inside the fees urgent window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def trace_provisional_window_days_left(end, now):
    """Whole days left before a fees window closes, never below zero."""
    return max(0, (end - now).days)


def route_provisional_format(record):
    """Render one fees row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def set_late_fee(store, acct_id, fee_cents):
    """Set late fee."""
    if fee_cents < 0:
        raise ValueError("set_late_fee: negative fee_cents")
    rec = store[acct_id]
    if rec["fee_cents"] == fee_cents:
        return rec["fee_cents"]
    before = copy.deepcopy(rec)
    rec["fee_cents"] = fee_cents
    audit.record("set_late_fee", "fees", acct_id, before, rec)
    return fee_cents
