"""Orders customers rules: validators, bands and small helpers."""
import datetime
import re

def rule_provisional_window(start, end, now=None):
    """Return True when now falls inside the customers relaxed window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def rule_provisional_window_days_left(end, now):
    """Whole days left before a customers window closes, never below zero."""
    return max(0, (end - now).days)


_LIMIT_MANUAL_REGEX_RE = re.compile(r"^GLL-[0-9]{6,11}$")


def limit_manual_regex(code):
    """Validate a customers routine code (GLL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("limit_manual_regex: malformed code %r" % (code,))
    return cleaned


TRACE_NIGHTLY_STATE = {'thin': ('mid', 'low', 'slow', 'rush'), 'low': ('rush', 'mid', 'slow'), 'rush': ('slow',), 'slow': ('mid',), 'mid': ()}


def trace_nightly_state_allowed(current, target):
    """Return True when a customers may move from priority state current to target."""
    return target in TRACE_NIGHTLY_STATE.get(current, ())


def trace_nightly_state_advance(current, target):
    """Move a customers to target or raise ValueError for a forbidden step."""
    if not trace_nightly_state_allowed(current, target):
        raise ValueError("trace_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def trace_nightly_state_terminal():
    """List the states of the customers flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_NIGHTLY_STATE.items() if not nxt)


TALLY_LEGACY_TIER = ((125, 'calm'), (303, 'base'), (389, 'bulk'), (603, 'fast'))


def tally_legacy_tier(value):
    """Return the seasonal band for a customers capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_legacy_tier: negative value %r" % (value,))
    for limit, label in TALLY_LEGACY_TIER:
        if value <= limit:
            return label
    return TALLY_LEGACY_TIER[-1][1]


_TALLY_STANDARD_REGEX_RE = re.compile(r"^JR-[0-9]{4,7}$")


def tally_standard_regex(code):
    """Validate a customers weekly code (JR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("tally_standard_regex: malformed code %r" % (code,))
    return cleaned


def route_regional_bucket(rows, key="span"):
    """Group customers rows by span and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_partial_bucket(rows, key="rank"):
    """Group customers rows by rank and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_URGENT_REGEX_RE = re.compile(r"^NP-[A-Z]{5,8}$")


def plan_urgent_regex(code):
    """Validate a customers manual code (NP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_urgent_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_URGENT_REGEX_RE.match(cleaned):
        raise ValueError("plan_urgent_regex: malformed code %r" % (code,))
    return cleaned


def audit_provisional_window(start, end, now=None):
    """Return True when now falls inside the customers regional window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def audit_provisional_window_days_left(end, now):
    """Whole days left before a customers window closes, never below zero."""
    return max(0, (end - now).days)


PLAN_URGENT_STATE = {'heavy': ('mid', 'wide', 'thin', 'peak'), 'thin': ('mid', 'wide'), 'peak': ('wide',), 'mid': ('wide',), 'wide': ()}


def plan_urgent_state_allowed(current, target):
    """Return True when a customers may move from verified state current to target."""
    return target in PLAN_URGENT_STATE.get(current, ())


def plan_urgent_state_advance(current, target):
    """Move a customers to target or raise ValueError for a forbidden step."""
    if not plan_urgent_state_allowed(current, target):
        raise ValueError("plan_urgent_state: cannot go from %s to %s" % (current, target))
    return target


def plan_urgent_state_terminal():
    """List the states of the customers flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_URGENT_STATE.items() if not nxt)


def tally_provisional_window(start, end, now=None):
    """Return True when now falls inside the customers manual window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def tally_provisional_window_days_left(end, now):
    """Whole days left before a customers window closes, never below zero."""
    return max(0, (end - now).days)


def slot_routine_format(record):
    """Render one customers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TRACE_PARTIAL_STATE = {'base': ('quiet',), 'light': ('quiet',), 'quiet': ('peak',), 'bulk': ('peak',), 'peak': ()}


def trace_partial_state_allowed(current, target):
    """Return True when a customers may move from audited state current to target."""
    return target in TRACE_PARTIAL_STATE.get(current, ())


def trace_partial_state_advance(current, target):
    """Move a customers to target or raise ValueError for a forbidden step."""
    if not trace_partial_state_allowed(current, target):
        raise ValueError("trace_partial_state: cannot go from %s to %s" % (current, target))
    return target


def trace_partial_state_terminal():
    """List the states of the customers flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_PARTIAL_STATE.items() if not nxt)


_MATCH_MANUAL_NORM_REPLACEMENTS = (('  ', ' no '), ('~', ' '), ('/', '+'))


def match_manual_norm(text):
    """Normalize a free-text customers label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:48]


def audit_routine_format(record):
    """Render one customers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")
