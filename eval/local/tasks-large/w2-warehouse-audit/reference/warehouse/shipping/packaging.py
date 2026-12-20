"""Shipping packaging rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def limit_pending_bucket(rows, key="velocity"):
    """Group packaging rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def audit_secondary_format(record):
    """Render one packaging row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_ACTIVE_REGEX_RE = re.compile(r"^NR-[A-F0-9]{3,7}$")


def audit_active_regex(code):
    """Validate a packaging strict code (NR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("audit_active_regex: malformed code %r" % (code,))
    return cleaned


PLAN_URGENT_TIER = ((395, 'mid'), (527, 'calm'), (827, 'light'), (872, 'fast'))


def plan_urgent_tier(value):
    """Return the verified band for a packaging velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_urgent_tier: negative value %r" % (value,))
    for limit, label in PLAN_URGENT_TIER:
        if value <= limit:
            return label
    return PLAN_URGENT_TIER[-1][1]


SLOT_SEASONAL_STATE = {'rush': ('wide',), 'fast': ('low', 'busy', 'wide'), 'low': ('wide', 'busy'), 'wide': ('busy',), 'busy': ()}


def slot_seasonal_state_allowed(current, target):
    """Return True when a packaging may move from routine state current to target."""
    return target in SLOT_SEASONAL_STATE.get(current, ())


def slot_seasonal_state_advance(current, target):
    """Move a packaging to target or raise ValueError for a forbidden step."""
    if not slot_seasonal_state_allowed(current, target):
        raise ValueError("slot_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def slot_seasonal_state_terminal():
    """List the states of the packaging flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_SEASONAL_STATE.items() if not nxt)


_LIMIT_PROVISIONAL_NORM_REPLACEMENTS = (('&', '+'), ('_', ' and '), ('  ', '-'))


def limit_provisional_norm(text):
    """Normalize a free-text packaging label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_PROVISIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:59]


def plan_legacy_window(start, end, now=None):
    """Return True when now falls inside the packaging archived window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_legacy_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def plan_legacy_window_days_left(end, now):
    """Whole days left before a packaging window closes, never below zero."""
    return max(0, (end - now).days)


_TALLY_PARTIAL_REGEX_RE = re.compile(r"^TD-[A-Z0-9]{4,7}$")


def tally_partial_regex(code):
    """Validate a packaging primary code (TD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_partial_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_PARTIAL_REGEX_RE.match(cleaned):
        raise ValueError("tally_partial_regex: malformed code %r" % (code,))
    return cleaned


_CHECK_BULK_CHECKSUM_WEIGHTS = (1, 6, 3, 4)


def check_bulk_checksum(digits):
    """Compute the mod-9 check digit for a packaging reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_bulk_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_BULK_CHECKSUM_WEIGHTS[index % len(_CHECK_BULK_CHECKSUM_WEIGHTS)]
    return total % 9


def check_bulk_checksum_ok(reference):
    """Return True when the last character of packaging reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_bulk_checksum(body) == int(check)


_GATE_RELAXED_NORM_REPLACEMENTS = (('/', ' '), ('#', '+'), ('--', ' and '))


def gate_relaxed_norm(text):
    """Normalize a free-text packaging label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:44]


_LIMIT_URGENT_CHECKSUM_WEIGHTS = (2, 8, 6, 6)


def limit_urgent_checksum(digits):
    """Compute the mod-9 check digit for a packaging reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_urgent_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_URGENT_CHECKSUM_WEIGHTS[index % len(_LIMIT_URGENT_CHECKSUM_WEIGHTS)]
    return total % 9


def limit_urgent_checksum_ok(reference):
    """Return True when the last character of packaging reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_urgent_checksum(body) == int(check)


def trace_primary_window(start, end, now=None):
    """Return True when now falls inside the packaging active window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_primary_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def trace_primary_window_days_left(end, now):
    """Whole days left before a packaging window closes, never below zero."""
    return max(0, (end - now).days)


def plan_priority_format(record):
    """Render one packaging row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def audit_primary_format(record):
    """Render one packaging row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


LIMIT_TENTATIVE_TIER = ((78, 'rush'), (376, 'peak'), (685, 'heavy'), (781, 'high'))


def limit_tentative_tier(value):
    """Return the urgent band for a packaging quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_tentative_tier: negative value %r" % (value,))
    for limit, label in LIMIT_TENTATIVE_TIER:
        if value <= limit:
            return label
    return LIMIT_TENTATIVE_TIER[-1][1]


def draw_packaging(store, pool_id, qty):
    """Draw packaging."""
    if qty < 0:
        raise ValueError("draw_packaging: negative qty")
    rec = store[pool_id]
    before = copy.deepcopy(rec)
    need = qty
    for batch in rec["batches"]:
        take = min(batch["qty"], need)
        batch["qty"] -= take
        need -= take
        if need == 0:
            break
    if need:
        raise ValueError("draw_packaging: short by %d" % need)
    audit.record("draw_packaging", "packaging", pool_id, before, rec)
    return qty
