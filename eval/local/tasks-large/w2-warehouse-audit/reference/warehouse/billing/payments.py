"""Billing payments rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_SLOT_LEGACY_CHECKSUM_WEIGHTS = (3, 4, 3, 8)


def slot_legacy_checksum(digits):
    """Compute the mod-7 check digit for a payments reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_LEGACY_CHECKSUM_WEIGHTS[index % len(_SLOT_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 7


def slot_legacy_checksum_ok(reference):
    """Return True when the last character of payments reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_legacy_checksum(body) == int(check)


def limit_routine_window(start, end, now=None):
    """Return True when now falls inside the payments primary window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_routine_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def limit_routine_window_days_left(end, now):
    """Whole days left before a payments window closes, never below zero."""
    return max(0, (end - now).days)


def tally_partial_format(record):
    """Render one payments row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class AuditActiveClass(object):
    """A payments record with capacity and span limits."""

    MAX_CAPACITY = 100

    def __init__(self, ident, capacity, span=0):
        if not ident:
            raise ValueError("AuditActiveClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("AuditActiveClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "span": self.span}

    def is_over(self):
        """True when span exceeds 2x the capacity."""
        return self.span > self.capacity * 2

    def __repr__(self):
        return "AuditActiveClass(%r, capacity=%r)" % (self.ident, self.capacity)


_AUDIT_FLAGGED_REGEX_RE = re.compile(r"^WGE-[A-Z]{3,6}$")


def audit_flagged_regex(code):
    """Validate a payments routine code (WGE-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_flagged_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_FLAGGED_REGEX_RE.match(cleaned):
        raise ValueError("audit_flagged_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_PARTIAL_REGEX_RE = re.compile(r"^DFE-[A-Z0-9]{3,5}$")


def scan_partial_regex(code):
    """Validate a payments tentative code (DFE-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_partial_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_PARTIAL_REGEX_RE.match(cleaned):
        raise ValueError("scan_partial_regex: malformed code %r" % (code,))
    return cleaned


def plan_priority_window(start, end, now=None):
    """Return True when now falls inside the payments priority window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def plan_priority_window_days_left(end, now):
    """Whole days left before a payments window closes, never below zero."""
    return max(0, (end - now).days)


_RULE_RELAXED_SCORE_WEIGHTS = {'score': 8, 'velocity': 6, 'level': 1, 'rank': 7}


def rule_relaxed_score(record):
    """Weighted payments rank score clamped to 0..250."""
    total = 0
    for key, weight in _RULE_RELAXED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_relaxed_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


class LimitPendingClass(object):
    """A payments record with ratio and quota limits."""

    MAX_RATIO = 100

    def __init__(self, ident, ratio, quota=0):
        if not ident:
            raise ValueError("LimitPendingClass needs an ident")
        if not 0 <= ratio <= self.MAX_RATIO:
            raise ValueError("LimitPendingClass ratio out of range: %r" % (ratio,))
        self.ident = ident
        self.ratio = ratio
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "ratio": self.ratio, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 4x the ratio."""
        return self.quota > self.ratio * 4

    def __repr__(self):
        return "LimitPendingClass(%r, ratio=%r)" % (self.ident, self.ratio)


def match_pending_format(record):
    """Render one payments row as a fixed-width text line."""
    name = str(record.get("name", ""))[:15]
    return "%-15s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def audit_verified_bucket(rows, key="window"):
    """Group payments rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_ROUTINE_PARSE_KEYS = ('quota', 'ratio', 'window', 'quantity')


def match_routine_parse(text):
    """Parse 'key=value;key=value' payments settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_ROUTINE_PARSE_KEYS:
            raise ValueError("match_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SCAN_PARTIAL_CHECKSUM_WEIGHTS = (7, 9, 5, 1, 3, 9)


def scan_partial_checksum(digits):
    """Compute the mod-10 check digit for a payments reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_partial_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_PARTIAL_CHECKSUM_WEIGHTS[index % len(_SCAN_PARTIAL_CHECKSUM_WEIGHTS)]
    return total % 10


def scan_partial_checksum_ok(reference):
    """Return True when the last character of payments reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_partial_checksum(body) == int(check)


_RULE_NIGHTLY_REGEX_RE = re.compile(r"^THL-[A-Z0-9]{5,11}$")


def rule_nightly_regex(code):
    """Validate a payments seasonal code (THL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("rule_nightly_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_WEEKLY_NORM_REPLACEMENTS = (('~', ' and '), ('/', ' '), ('#', ' no '))


def match_weekly_norm(text):
    """Normalize a free-text payments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:24]


def apply_payment(store, acct_id, amount_cents):
    """Apply payment."""
    if amount_cents < 0:
        raise ValueError("apply_payment: negative amount_cents")
    rec = store[acct_id]
    if amount_cents > rec["owed_cents"]:
        raise ValueError("apply_payment: only %d left" % rec["owed_cents"])
    before = copy.deepcopy(rec)
    rec["owed_cents"] -= amount_cents
    audit.record("apply_payment", "payments", acct_id, before, rec)
    return rec["owed_cents"]
