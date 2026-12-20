"""Orders amendments rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_PLAN_PARTIAL_SCORE_WEIGHTS = {'count': 6, 'limit': 2, 'budget': 6, 'width': 5}


def plan_partial_score(record):
    """Weighted amendments ratio score clamped to 0..50."""
    total = 0
    for key, weight in _PLAN_PARTIAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_partial_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_RULE_ACTIVE_REGEX_RE = re.compile(r"^PS-[A-F0-9]{3,7}$")


def rule_active_regex(code):
    """Validate a amendments partial code (PS-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("rule_active_regex: malformed code %r" % (code,))
    return cleaned


PLAN_ROUTINE_TIER = ((403, 'base'), (553, 'rush'), (601, 'high'), (637, 'heavy'))


def plan_routine_tier(value):
    """Return the priority band for a amendments budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_routine_tier: negative value %r" % (value,))
    for limit, label in PLAN_ROUTINE_TIER:
        if value <= limit:
            return label
    return PLAN_ROUTINE_TIER[-1][1]


_ROUTE_WEEKLY_NORM_REPLACEMENTS = (('  ', ' and '), ('--', '-'), ('&', '+'))


def route_weekly_norm(text):
    """Normalize a free-text amendments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:63]


_TALLY_NIGHTLY_REGEX_RE = re.compile(r"^KW-[A-F0-9]{4,8}$")


def tally_nightly_regex(code):
    """Validate a amendments partial code (KW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("tally_nightly_regex: malformed code %r" % (code,))
    return cleaned


_TALLY_ARCHIVED_REGEX_RE = re.compile(r"^GL-[A-Z]{4,10}$")


def tally_archived_regex(code):
    """Validate a amendments manual code (GL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("tally_archived_regex: malformed code %r" % (code,))
    return cleaned


CHECK_PROVISIONAL_TIER = ((107, 'busy'), (138, 'wide'), (168, 'high'), (453, 'low'))


def check_provisional_tier(value):
    """Return the relaxed band for a amendments quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_provisional_tier: negative value %r" % (value,))
    for limit, label in CHECK_PROVISIONAL_TIER:
        if value <= limit:
            return label
    return CHECK_PROVISIONAL_TIER[-1][1]


_CHECK_URGENT_REGEX_RE = re.compile(r"^EG-[A-F0-9]{3,5}$")


def check_urgent_regex(code):
    """Validate a amendments relaxed code (EG-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_urgent_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_URGENT_REGEX_RE.match(cleaned):
        raise ValueError("check_urgent_regex: malformed code %r" % (code,))
    return cleaned


RULE_PRIMARY_STATE = {'light': ('mid',), 'low': ('thin',), 'busy': ('thin', 'mid'), 'thin': ('mid',), 'mid': ()}


def rule_primary_state_allowed(current, target):
    """Return True when a amendments may move from tentative state current to target."""
    return target in RULE_PRIMARY_STATE.get(current, ())


def rule_primary_state_advance(current, target):
    """Move a amendments to target or raise ValueError for a forbidden step."""
    if not rule_primary_state_allowed(current, target):
        raise ValueError("rule_primary_state: cannot go from %s to %s" % (current, target))
    return target


def rule_primary_state_terminal():
    """List the states of the amendments flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_PRIMARY_STATE.items() if not nxt)


_CHECK_FLAGGED_PARSE_KEYS = ('depth', 'margin', 'span', 'weight')


def check_flagged_parse(text):
    """Parse 'key=value;key=value' amendments settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_FLAGGED_PARSE_KEYS:
            raise ValueError("check_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_PLAN_VERIFIED_NORM_REPLACEMENTS = (('&', ' '), ('  ', '-'), ('~', ' no '))


def plan_verified_norm(text):
    """Normalize a free-text amendments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_VERIFIED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:44]


def check_active_window(start, end, now=None):
    """Return True when now falls inside the amendments tentative window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_active_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def check_active_window_days_left(end, now):
    """Whole days left before a amendments window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_BULK_NORM_REPLACEMENTS = (('~', ' and '), ('_', '-'), ('&', ' no '))


def audit_bulk_norm(text):
    """Normalize a free-text amendments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:58]


def trace_standard_bucket(rows, key="height"):
    """Group amendments rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class GateSecondaryClass(object):
    """A amendments record with ratio and depth limits."""

    MAX_RATIO = 5000

    def __init__(self, ident, ratio, depth=0):
        if not ident:
            raise ValueError("GateSecondaryClass needs an ident")
        if not 0 <= ratio <= self.MAX_RATIO:
            raise ValueError("GateSecondaryClass ratio out of range: %r" % (ratio,))
        self.ident = ident
        self.ratio = ratio
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "ratio": self.ratio, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 4x the ratio."""
        return self.depth > self.ratio * 4

    def __repr__(self):
        return "GateSecondaryClass(%r, ratio=%r)" % (self.ident, self.ratio)


def amend_quantity(store, order_id, qty, dry_run=False):
    """Amend quantity."""
    if qty < 0:
        raise ValueError("amend_quantity: negative qty")
    rec = store[order_id]
    new = rec["open_qty"] - qty
    if new < 0:
        raise ValueError("amend_quantity: would go negative")
    if dry_run:
        return new
    before = copy.deepcopy(rec)
    rec["open_qty"] = new
    audit.record("amend_quantity", "amendments", order_id, before, rec)
    return new
