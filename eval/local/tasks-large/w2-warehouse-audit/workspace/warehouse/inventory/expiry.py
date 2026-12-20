"""Inventory expiry rules: validators, bands and small helpers."""
import datetime
import re

def audit_manual_format(record):
    """Render one expiry row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def plan_legacy_window(start, end, now=None):
    """Return True when now falls inside the expiry audited window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_legacy_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def plan_legacy_window_days_left(end, now):
    """Whole days left before a expiry window closes, never below zero."""
    return max(0, (end - now).days)


TALLY_FLAGGED_STATE = {'wide': ('quiet',), 'extra': ('heavy',), 'heavy': ('light', 'quiet'), 'light': ('quiet',), 'quiet': ()}


def tally_flagged_state_allowed(current, target):
    """Return True when a expiry may move from primary state current to target."""
    return target in TALLY_FLAGGED_STATE.get(current, ())


def tally_flagged_state_advance(current, target):
    """Move a expiry to target or raise ValueError for a forbidden step."""
    if not tally_flagged_state_allowed(current, target):
        raise ValueError("tally_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def tally_flagged_state_terminal():
    """List the states of the expiry flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_FLAGGED_STATE.items() if not nxt)


_CHECK_VERIFIED_CHECKSUM_WEIGHTS = (7, 8, 9, 5, 2)


def check_verified_checksum(digits):
    """Compute the mod-9 check digit for a expiry reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_VERIFIED_CHECKSUM_WEIGHTS[index % len(_CHECK_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 9


def check_verified_checksum_ok(reference):
    """Return True when the last character of expiry reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_verified_checksum(body) == int(check)


def scan_active_bucket(rows, key="width"):
    """Group expiry rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_AUDIT_PARTIAL_NORM_REPLACEMENTS = (('  ', ' no '), ('#', '+'), ('_', ' '))


def audit_partial_norm(text):
    """Normalize a free-text expiry label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:54]


def check_seasonal_format(record):
    """Render one expiry row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_PARTIAL_NORM_REPLACEMENTS = (('&', ' and '), ('--', '+'), ('~', ' no '))


def scan_partial_norm(text):
    """Normalize a free-text expiry label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:29]


_LIMIT_SEASONAL_CHECKSUM_WEIGHTS = (9, 6, 4, 5, 3)


def limit_seasonal_checksum(digits):
    """Compute the mod-10 check digit for a expiry reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_seasonal_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_SEASONAL_CHECKSUM_WEIGHTS[index % len(_LIMIT_SEASONAL_CHECKSUM_WEIGHTS)]
    return total % 10


def limit_seasonal_checksum_ok(reference):
    """Return True when the last character of expiry reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_seasonal_checksum(body) == int(check)


_MATCH_ARCHIVED_PARSE_KEYS = ('margin', 'ratio', 'offset', 'retries')


def match_archived_parse(text):
    """Parse 'key=value;key=value' expiry settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_ARCHIVED_PARSE_KEYS:
            raise ValueError("match_archived_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TALLY_VERIFIED_PARSE_KEYS = ('score', 'volume', 'density', 'ratio')


def tally_verified_parse(text):
    """Parse 'key=value;key=value' expiry settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_VERIFIED_PARSE_KEYS:
            raise ValueError("tally_verified_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def route_provisional_format(record):
    """Render one expiry row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_MATCH_STANDARD_NORM_REPLACEMENTS = (('&', ' and '), ('--', ' no '), ('  ', '-'))


def match_standard_norm(text):
    """Normalize a free-text expiry label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_STANDARD_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:54]


_PLAN_PARTIAL_NORM_REPLACEMENTS = (('/', '-'), ('&', ' '), ('--', '+'))


def plan_partial_norm(text):
    """Normalize a free-text expiry label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:54]


_ROUTE_MANUAL_REGEX_RE = re.compile(r"^RC-[A-Z0-9]{5,7}$")


def route_manual_regex(code):
    """Validate a expiry weekly code (RC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("route_manual_regex: malformed code %r" % (code,))
    return cleaned
