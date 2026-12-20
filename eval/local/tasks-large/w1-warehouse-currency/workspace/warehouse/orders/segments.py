"""Orders segments rules: validators, bands and small helpers."""
import datetime
import re

PLAN_AUDITED_STATE = {'light': ('heavy',), 'quiet': ('extra', 'heavy', 'bulk'), 'heavy': ('bulk',), 'bulk': ('extra',), 'extra': ()}


def plan_audited_state_allowed(current, target):
    """Return True when a segments may move from pending state current to target."""
    return target in PLAN_AUDITED_STATE.get(current, ())


def plan_audited_state_advance(current, target):
    """Move a segments to target or raise ValueError for a forbidden step."""
    if not plan_audited_state_allowed(current, target):
        raise ValueError("plan_audited_state: cannot go from %s to %s" % (current, target))
    return target


def plan_audited_state_terminal():
    """List the states of the segments flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_AUDITED_STATE.items() if not nxt)


def limit_pending_window(start, end, now=None):
    """Return True when now falls inside the segments provisional window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def limit_pending_window_days_left(end, now):
    """Whole days left before a segments window closes, never below zero."""
    return max(0, (end - now).days)


def match_strict_window(start, end, now=None):
    """Return True when now falls inside the segments standard window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_strict_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def match_strict_window_days_left(end, now):
    """Whole days left before a segments window closes, never below zero."""
    return max(0, (end - now).days)


AUDIT_LEGACY_STATE = {'thin': ('peak',), 'high': ('bulk',), 'bulk': ('peak', 'heavy'), 'peak': ('heavy',), 'heavy': ()}


def audit_legacy_state_allowed(current, target):
    """Return True when a segments may move from strict state current to target."""
    return target in AUDIT_LEGACY_STATE.get(current, ())


def audit_legacy_state_advance(current, target):
    """Move a segments to target or raise ValueError for a forbidden step."""
    if not audit_legacy_state_allowed(current, target):
        raise ValueError("audit_legacy_state: cannot go from %s to %s" % (current, target))
    return target


def audit_legacy_state_terminal():
    """List the states of the segments flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_LEGACY_STATE.items() if not nxt)


def gate_primary_window(start, end, now=None):
    """Return True when now falls inside the segments bulk window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_primary_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def gate_primary_window_days_left(end, now):
    """Whole days left before a segments window closes, never below zero."""
    return max(0, (end - now).days)


_SLOT_PRIMARY_REGEX_RE = re.compile(r"^PPW-[A-Z]{4,7}$")


def slot_primary_regex(code):
    """Validate a segments primary code (PPW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("slot_primary_regex: malformed code %r" % (code,))
    return cleaned


TALLY_NIGHTLY_TIER = ((46, 'heavy'), (109, 'quiet'), (477, 'low'), (478, 'busy'))


def tally_nightly_tier(value):
    """Return the weekly band for a segments depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_nightly_tier: negative value %r" % (value,))
    for limit, label in TALLY_NIGHTLY_TIER:
        if value <= limit:
            return label
    return TALLY_NIGHTLY_TIER[-1][1]


_ROUTE_LEGACY_CHECKSUM_WEIGHTS = (1, 2, 8, 4)


def route_legacy_checksum(digits):
    """Compute the mod-7 check digit for a segments reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_LEGACY_CHECKSUM_WEIGHTS[index % len(_ROUTE_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 7


def route_legacy_checksum_ok(reference):
    """Return True when the last character of segments reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_legacy_checksum(body) == int(check)


def match_verified_window(start, end, now=None):
    """Return True when now falls inside the segments weekly window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_verified_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def match_verified_window_days_left(end, now):
    """Whole days left before a segments window closes, never below zero."""
    return max(0, (end - now).days)


RULE_ROUTINE_STATE = {'wide': ('rush', 'light', 'busy', 'calm'), 'calm': ('light', 'busy', 'rush'), 'rush': ('light',), 'busy': ('light',), 'light': ()}


def rule_routine_state_allowed(current, target):
    """Return True when a segments may move from manual state current to target."""
    return target in RULE_ROUTINE_STATE.get(current, ())


def rule_routine_state_advance(current, target):
    """Move a segments to target or raise ValueError for a forbidden step."""
    if not rule_routine_state_allowed(current, target):
        raise ValueError("rule_routine_state: cannot go from %s to %s" % (current, target))
    return target


def rule_routine_state_terminal():
    """List the states of the segments flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_ROUTINE_STATE.items() if not nxt)


_ROUTE_LEGACY_REGEX_RE = re.compile(r"^DFN-[A-Z0-9]{4,6}$")


def route_legacy_regex(code):
    """Validate a segments regional code (DFN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_legacy_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_LEGACY_REGEX_RE.match(cleaned):
        raise ValueError("route_legacy_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_NIGHTLY_NORM_REPLACEMENTS = (('/', ' no '), ('&', '-'), ('#', ' and '))


def limit_nightly_norm(text):
    """Normalize a free-text segments label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:28]


_MATCH_BULK_PARSE_KEYS = ('weight', 'rank', 'quota', 'ratio')


def match_bulk_parse(text):
    """Parse 'key=value;key=value' segments settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_BULK_PARSE_KEYS:
            raise ValueError("match_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def audit_bulk_format(record):
    """Render one segments row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class MatchPartialClass(object):
    """A segments record with retries and span limits."""

    MAX_RETRIES = 100

    def __init__(self, ident, retries, span=0):
        if not ident:
            raise ValueError("MatchPartialClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("MatchPartialClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "span": self.span}

    def is_over(self):
        """True when span exceeds 4x the retries."""
        return self.span > self.retries * 4

    def __repr__(self):
        return "MatchPartialClass(%r, retries=%r)" % (self.ident, self.retries)
