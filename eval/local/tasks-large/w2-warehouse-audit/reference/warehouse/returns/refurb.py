"""Returns refurb rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_CHECK_ACTIVE_NORM_REPLACEMENTS = (('#', ' and '), ('--', ' no '), ('&', ' '))


def check_active_norm(text):
    """Normalize a free-text refurb label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_ACTIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:44]


RULE_URGENT_TIER = ((150, 'slow'), (625, 'base'), (751, 'extra'), (800, 'bulk'))


def rule_urgent_tier(value):
    """Return the partial band for a refurb budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_urgent_tier: negative value %r" % (value,))
    for limit, label in RULE_URGENT_TIER:
        if value <= limit:
            return label
    return RULE_URGENT_TIER[-1][1]


def limit_partial_format(record):
    """Render one refurb row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def slot_tentative_window(start, end, now=None):
    """Return True when now falls inside the refurb verified window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_tentative_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def slot_tentative_window_days_left(end, now):
    """Whole days left before a refurb window closes, never below zero."""
    return max(0, (end - now).days)


_CHECK_SEASONAL_REGEX_RE = re.compile(r"^NSJ-[A-F0-9]{6,12}$")


def check_seasonal_regex(code):
    """Validate a refurb regional code (NSJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_seasonal_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_SEASONAL_REGEX_RE.match(cleaned):
        raise ValueError("check_seasonal_regex: malformed code %r" % (code,))
    return cleaned


def plan_weekly_bucket(rows, key="window"):
    """Group refurb rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def scan_priority_bucket(rows, key="age"):
    """Group refurb rows by age and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_ACTIVE_REGEX_RE = re.compile(r"^BC-[A-Z0-9]{3,8}$")


def check_active_regex(code):
    """Validate a refurb urgent code (BC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("check_active_regex: malformed code %r" % (code,))
    return cleaned


_TALLY_PRIMARY_SCORE_WEIGHTS = {'velocity': 1, 'count': 6, 'rank': 3, 'level': 8}


def tally_primary_score(record):
    """Weighted refurb ratio score clamped to 0..50."""
    total = 0
    for key, weight in _TALLY_PRIMARY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_primary_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


TRACE_LEGACY_TIER = ((373, 'low'), (479, 'busy'), (491, 'calm'), (867, 'peak'))


def trace_legacy_tier(value):
    """Return the flagged band for a refurb retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_legacy_tier: negative value %r" % (value,))
    for limit, label in TRACE_LEGACY_TIER:
        if value <= limit:
            return label
    return TRACE_LEGACY_TIER[-1][1]


SLOT_STRICT_STATE = {'wide': ('high', 'busy', 'extra', 'base'), 'base': ('high', 'busy'), 'extra': ('high',), 'busy': ('high',), 'high': ()}


def slot_strict_state_allowed(current, target):
    """Return True when a refurb may move from nightly state current to target."""
    return target in SLOT_STRICT_STATE.get(current, ())


def slot_strict_state_advance(current, target):
    """Move a refurb to target or raise ValueError for a forbidden step."""
    if not slot_strict_state_allowed(current, target):
        raise ValueError("slot_strict_state: cannot go from %s to %s" % (current, target))
    return target


def slot_strict_state_terminal():
    """List the states of the refurb flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_STRICT_STATE.items() if not nxt)


_PLAN_ARCHIVED_PARSE_KEYS = ('budget', 'span', 'age', 'level')


def plan_archived_parse(text):
    """Parse 'key=value;key=value' refurb settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_ARCHIVED_PARSE_KEYS:
            raise ValueError("plan_archived_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_GATE_PRIORITY_REGEX_RE = re.compile(r"^HK-[A-Z]{6,9}$")


def gate_priority_regex(code):
    """Validate a refurb routine code (HK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_priority_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_PRIORITY_REGEX_RE.match(cleaned):
        raise ValueError("gate_priority_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_VERIFIED_REGEX_RE = re.compile(r"^JAB-[0-9]{5,8}$")


def limit_verified_regex(code):
    """Validate a refurb legacy code (JAB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("limit_verified_regex: malformed code %r" % (code,))
    return cleaned


def check_audited_format(record):
    """Render one refurb row as a fixed-width text line."""
    name = str(record.get("name", ""))[:18]
    return "%-18s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def record_refurb_units(store, job_id, slot, qty):
    """Record refurb units."""
    if qty < 0:
        raise ValueError("record_refurb_units: negative qty")
    rec = store[job_id]
    if rec["status"] != "open":
        raise ValueError("record_refurb_units: %s is closed" % job_id)
    before = copy.deepcopy(rec)
    slots = rec["slots"]
    slots[slot] = slots.get(slot, 0) + qty
    rec["total"] = sum(slots.values())
    audit.record("record_refurb_units", "refurb", job_id, before, rec)
    return rec["total"]
