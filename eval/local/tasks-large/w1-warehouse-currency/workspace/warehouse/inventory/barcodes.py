"""Inventory barcodes rules: validators, bands and small helpers."""
import datetime
import re

def check_flagged_bucket(rows, key="quantity"):
    """Group barcodes rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SCAN_PRIMARY_CHECKSUM_WEIGHTS = (2, 3, 5, 7, 5)


def scan_primary_checksum(digits):
    """Compute the mod-10 check digit for a barcodes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_PRIMARY_CHECKSUM_WEIGHTS[index % len(_SCAN_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 10


def scan_primary_checksum_ok(reference):
    """Return True when the last character of barcodes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_primary_checksum(body) == int(check)


def plan_provisional_window(start, end, now=None):
    """Return True when now falls inside the barcodes secondary window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_provisional_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def plan_provisional_window_days_left(end, now):
    """Whole days left before a barcodes window closes, never below zero."""
    return max(0, (end - now).days)


def limit_strict_format(record):
    """Render one barcodes row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def match_legacy_bucket(rows, key="retries"):
    """Group barcodes rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def slot_priority_window(start, end, now=None):
    """Return True when now falls inside the barcodes bulk window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_priority_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def slot_priority_window_days_left(end, now):
    """Whole days left before a barcodes window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_RELAXED_REGEX_RE = re.compile(r"^DPM-[A-F0-9]{5,11}$")


def audit_relaxed_regex(code):
    """Validate a barcodes routine code (DPM-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("audit_relaxed_regex: malformed code %r" % (code,))
    return cleaned


def gate_relaxed_bucket(rows, key="offset"):
    """Group barcodes rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TALLY_FLAGGED_CHECKSUM_WEIGHTS = (6, 9, 6, 2, 2, 8, 9)


def tally_flagged_checksum(digits):
    """Compute the mod-10 check digit for a barcodes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_flagged_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_FLAGGED_CHECKSUM_WEIGHTS[index % len(_TALLY_FLAGGED_CHECKSUM_WEIGHTS)]
    return total % 10


def tally_flagged_checksum_ok(reference):
    """Return True when the last character of barcodes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_flagged_checksum(body) == int(check)


_LIMIT_ACTIVE_CHECKSUM_WEIGHTS = (9, 9, 7, 9)


def limit_active_checksum(digits):
    """Compute the mod-7 check digit for a barcodes reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_active_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_ACTIVE_CHECKSUM_WEIGHTS[index % len(_LIMIT_ACTIVE_CHECKSUM_WEIGHTS)]
    return total % 7


def limit_active_checksum_ok(reference):
    """Return True when the last character of barcodes reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_active_checksum(body) == int(check)


class AuditWeeklyClass(object):
    """A barcodes record with limit and width limits."""

    MAX_LIMIT = 1000

    def __init__(self, ident, limit, width=0):
        if not ident:
            raise ValueError("AuditWeeklyClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("AuditWeeklyClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.width = width

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "width": self.width}

    def is_over(self):
        """True when width exceeds 5x the limit."""
        return self.width > self.limit * 5

    def __repr__(self):
        return "AuditWeeklyClass(%r, limit=%r)" % (self.ident, self.limit)


def match_partial_window(start, end, now=None):
    """Return True when now falls inside the barcodes relaxed window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def match_partial_window_days_left(end, now):
    """Whole days left before a barcodes window closes, never below zero."""
    return max(0, (end - now).days)


MATCH_FLAGGED_TIER = ((140, 'low'), (210, 'base'), (292, 'quiet'), (474, 'rush'))


def match_flagged_tier(value):
    """Return the urgent band for a barcodes limit.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_flagged_tier: negative value %r" % (value,))
    for limit, label in MATCH_FLAGGED_TIER:
        if value <= limit:
            return label
    return MATCH_FLAGGED_TIER[-1][1]


RULE_FLAGGED_TIER = ((173, 'rush'), (222, 'high'), (369, 'slow'), (761, 'bulk'))


def rule_flagged_tier(value):
    """Return the partial band for a barcodes capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_flagged_tier: negative value %r" % (value,))
    for limit, label in RULE_FLAGGED_TIER:
        if value <= limit:
            return label
    return RULE_FLAGGED_TIER[-1][1]


_MATCH_AUDITED_REGEX_RE = re.compile(r"^JA-[0-9]{5,8}$")


def match_audited_regex(code):
    """Validate a barcodes strict code (JA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_audited_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_AUDITED_REGEX_RE.match(cleaned):
        raise ValueError("match_audited_regex: malformed code %r" % (code,))
    return cleaned
