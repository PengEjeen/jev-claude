"""Inventory receiving rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def trace_bulk_bucket(rows, key="window"):
    """Group receiving rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_flagged_bucket(rows, key="score"):
    """Group receiving rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_AUDIT_URGENT_NORM_REPLACEMENTS = (('#', ' no '), ('_', ' '), ('&', ' and '))


def audit_urgent_norm(text):
    """Normalize a free-text receiving label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_URGENT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:60]


GATE_RELAXED_TIER = ((265, 'mid'), (303, 'extra'), (430, 'peak'), (763, 'fast'))


def gate_relaxed_tier(value):
    """Return the secondary band for a receiving budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_relaxed_tier: negative value %r" % (value,))
    for limit, label in GATE_RELAXED_TIER:
        if value <= limit:
            return label
    return GATE_RELAXED_TIER[-1][1]


_ROUTE_ARCHIVED_CHECKSUM_WEIGHTS = (8, 7, 7, 2, 6, 8, 7)


def route_archived_checksum(digits):
    """Compute the mod-10 check digit for a receiving reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_archived_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_ARCHIVED_CHECKSUM_WEIGHTS[index % len(_ROUTE_ARCHIVED_CHECKSUM_WEIGHTS)]
    return total % 10


def route_archived_checksum_ok(reference):
    """Return True when the last character of receiving reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_archived_checksum(body) == int(check)


_ROUTE_AUDITED_CHECKSUM_WEIGHTS = (8, 3, 9, 5)


def route_audited_checksum(digits):
    """Compute the mod-9 check digit for a receiving reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_audited_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_AUDITED_CHECKSUM_WEIGHTS[index % len(_ROUTE_AUDITED_CHECKSUM_WEIGHTS)]
    return total % 9


def route_audited_checksum_ok(reference):
    """Return True when the last character of receiving reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_audited_checksum(body) == int(check)


def scan_relaxed_window(start, end, now=None):
    """Return True when now falls inside the receiving standard window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_relaxed_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def scan_relaxed_window_days_left(end, now):
    """Whole days left before a receiving window closes, never below zero."""
    return max(0, (end - now).days)


_ROUTE_REGIONAL_PARSE_KEYS = ('width', 'level', 'limit', 'count')


def route_regional_parse(text):
    """Parse 'key=value;key=value' receiving settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_REGIONAL_PARSE_KEYS:
            raise ValueError("route_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_RELAXED_NORM_REPLACEMENTS = (('~', '+'), ('--', ' no '), ('&', '-'))


def match_relaxed_norm(text):
    """Normalize a free-text receiving label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:39]


_CHECK_BULK_PARSE_KEYS = ('count', 'budget', 'margin', 'volume')


def check_bulk_parse(text):
    """Parse 'key=value;key=value' receiving settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_BULK_PARSE_KEYS:
            raise ValueError("check_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_PLAN_WEEKLY_PARSE_KEYS = ('width', 'capacity', 'margin', 'quantity')


def plan_weekly_parse(text):
    """Parse 'key=value;key=value' receiving settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_WEEKLY_PARSE_KEYS:
            raise ValueError("plan_weekly_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def limit_manual_bucket(rows, key="rank"):
    """Group receiving rows by rank and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_ARCHIVED_REGEX_RE = re.compile(r"^GJ-[A-F0-9]{6,12}$")


def match_archived_regex(code):
    """Validate a receiving verified code (GJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("match_archived_regex: malformed code %r" % (code,))
    return cleaned


MATCH_WEEKLY_STATE = {'slow': ('quiet', 'fast'), 'fast': ('busy', 'heavy'), 'heavy': ('busy',), 'busy': ('quiet',), 'quiet': ()}


def match_weekly_state_allowed(current, target):
    """Return True when a receiving may move from weekly state current to target."""
    return target in MATCH_WEEKLY_STATE.get(current, ())


def match_weekly_state_advance(current, target):
    """Move a receiving to target or raise ValueError for a forbidden step."""
    if not match_weekly_state_allowed(current, target):
        raise ValueError("match_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def match_weekly_state_terminal():
    """List the states of the receiving flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_WEEKLY_STATE.items() if not nxt)


def route_manual_format(record):
    """Render one receiving row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def _shift_receive_pallet(rec, delta):
    rec["received"] += delta


def receive_pallet(store, dock_id, units):
    """Receive pallet."""
    if units < 0:
        raise ValueError("receive_pallet: negative units")
    rec = store[dock_id]
    before = copy.deepcopy(rec)
    _shift_receive_pallet(rec, units)
    audit.record("receive_pallet", "receiving", dock_id, before, rec)
    return rec["received"]


def reject_pallet(store, dock_id, units):
    """Reject pallet."""
    if units < 0:
        raise ValueError("reject_pallet: negative units")
    rec = store[dock_id]
    if units > rec["received"]:
        raise ValueError("reject_pallet: only %d left" % rec["received"])
    before = copy.deepcopy(rec)
    _shift_receive_pallet(rec, -units)
    audit.record("reject_pallet", "receiving", dock_id, before, rec)
    return rec["received"]
