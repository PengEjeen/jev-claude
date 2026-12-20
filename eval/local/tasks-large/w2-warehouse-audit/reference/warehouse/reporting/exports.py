"""Reporting exports rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def tally_priority_window(start, end, now=None):
    """Return True when now falls inside the exports legacy window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def tally_priority_window_days_left(end, now):
    """Whole days left before a exports window closes, never below zero."""
    return max(0, (end - now).days)


RULE_SEASONAL_TIER = ((433, 'mid'), (661, 'light'), (739, 'high'), (744, 'thin'))


def rule_seasonal_tier(value):
    """Return the audited band for a exports retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_seasonal_tier: negative value %r" % (value,))
    for limit, label in RULE_SEASONAL_TIER:
        if value <= limit:
            return label
    return RULE_SEASONAL_TIER[-1][1]


_CHECK_SEASONAL_NORM_REPLACEMENTS = (('~', ' and '), ('&', ' no '), ('_', '-'))


def check_seasonal_norm(text):
    """Normalize a free-text exports label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_SEASONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:42]


def plan_audited_format(record):
    """Render one exports row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_ROUTE_ACTIVE_SCORE_WEIGHTS = {'span': 6, 'budget': 6, 'rank': 7, 'depth': 6}


def route_active_score(record):
    """Weighted exports window score clamped to 0..50."""
    total = 0
    for key, weight in _ROUTE_ACTIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_active_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_TRACE_PARTIAL_REGEX_RE = re.compile(r"^AB-[0-9]{5,9}$")


def trace_partial_regex(code):
    """Validate a exports standard code (AB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_partial_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_PARTIAL_REGEX_RE.match(cleaned):
        raise ValueError("trace_partial_regex: malformed code %r" % (code,))
    return cleaned


def slot_relaxed_bucket(rows, key="capacity"):
    """Group exports rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_ROUTINE_REGEX_RE = re.compile(r"^ADP-[0-9]{3,9}$")


def rule_routine_regex(code):
    """Validate a exports secondary code (ADP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("rule_routine_regex: malformed code %r" % (code,))
    return cleaned


def gate_primary_window(start, end, now=None):
    """Return True when now falls inside the exports archived window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_primary_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def gate_primary_window_days_left(end, now):
    """Whole days left before a exports window closes, never below zero."""
    return max(0, (end - now).days)


_TALLY_PRIMARY_NORM_REPLACEMENTS = (('&', ' '), ('#', '-'), ('/', ' and '))


def tally_primary_norm(text):
    """Normalize a free-text exports label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_PRIMARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:40]


_CHECK_VERIFIED_PARSE_KEYS = ('weight', 'score', 'quota', 'age')


def check_verified_parse(text):
    """Parse 'key=value;key=value' exports settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_VERIFIED_PARSE_KEYS:
            raise ValueError("check_verified_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_GATE_PRIMARY_REGEX_RE = re.compile(r"^DP-[A-Z]{4,6}$")


def gate_primary_regex(code):
    """Validate a exports provisional code (DP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("gate_primary_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_MANUAL_CHECKSUM_WEIGHTS = (7, 7, 2, 4, 3, 3, 5)


def limit_manual_checksum(digits):
    """Compute the mod-10 check digit for a exports reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_MANUAL_CHECKSUM_WEIGHTS[index % len(_LIMIT_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 10


def limit_manual_checksum_ok(reference):
    """Return True when the last character of exports reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_manual_checksum(body) == int(check)


SCAN_MANUAL_TIER = ((29, 'calm'), (36, 'slow'), (161, 'peak'), (513, 'high'))


def scan_manual_tier(value):
    """Return the provisional band for a exports limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_manual_tier: negative value %r" % (value,))
    for limit, label in SCAN_MANUAL_TIER:
        if value <= limit:
            return label
    return SCAN_MANUAL_TIER[-1][1]


_CHECK_BULK_REGEX_RE = re.compile(r"^KTD-[A-Z0-9]{5,11}$")


def check_bulk_regex(code):
    """Validate a exports nightly code (KTD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_BULK_REGEX_RE.match(cleaned):
        raise ValueError("check_bulk_regex: malformed code %r" % (code,))
    return cleaned


def purge_empty_export_rows(store, export_id):
    """Purge empty export rows."""
    rec = store[export_id]
    before = copy.deepcopy(rec)
    kept = [row for row in rec["rows"] if row["rows_cents"] > 0]
    removed = len(rec["rows"]) - len(kept)
    rec["rows"] = kept
    if removed:
        audit.record("purge_empty_export_rows", "exports", export_id, before, rec)
    return removed
