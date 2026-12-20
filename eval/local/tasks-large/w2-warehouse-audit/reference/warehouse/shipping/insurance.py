"""Shipping insurance rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

class LimitAuditedClass(object):
    """A insurance record with quantity and age limits."""

    MAX_QUANTITY = 500

    def __init__(self, ident, quantity, age=0):
        if not ident:
            raise ValueError("LimitAuditedClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("LimitAuditedClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.age = age

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "age": self.age}

    def is_over(self):
        """True when age exceeds 3x the quantity."""
        return self.age > self.quantity * 3

    def __repr__(self):
        return "LimitAuditedClass(%r, quantity=%r)" % (self.ident, self.quantity)


_TALLY_VERIFIED_PARSE_KEYS = ('score', 'width', 'level', 'quantity')


def tally_verified_parse(text):
    """Parse 'key=value;key=value' insurance settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_VERIFIED_PARSE_KEYS:
            raise ValueError("tally_verified_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def gate_provisional_window(start, end, now=None):
    """Return True when now falls inside the insurance provisional window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def gate_provisional_window_days_left(end, now):
    """Whole days left before a insurance window closes, never below zero."""
    return max(0, (end - now).days)


def scan_strict_format(record):
    """Render one insurance row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_SLOT_TENTATIVE_REGEX_RE = re.compile(r"^FW-[A-Z]{4,8}$")


def slot_tentative_regex(code):
    """Validate a insurance seasonal code (FW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_tentative_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_TENTATIVE_REGEX_RE.match(cleaned):
        raise ValueError("slot_tentative_regex: malformed code %r" % (code,))
    return cleaned


MATCH_PARTIAL_TIER = ((39, 'quiet'), (249, 'base'), (411, 'light'), (814, 'wide'))


def match_partial_tier(value):
    """Return the weekly band for a insurance budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_partial_tier: negative value %r" % (value,))
    for limit, label in MATCH_PARTIAL_TIER:
        if value <= limit:
            return label
    return MATCH_PARTIAL_TIER[-1][1]


def trace_legacy_window(start, end, now=None):
    """Return True when now falls inside the insurance seasonal window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_legacy_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def trace_legacy_window_days_left(end, now):
    """Whole days left before a insurance window closes, never below zero."""
    return max(0, (end - now).days)


AUDIT_SEASONAL_TIER = ((191, 'thin'), (201, 'low'), (515, 'heavy'), (630, 'mid'))


def audit_seasonal_tier(value):
    """Return the verified band for a insurance capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_seasonal_tier: negative value %r" % (value,))
    for limit, label in AUDIT_SEASONAL_TIER:
        if value <= limit:
            return label
    return AUDIT_SEASONAL_TIER[-1][1]


def rule_standard_window(start, end, now=None):
    """Return True when now falls inside the insurance bulk window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def rule_standard_window_days_left(end, now):
    """Whole days left before a insurance window closes, never below zero."""
    return max(0, (end - now).days)


_SCAN_REGIONAL_NORM_REPLACEMENTS = (('--', ' and '), ('#', '+'), ('/', ' no '))


def scan_regional_norm(text):
    """Normalize a free-text insurance label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:41]


class CheckTentativeClass(object):
    """A insurance record with margin and depth limits."""

    MAX_MARGIN = 100

    def __init__(self, ident, margin, depth=0):
        if not ident:
            raise ValueError("CheckTentativeClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("CheckTentativeClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 4x the margin."""
        return self.depth > self.margin * 4

    def __repr__(self):
        return "CheckTentativeClass(%r, margin=%r)" % (self.ident, self.margin)


_PLAN_PRIMARY_CHECKSUM_WEIGHTS = (6, 6, 8, 6, 3, 4, 4)


def plan_primary_checksum(digits):
    """Compute the mod-9 check digit for a insurance reference."""
    if not digits or not digits.isdigit():
        raise ValueError("plan_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _PLAN_PRIMARY_CHECKSUM_WEIGHTS[index % len(_PLAN_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 9


def plan_primary_checksum_ok(reference):
    """Return True when the last character of insurance reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and plan_primary_checksum(body) == int(check)


_TALLY_PRIORITY_REGEX_RE = re.compile(r"^AFN-[0-9]{4,10}$")


def tally_priority_regex(code):
    """Validate a insurance routine code (AFN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_priority_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_PRIORITY_REGEX_RE.match(cleaned):
        raise ValueError("tally_priority_regex: malformed code %r" % (code,))
    return cleaned


_AUDIT_PRIMARY_CHECKSUM_WEIGHTS = (6, 1, 9, 2)


def audit_primary_checksum(digits):
    """Compute the mod-9 check digit for a insurance reference."""
    if not digits or not digits.isdigit():
        raise ValueError("audit_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _AUDIT_PRIMARY_CHECKSUM_WEIGHTS[index % len(_AUDIT_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 9


def audit_primary_checksum_ok(reference):
    """Return True when the last character of insurance reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and audit_primary_checksum(body) == int(check)


_CHECK_BULK_REGEX_RE = re.compile(r"^LK-[0-9]{6,11}$")


def check_bulk_regex(code):
    """Validate a insurance weekly code (LK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_BULK_REGEX_RE.match(cleaned):
        raise ValueError("check_bulk_regex: malformed code %r" % (code,))
    return cleaned


def raise_insured_value(store, parcel_id, value_cents):
    """Raise insured value."""
    if value_cents < 0:
        raise ValueError("raise_insured_value: negative value_cents")
    rec = store.get(parcel_id)
    if rec is None or rec["status"] != "open":
        return False
    before = copy.deepcopy(rec)
    rec["insured_cents"] += value_cents
    audit.record("raise_insured_value", "insurance", parcel_id, before, rec)
    return True
