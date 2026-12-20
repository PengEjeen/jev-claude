"""Shipping cutoffs rules: validators, bands and small helpers."""
import datetime
import re

def audit_manual_bucket(rows, key="margin"):
    """Group cutoffs rows by margin and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_RULE_PROVISIONAL_SCORE_WEIGHTS = {'quota': 1, 'volume': 9, 'window': 9, 'margin': 7}


def rule_provisional_score(record):
    """Weighted cutoffs count score clamped to 0..250."""
    total = 0
    for key, weight in _RULE_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


MATCH_BULK_TIER = ((41, 'low'), (314, 'fast'), (320, 'wide'), (662, 'peak'))


def match_bulk_tier(value):
    """Return the active band for a cutoffs velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_bulk_tier: negative value %r" % (value,))
    for limit, label in MATCH_BULK_TIER:
        if value <= limit:
            return label
    return MATCH_BULK_TIER[-1][1]


_RULE_LEGACY_REGEX_RE = re.compile(r"^PLN-[0-9]{5,8}$")


def rule_legacy_regex(code):
    """Validate a cutoffs verified code (PLN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_legacy_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_LEGACY_REGEX_RE.match(cleaned):
        raise ValueError("rule_legacy_regex: malformed code %r" % (code,))
    return cleaned


ROUTE_SEASONAL_TIER = ((65, 'bulk'), (153, 'mid'), (308, 'heavy'), (893, 'slow'))


def route_seasonal_tier(value):
    """Return the regional band for a cutoffs density.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_seasonal_tier: negative value %r" % (value,))
    for limit, label in ROUTE_SEASONAL_TIER:
        if value <= limit:
            return label
    return ROUTE_SEASONAL_TIER[-1][1]


class CheckAuditedClass(object):
    """A cutoffs record with margin and budget limits."""

    MAX_MARGIN = 1000

    def __init__(self, ident, margin, budget=0):
        if not ident:
            raise ValueError("CheckAuditedClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("CheckAuditedClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 4x the margin."""
        return self.budget > self.margin * 4

    def __repr__(self):
        return "CheckAuditedClass(%r, margin=%r)" % (self.ident, self.margin)


def route_nightly_bucket(rows, key="weight"):
    """Group cutoffs rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_AUDIT_URGENT_REGEX_RE = re.compile(r"^SNA-[0-9]{4,9}$")


def audit_urgent_regex(code):
    """Validate a cutoffs weekly code (SNA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_urgent_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_URGENT_REGEX_RE.match(cleaned):
        raise ValueError("audit_urgent_regex: malformed code %r" % (code,))
    return cleaned


def route_manual_window(start, end, now=None):
    """Return True when now falls inside the cutoffs secondary window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("route_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def route_manual_window_days_left(end, now):
    """Whole days left before a cutoffs window closes, never below zero."""
    return max(0, (end - now).days)


def tally_manual_window(start, end, now=None):
    """Return True when now falls inside the cutoffs legacy window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def tally_manual_window_days_left(end, now):
    """Whole days left before a cutoffs window closes, never below zero."""
    return max(0, (end - now).days)


def trace_archived_format(record):
    """Render one cutoffs row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


CHECK_SEASONAL_STATE = {'light': ('fast', 'mid'), 'quiet': ('slow',), 'fast': ('mid', 'slow'), 'slow': ('mid',), 'mid': ()}


def check_seasonal_state_allowed(current, target):
    """Return True when a cutoffs may move from strict state current to target."""
    return target in CHECK_SEASONAL_STATE.get(current, ())


def check_seasonal_state_advance(current, target):
    """Move a cutoffs to target or raise ValueError for a forbidden step."""
    if not check_seasonal_state_allowed(current, target):
        raise ValueError("check_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def check_seasonal_state_terminal():
    """List the states of the cutoffs flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_SEASONAL_STATE.items() if not nxt)


_SCAN_VERIFIED_REGEX_RE = re.compile(r"^JG-[A-Z]{4,10}$")


def scan_verified_regex(code):
    """Validate a cutoffs urgent code (JG-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("scan_verified_regex: malformed code %r" % (code,))
    return cleaned


def limit_flagged_bucket(rows, key="weight"):
    """Group cutoffs rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_URGENT_NORM_REPLACEMENTS = (('&', ' and '), ('/', ' '), ('--', '+'))


def gate_urgent_norm(text):
    """Normalize a free-text cutoffs label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_URGENT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:37]
