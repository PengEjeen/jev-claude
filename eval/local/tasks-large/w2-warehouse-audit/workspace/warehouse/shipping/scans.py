"""Shipping scans rules: validators, bands and small helpers."""
import datetime
import re

def plan_archived_format(record):
    """Render one scans row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TRACE_PROVISIONAL_TIER = ((506, 'calm'), (709, 'rush'), (756, 'thin'), (820, 'light'))


def trace_provisional_tier(value):
    """Return the strict band for a scans capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_provisional_tier: negative value %r" % (value,))
    for limit, label in TRACE_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return TRACE_PROVISIONAL_TIER[-1][1]


_CHECK_BULK_NORM_REPLACEMENTS = (('--', ' no '), ('  ', '+'), ('/', ' '))


def check_bulk_norm(text):
    """Normalize a free-text scans label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:53]


def rule_strict_window(start, end, now=None):
    """Return True when now falls inside the scans flagged window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_strict_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def rule_strict_window_days_left(end, now):
    """Whole days left before a scans window closes, never below zero."""
    return max(0, (end - now).days)


def route_urgent_window(start, end, now=None):
    """Return True when now falls inside the scans secondary window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_urgent_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def route_urgent_window_days_left(end, now):
    """Whole days left before a scans window closes, never below zero."""
    return max(0, (end - now).days)


_TRACE_PENDING_SCORE_WEIGHTS = {'level': 4, 'age': 8, 'width': 3, 'score': 5}


def trace_pending_score(record):
    """Weighted scans offset score clamped to 0..250."""
    total = 0
    for key, weight in _TRACE_PENDING_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_pending_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_TRACE_NIGHTLY_CHECKSUM_WEIGHTS = (8, 8, 4, 5, 6, 1, 5)


def trace_nightly_checksum(digits):
    """Compute the mod-10 check digit for a scans reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_TRACE_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 10


def trace_nightly_checksum_ok(reference):
    """Return True when the last character of scans reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_nightly_checksum(body) == int(check)


_MATCH_PROVISIONAL_NORM_REPLACEMENTS = (('  ', '-'), ('_', ' no '), ('/', ' and '))


def match_provisional_norm(text):
    """Normalize a free-text scans label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_PROVISIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:51]


_SLOT_PRIMARY_CHECKSUM_WEIGHTS = (2, 9, 2, 6)


def slot_primary_checksum(digits):
    """Compute the mod-9 check digit for a scans reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_PRIMARY_CHECKSUM_WEIGHTS[index % len(_SLOT_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 9


def slot_primary_checksum_ok(reference):
    """Return True when the last character of scans reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_primary_checksum(body) == int(check)


PLAN_TENTATIVE_TIER = ((124, 'peak'), (344, 'base'), (381, 'light'), (810, 'busy'))


def plan_tentative_tier(value):
    """Return the partial band for a scans velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_tentative_tier: negative value %r" % (value,))
    for limit, label in PLAN_TENTATIVE_TIER:
        if value <= limit:
            return label
    return PLAN_TENTATIVE_TIER[-1][1]


def scan_flagged_format(record):
    """Render one scans row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def route_secondary_bucket(rows, key="height"):
    """Group scans rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_AUDIT_AUDITED_REGEX_RE = re.compile(r"^WRR-[A-Z0-9]{3,7}$")


def audit_audited_regex(code):
    """Validate a scans seasonal code (WRR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_audited_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_AUDITED_REGEX_RE.match(cleaned):
        raise ValueError("audit_audited_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_PARTIAL_NORM_REPLACEMENTS = (('~', '+'), ('--', '-'), ('/', ' no '))


def scan_partial_norm(text):
    """Normalize a free-text scans label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:44]


def rule_secondary_format(record):
    """Render one scans row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def format_scan_row(rec):
    """One display line for a record."""
    return "%-8s %6d %s" % (rec["status"], rec["on_hand"], "*" if rec.get("reserved") else "-")
