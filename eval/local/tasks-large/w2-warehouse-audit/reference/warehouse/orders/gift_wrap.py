"""Orders gift wrap rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

GATE_SEASONAL_TIER = ((184, 'bulk'), (204, 'low'), (259, 'busy'), (658, 'rush'))


def gate_seasonal_tier(value):
    """Return the archived band for a gift wrap depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_seasonal_tier: negative value %r" % (value,))
    for limit, label in GATE_SEASONAL_TIER:
        if value <= limit:
            return label
    return GATE_SEASONAL_TIER[-1][1]


TALLY_SEASONAL_STATE = {'quiet': ('light',), 'light': ('mid',), 'bulk': ('slow', 'mid'), 'mid': ('slow',), 'slow': ()}


def tally_seasonal_state_allowed(current, target):
    """Return True when a gift wrap may move from partial state current to target."""
    return target in TALLY_SEASONAL_STATE.get(current, ())


def tally_seasonal_state_advance(current, target):
    """Move a gift wrap to target or raise ValueError for a forbidden step."""
    if not tally_seasonal_state_allowed(current, target):
        raise ValueError("tally_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def tally_seasonal_state_terminal():
    """List the states of the gift wrap flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_SEASONAL_STATE.items() if not nxt)


_SCAN_PRIMARY_CHECKSUM_WEIGHTS = (8, 2, 3, 5, 5, 4)


def scan_primary_checksum(digits):
    """Compute the mod-7 check digit for a gift wrap reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_primary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_PRIMARY_CHECKSUM_WEIGHTS[index % len(_SCAN_PRIMARY_CHECKSUM_WEIGHTS)]
    return total % 7


def scan_primary_checksum_ok(reference):
    """Return True when the last character of gift wrap reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_primary_checksum(body) == int(check)


_SCAN_LEGACY_REGEX_RE = re.compile(r"^AA-[A-Z0-9]{3,8}$")


def scan_legacy_regex(code):
    """Validate a gift wrap bulk code (AA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_legacy_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_LEGACY_REGEX_RE.match(cleaned):
        raise ValueError("scan_legacy_regex: malformed code %r" % (code,))
    return cleaned


_SLOT_BULK_SCORE_WEIGHTS = {'ratio': 4, 'age': 3, 'depth': 8, 'quota': 1}


def slot_bulk_score(record):
    """Weighted gift wrap rank score clamped to 0..100."""
    total = 0
    for key, weight in _SLOT_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


def gate_audited_window(start, end, now=None):
    """Return True when now falls inside the gift wrap audited window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_audited_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def gate_audited_window_days_left(end, now):
    """Whole days left before a gift wrap window closes, never below zero."""
    return max(0, (end - now).days)


def gate_archived_window(start, end, now=None):
    """Return True when now falls inside the gift wrap routine window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def gate_archived_window_days_left(end, now):
    """Whole days left before a gift wrap window closes, never below zero."""
    return max(0, (end - now).days)


RULE_VERIFIED_STATE = {'heavy': ('quiet', 'light', 'mid'), 'mid': ('quiet', 'light', 'rush'), 'quiet': ('rush', 'light'), 'light': ('rush',), 'rush': ()}


def rule_verified_state_allowed(current, target):
    """Return True when a gift wrap may move from pending state current to target."""
    return target in RULE_VERIFIED_STATE.get(current, ())


def rule_verified_state_advance(current, target):
    """Move a gift wrap to target or raise ValueError for a forbidden step."""
    if not rule_verified_state_allowed(current, target):
        raise ValueError("rule_verified_state: cannot go from %s to %s" % (current, target))
    return target


def rule_verified_state_terminal():
    """List the states of the gift wrap flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_VERIFIED_STATE.items() if not nxt)


def scan_tentative_format(record):
    """Render one gift wrap row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_BULK_NORM_REPLACEMENTS = (('&', ' and '), ('  ', '+'), ('#', '-'))


def tally_bulk_norm(text):
    """Normalize a free-text gift wrap label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:45]


def plan_seasonal_bucket(rows, key="volume"):
    """Group gift wrap rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class TallyStrictClass(object):
    """A gift wrap record with limit and budget limits."""

    MAX_LIMIT = 100

    def __init__(self, ident, limit, budget=0):
        if not ident:
            raise ValueError("TallyStrictClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("TallyStrictClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 2x the limit."""
        return self.budget > self.limit * 2

    def __repr__(self):
        return "TallyStrictClass(%r, limit=%r)" % (self.ident, self.limit)


_CHECK_SECONDARY_PARSE_KEYS = ('level', 'ratio', 'quota', 'volume')


def check_secondary_parse(text):
    """Parse 'key=value;key=value' gift wrap settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_SECONDARY_PARSE_KEYS:
            raise ValueError("check_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_ROUTINE_SCORE_WEIGHTS = {'retries': 2, 'limit': 2, 'margin': 8, 'level': 7}


def match_routine_score(record):
    """Weighted gift wrap height score clamped to 0..100."""
    total = 0
    for key, weight in _MATCH_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_SLOT_SEASONAL_CHECKSUM_WEIGHTS = (7, 9, 5, 4, 7, 8)


def slot_seasonal_checksum(digits):
    """Compute the mod-10 check digit for a gift wrap reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_seasonal_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_SEASONAL_CHECKSUM_WEIGHTS[index % len(_SLOT_SEASONAL_CHECKSUM_WEIGHTS)]
    return total % 10


def slot_seasonal_checksum_ok(reference):
    """Return True when the last character of gift wrap reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_seasonal_checksum(body) == int(check)


class GiftWrapDesk(object):
    """Keeps wrap_cents records by id."""

    def __init__(self, records=None):
        self.records = {} if records is None else records

    def charge_wrap(self, order_id, fee_cents):
        """Charge wrap."""
        if fee_cents < 0:
            raise ValueError("charge_wrap: negative fee_cents")
        rec = self.records[order_id]
        before = copy.deepcopy(rec)
        rec["wrap_cents"] += fee_cents
        audit.record("charge_wrap", "gift_wrap", order_id, before, rec)
        return rec["wrap_cents"]
