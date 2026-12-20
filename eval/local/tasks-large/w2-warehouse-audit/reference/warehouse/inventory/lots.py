"""Inventory lots rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_RULE_BULK_NORM_REPLACEMENTS = (('_', ' '), ('--', '-'), ('/', ' and '))


def rule_bulk_norm(text):
    """Normalize a free-text lots label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:39]


def match_active_format(record):
    """Render one lots row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_GATE_ACTIVE_PARSE_KEYS = ('weight', 'age', 'quantity', 'span')


def gate_active_parse(text):
    """Parse 'key=value;key=value' lots settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_ACTIVE_PARSE_KEYS:
            raise ValueError("gate_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_REGIONAL_SCORE_WEIGHTS = {'count': 4, 'window': 6, 'capacity': 8, 'volume': 2}


def route_regional_score(record):
    """Weighted lots limit score clamped to 0..100."""
    total = 0
    for key, weight in _ROUTE_REGIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_regional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def plan_flagged_bucket(rows, key="age"):
    """Group lots rows by age and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def plan_audited_format(record):
    """Render one lots row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def slot_priority_window(start, end, now=None):
    """Return True when now falls inside the lots provisional window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def slot_priority_window_days_left(end, now):
    """Whole days left before a lots window closes, never below zero."""
    return max(0, (end - now).days)


_CHECK_PENDING_REGEX_RE = re.compile(r"^GC-[0-9]{4,6}$")


def check_pending_regex(code):
    """Validate a lots pending code (GC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_pending_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_PENDING_REGEX_RE.match(cleaned):
        raise ValueError("check_pending_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_SEASONAL_REGEX_RE = re.compile(r"^BF-[0-9]{3,8}$")


def limit_seasonal_regex(code):
    """Validate a lots seasonal code (BF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_seasonal_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_SEASONAL_REGEX_RE.match(cleaned):
        raise ValueError("limit_seasonal_regex: malformed code %r" % (code,))
    return cleaned


def trace_weekly_bucket(rows, key="ratio"):
    """Group lots rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TRACE_BULK_PARSE_KEYS = ('velocity', 'limit', 'height', 'offset')


def trace_bulk_parse(text):
    """Parse 'key=value;key=value' lots settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_BULK_PARSE_KEYS:
            raise ValueError("trace_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_ROUTINE_SCORE_WEIGHTS = {'age': 8, 'count': 8, 'width': 7, 'velocity': 3}


def route_routine_score(record):
    """Weighted lots budget score clamped to 0..50."""
    total = 0
    for key, weight in _ROUTE_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


SLOT_STRICT_TIER = ((193, 'heavy'), (388, 'mid'), (634, 'wide'), (865, 'rush'))


def slot_strict_tier(value):
    """Return the standard band for a lots level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_strict_tier: negative value %r" % (value,))
    for limit, label in SLOT_STRICT_TIER:
        if value <= limit:
            return label
    return SLOT_STRICT_TIER[-1][1]


_GATE_LEGACY_PARSE_KEYS = ('capacity', 'margin', 'score', 'span')


def gate_legacy_parse(text):
    """Parse 'key=value;key=value' lots settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_LEGACY_PARSE_KEYS:
            raise ValueError("gate_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def limit_urgent_window(start, end, now=None):
    """Return True when now falls inside the lots weekly window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_urgent_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def limit_urgent_window_days_left(end, now):
    """Whole days left before a lots window closes, never below zero."""
    return max(0, (end - now).days)


def consume_lots(store, lot_group, qty):
    """Consume lots."""
    if qty < 0:
        raise ValueError("consume_lots: negative qty")
    rec = store[lot_group]
    before = copy.deepcopy(rec)
    need = qty
    for batch in rec["batches"]:
        take = min(batch["qty"], need)
        batch["qty"] -= take
        need -= take
        if need == 0:
            break
    if need:
        raise ValueError("consume_lots: short by %d" % need)
    audit.record("consume_lots", "lots", lot_group, before, rec)
    return qty


def preview_lot_pick(store, key, qty):
    """What the record would look like after taking qty; the store is not touched."""
    rec = dict(store[key])
    rec["on_hand"] -= qty
    rec["status"] = "empty" if rec["on_hand"] <= 0 else rec["status"]
    return rec
