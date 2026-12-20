"""Inventory labels rules: validators, bands and small helpers."""
import datetime
import re

_SLOT_PROVISIONAL_PARSE_KEYS = ('retries', 'width', 'limit', 'ratio')


def slot_provisional_parse(text):
    """Parse 'key=value;key=value' labels settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_PROVISIONAL_PARSE_KEYS:
            raise ValueError("slot_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def trace_priority_format(record):
    """Render one labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_URGENT_PARSE_KEYS = ('window', 'retries', 'density', 'span')


def tally_urgent_parse(text):
    """Parse 'key=value;key=value' labels settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_URGENT_PARSE_KEYS:
            raise ValueError("tally_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def audit_pending_window(start, end, now=None):
    """Return True when now falls inside the labels bulk window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def audit_pending_window_days_left(end, now):
    """Whole days left before a labels window closes, never below zero."""
    return max(0, (end - now).days)


def scan_bulk_window(start, end, now=None):
    """Return True when now falls inside the labels verified window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def scan_bulk_window_days_left(end, now):
    """Whole days left before a labels window closes, never below zero."""
    return max(0, (end - now).days)


def gate_flagged_bucket(rows, key="level"):
    """Group labels rows by level and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_RELAXED_REGEX_RE = re.compile(r"^PRK-[0-9]{5,9}$")


def match_relaxed_regex(code):
    """Validate a labels archived code (PRK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("match_relaxed_regex: malformed code %r" % (code,))
    return cleaned


def limit_audited_bucket(rows, key="count"):
    """Group labels rows by count and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def route_secondary_format(record):
    """Render one labels row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def slot_regional_bucket(rows, key="budget"):
    """Group labels rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_ARCHIVED_NORM_REPLACEMENTS = (('/', '+'), ('&', '-'), ('--', ' and '))


def check_archived_norm(text):
    """Normalize a free-text labels label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_ARCHIVED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:54]


_LIMIT_PENDING_CHECKSUM_WEIGHTS = (6, 4, 5, 1, 1, 4)


def limit_pending_checksum(digits):
    """Compute the mod-9 check digit for a labels reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_pending_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_PENDING_CHECKSUM_WEIGHTS[index % len(_LIMIT_PENDING_CHECKSUM_WEIGHTS)]
    return total % 9


def limit_pending_checksum_ok(reference):
    """Return True when the last character of labels reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_pending_checksum(body) == int(check)


GATE_WEEKLY_STATE = {'fast': ('heavy', 'extra'), 'thin': ('heavy',), 'bulk': ('heavy',), 'extra': ('heavy',), 'heavy': ()}


def gate_weekly_state_allowed(current, target):
    """Return True when a labels may move from primary state current to target."""
    return target in GATE_WEEKLY_STATE.get(current, ())


def gate_weekly_state_advance(current, target):
    """Move a labels to target or raise ValueError for a forbidden step."""
    if not gate_weekly_state_allowed(current, target):
        raise ValueError("gate_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def gate_weekly_state_terminal():
    """List the states of the labels flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_WEEKLY_STATE.items() if not nxt)


_MATCH_URGENT_SCORE_WEIGHTS = {'window': 2, 'level': 5, 'retries': 1, 'limit': 5}


def match_urgent_score(record):
    """Weighted labels offset score clamped to 0..250."""
    total = 0
    for key, weight in _MATCH_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_AUDIT_VERIFIED_NORM_REPLACEMENTS = (('#', ' and '), ('&', ' no '), ('  ', '-'))


def audit_verified_norm(text):
    """Normalize a free-text labels label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_VERIFIED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:38]


def format_bin_label(rec):
    """One display line for a record."""
    return "%-8s %6d %s" % (rec["status"], rec["on_hand"], "*" if rec.get("reserved") else "-")
