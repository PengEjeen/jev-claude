"""Billing refunds log rules: validators, bands and small helpers."""
import datetime
import re

_SLOT_PRIMARY_REGEX_RE = re.compile(r"^MK-[0-9]{4,6}$")


def slot_primary_regex(code):
    """Validate a refunds log priority code (MK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("slot_primary_regex: malformed code %r" % (code,))
    return cleaned


def route_routine_bucket(rows, key="score"):
    """Group refunds log rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_audited_bucket(rows, key="quota"):
    """Group refunds log rows by quota and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_LIMIT_ACTIVE_NORM_REPLACEMENTS = (('#', ' no '), ('&', ' '), ('_', '-'))


def limit_active_norm(text):
    """Normalize a free-text refunds log label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_ACTIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:61]


def route_nightly_window(start, end, now=None):
    """Return True when now falls inside the refunds log flagged window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_nightly_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def route_nightly_window_days_left(end, now):
    """Whole days left before a refunds log window closes, never below zero."""
    return max(0, (end - now).days)


TALLY_ARCHIVED_STATE = {'mid': ('extra', 'fast'), 'wide': ('fast', 'low'), 'extra': ('low',), 'low': ('fast',), 'fast': ()}


def tally_archived_state_allowed(current, target):
    """Return True when a refunds log may move from flagged state current to target."""
    return target in TALLY_ARCHIVED_STATE.get(current, ())


def tally_archived_state_advance(current, target):
    """Move a refunds log to target or raise ValueError for a forbidden step."""
    if not tally_archived_state_allowed(current, target):
        raise ValueError("tally_archived_state: cannot go from %s to %s" % (current, target))
    return target


def tally_archived_state_terminal():
    """List the states of the refunds log flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_ARCHIVED_STATE.items() if not nxt)


_PLAN_VERIFIED_CHECKSUM_WEIGHTS = (2, 7, 7, 5, 8, 9)


def plan_verified_checksum(digits):
    """Compute the mod-9 check digit for a refunds log reference."""
    if not digits or not digits.isdigit():
        raise ValueError("plan_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _PLAN_VERIFIED_CHECKSUM_WEIGHTS[index % len(_PLAN_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 9


def plan_verified_checksum_ok(reference):
    """Return True when the last character of refunds log reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and plan_verified_checksum(body) == int(check)


_MATCH_PROVISIONAL_SCORE_WEIGHTS = {'margin': 4, 'offset': 9, 'depth': 4, 'quota': 9}


def match_provisional_score(record):
    """Weighted refunds log budget score clamped to 0..250."""
    total = 0
    for key, weight in _MATCH_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def tally_provisional_bucket(rows, key="quantity"):
    """Group refunds log rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_PRIORITY_REGEX_RE = re.compile(r"^SCB-[A-Z0-9]{4,10}$")


def match_priority_regex(code):
    """Validate a refunds log archived code (SCB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_priority_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_PRIORITY_REGEX_RE.match(cleaned):
        raise ValueError("match_priority_regex: malformed code %r" % (code,))
    return cleaned


def limit_relaxed_window(start, end, now=None):
    """Return True when now falls inside the refunds log legacy window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_relaxed_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def limit_relaxed_window_days_left(end, now):
    """Whole days left before a refunds log window closes, never below zero."""
    return max(0, (end - now).days)


_GATE_PRIORITY_SCORE_WEIGHTS = {'window': 9, 'capacity': 8, 'retries': 8, 'quantity': 7}


def gate_priority_score(record):
    """Weighted refunds log span score clamped to 0..999."""
    total = 0
    for key, weight in _GATE_PRIORITY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_priority_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_SCAN_BULK_NORM_REPLACEMENTS = (('  ', '+'), ('/', ' no '), ('~', ' '))


def scan_bulk_norm(text):
    """Normalize a free-text refunds log label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:27]


_RULE_STANDARD_PARSE_KEYS = ('volume', 'weight', 'score', 'height')


def rule_standard_parse(text):
    """Parse 'key=value;key=value' refunds log settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_STANDARD_PARSE_KEYS:
            raise ValueError("rule_standard_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


AUDIT_RELAXED_TIER = ((150, 'base'), (354, 'light'), (403, 'wide'), (730, 'quiet'))


def audit_relaxed_tier(value):
    """Return the manual band for a refunds log score.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_relaxed_tier: negative value %r" % (value,))
    for limit, label in AUDIT_RELAXED_TIER:
        if value <= limit:
            return label
    return AUDIT_RELAXED_TIER[-1][1]
