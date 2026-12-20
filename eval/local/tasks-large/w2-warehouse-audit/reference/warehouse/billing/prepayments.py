"""Billing prepayments rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def limit_provisional_bucket(rows, key="window"):
    """Group prepayments rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def audit_standard_window(start, end, now=None):
    """Return True when now falls inside the prepayments provisional window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def audit_standard_window_days_left(end, now):
    """Whole days left before a prepayments window closes, never below zero."""
    return max(0, (end - now).days)


def gate_regional_window(start, end, now=None):
    """Return True when now falls inside the prepayments routine window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_regional_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def gate_regional_window_days_left(end, now):
    """Whole days left before a prepayments window closes, never below zero."""
    return max(0, (end - now).days)


CHECK_SECONDARY_STATE = {'mid': ('peak',), 'low': ('peak', 'thin', 'wide'), 'peak': ('thin', 'wide'), 'wide': ('thin',), 'thin': ()}


def check_secondary_state_allowed(current, target):
    """Return True when a prepayments may move from relaxed state current to target."""
    return target in CHECK_SECONDARY_STATE.get(current, ())


def check_secondary_state_advance(current, target):
    """Move a prepayments to target or raise ValueError for a forbidden step."""
    if not check_secondary_state_allowed(current, target):
        raise ValueError("check_secondary_state: cannot go from %s to %s" % (current, target))
    return target


def check_secondary_state_terminal():
    """List the states of the prepayments flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_SECONDARY_STATE.items() if not nxt)


def tally_verified_bucket(rows, key="count"):
    """Group prepayments rows by count and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def match_bulk_format(record):
    """Render one prepayments row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SCAN_NIGHTLY_NORM_REPLACEMENTS = (('  ', '+'), ('~', '-'), ('--', ' and '))


def scan_nightly_norm(text):
    """Normalize a free-text prepayments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:53]


ROUTE_SECONDARY_TIER = ((330, 'peak'), (425, 'base'), (516, 'slow'), (592, 'low'))


def route_secondary_tier(value):
    """Return the pending band for a prepayments retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_secondary_tier: negative value %r" % (value,))
    for limit, label in ROUTE_SECONDARY_TIER:
        if value <= limit:
            return label
    return ROUTE_SECONDARY_TIER[-1][1]


_RULE_WEEKLY_NORM_REPLACEMENTS = (('~', ' '), ('_', '+'), ('&', ' no '))


def rule_weekly_norm(text):
    """Normalize a free-text prepayments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:49]


def check_priority_bucket(rows, key="offset"):
    """Group prepayments rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


LIMIT_PRIMARY_STATE = {'fast': ('busy', 'extra', 'peak', 'calm'), 'extra': ('calm', 'busy'), 'peak': ('calm',), 'calm': ('busy',), 'busy': ()}


def limit_primary_state_allowed(current, target):
    """Return True when a prepayments may move from regional state current to target."""
    return target in LIMIT_PRIMARY_STATE.get(current, ())


def limit_primary_state_advance(current, target):
    """Move a prepayments to target or raise ValueError for a forbidden step."""
    if not limit_primary_state_allowed(current, target):
        raise ValueError("limit_primary_state: cannot go from %s to %s" % (current, target))
    return target


def limit_primary_state_terminal():
    """List the states of the prepayments flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_PRIMARY_STATE.items() if not nxt)


TALLY_ACTIVE_TIER = ((353, 'extra'), (641, 'bulk'), (721, 'rush'), (726, 'calm'))


def tally_active_tier(value):
    """Return the primary band for a prepayments quota.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_active_tier: negative value %r" % (value,))
    for limit, label in TALLY_ACTIVE_TIER:
        if value <= limit:
            return label
    return TALLY_ACTIVE_TIER[-1][1]


_PLAN_PRIORITY_REGEX_RE = re.compile(r"^SS-[A-Z]{3,7}$")


def plan_priority_regex(code):
    """Validate a prepayments audited code (SS-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_priority_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_PRIORITY_REGEX_RE.match(cleaned):
        raise ValueError("plan_priority_regex: malformed code %r" % (code,))
    return cleaned


_AUDIT_RELAXED_SCORE_WEIGHTS = {'age': 7, 'budget': 3, 'width': 2, 'span': 3}


def audit_relaxed_score(record):
    """Weighted prepayments ratio score clamped to 0..100."""
    total = 0
    for key, weight in _AUDIT_RELAXED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_relaxed_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_SCAN_WEEKLY_CHECKSUM_WEIGHTS = (9, 3, 7, 5, 6)


def scan_weekly_checksum(digits):
    """Compute the mod-7 check digit for a prepayments reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_weekly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_WEEKLY_CHECKSUM_WEIGHTS[index % len(_SCAN_WEEKLY_CHECKSUM_WEIGHTS)]
    return total % 7


def scan_weekly_checksum_ok(reference):
    """Return True when the last character of prepayments reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_weekly_checksum(body) == int(check)


def top_up_prepayment(store, acct_id, amount_cents):
    """Top up prepayment."""
    if amount_cents < 0:
        raise ValueError("top_up_prepayment: negative amount_cents")
    rec = store.get(acct_id)
    if rec is None or rec["status"] != "open":
        return False
    before = copy.deepcopy(rec)
    rec["prepaid_cents"] += amount_cents
    audit.record("top_up_prepayment", "prepayments", acct_id, before, rec)
    return True
