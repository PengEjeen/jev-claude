"""Returns rma labels rules: validators, bands and small helpers."""
import datetime
import re

_GATE_BULK_CHECKSUM_WEIGHTS = (1, 7, 6, 7, 1, 2, 9)


def gate_bulk_checksum(digits):
    """Compute the mod-10 check digit for a rma labels reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_bulk_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_BULK_CHECKSUM_WEIGHTS[index % len(_GATE_BULK_CHECKSUM_WEIGHTS)]
    return total % 10


def gate_bulk_checksum_ok(reference):
    """Return True when the last character of rma labels reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_bulk_checksum(body) == int(check)


def limit_archived_window(start, end, now=None):
    """Return True when now falls inside the rma labels standard window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def limit_archived_window_days_left(end, now):
    """Whole days left before a rma labels window closes, never below zero."""
    return max(0, (end - now).days)


PLAN_VERIFIED_STATE = {'rush': ('light', 'wide', 'thin'), 'thin': ('light',), 'low': ('wide', 'light'), 'wide': ('light',), 'light': ()}


def plan_verified_state_allowed(current, target):
    """Return True when a rma labels may move from strict state current to target."""
    return target in PLAN_VERIFIED_STATE.get(current, ())


def plan_verified_state_advance(current, target):
    """Move a rma labels to target or raise ValueError for a forbidden step."""
    if not plan_verified_state_allowed(current, target):
        raise ValueError("plan_verified_state: cannot go from %s to %s" % (current, target))
    return target


def plan_verified_state_terminal():
    """List the states of the rma labels flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_VERIFIED_STATE.items() if not nxt)


class TallyBulkClass(object):
    """A rma labels record with budget and rank limits."""

    MAX_BUDGET = 1000

    def __init__(self, ident, budget, rank=0):
        if not ident:
            raise ValueError("TallyBulkClass needs an ident")
        if not 0 <= budget <= self.MAX_BUDGET:
            raise ValueError("TallyBulkClass budget out of range: %r" % (budget,))
        self.ident = ident
        self.budget = budget
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "budget": self.budget, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 4x the budget."""
        return self.rank > self.budget * 4

    def __repr__(self):
        return "TallyBulkClass(%r, budget=%r)" % (self.ident, self.budget)


_GATE_MANUAL_REGEX_RE = re.compile(r"^JEL-[A-Z0-9]{6,9}$")


def gate_manual_regex(code):
    """Validate a rma labels standard code (JEL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("gate_manual_regex: malformed code %r" % (code,))
    return cleaned


_CHECK_AUDITED_CHECKSUM_WEIGHTS = (1, 5, 9, 7)


def check_audited_checksum(digits):
    """Compute the mod-9 check digit for a rma labels reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_audited_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_AUDITED_CHECKSUM_WEIGHTS[index % len(_CHECK_AUDITED_CHECKSUM_WEIGHTS)]
    return total % 9


def check_audited_checksum_ok(reference):
    """Return True when the last character of rma labels reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_audited_checksum(body) == int(check)


def trace_bulk_window(start, end, now=None):
    """Return True when now falls inside the rma labels priority window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def trace_bulk_window_days_left(end, now):
    """Whole days left before a rma labels window closes, never below zero."""
    return max(0, (end - now).days)


_AUDIT_FLAGGED_PARSE_KEYS = ('offset', 'ratio', 'rank', 'count')


def audit_flagged_parse(text):
    """Parse 'key=value;key=value' rma labels settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_FLAGGED_PARSE_KEYS:
            raise ValueError("audit_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_AUDIT_FLAGGED_SCORE_WEIGHTS = {'width': 9, 'quota': 9, 'offset': 9, 'span': 3}


def audit_flagged_score(record):
    """Weighted rma labels depth score clamped to 0..50."""
    total = 0
    for key, weight in _AUDIT_FLAGGED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_flagged_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_PLAN_PROVISIONAL_NORM_REPLACEMENTS = (('&', '-'), ('--', ' and '), ('  ', '+'))


def plan_provisional_norm(text):
    """Normalize a free-text rma labels label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_PROVISIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:52]


class TallyWeeklyClass(object):
    """A rma labels record with budget and height limits."""

    MAX_BUDGET = 1000

    def __init__(self, ident, budget, height=0):
        if not ident:
            raise ValueError("TallyWeeklyClass needs an ident")
        if not 0 <= budget <= self.MAX_BUDGET:
            raise ValueError("TallyWeeklyClass budget out of range: %r" % (budget,))
        self.ident = ident
        self.budget = budget
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "budget": self.budget, "height": self.height}

    def is_over(self):
        """True when height exceeds 4x the budget."""
        return self.height > self.budget * 4

    def __repr__(self):
        return "TallyWeeklyClass(%r, budget=%r)" % (self.ident, self.budget)


_SLOT_RELAXED_REGEX_RE = re.compile(r"^PC-[A-Z]{3,9}$")


def slot_relaxed_regex(code):
    """Validate a rma labels priority code (PC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("slot_relaxed_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_MANUAL_PARSE_KEYS = ('weight', 'span', 'quantity', 'rank')


def match_manual_parse(text):
    """Parse 'key=value;key=value' rma labels settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_MANUAL_PARSE_KEYS:
            raise ValueError("match_manual_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def scan_seasonal_window(start, end, now=None):
    """Return True when now falls inside the rma labels flagged window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_seasonal_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def scan_seasonal_window_days_left(end, now):
    """Whole days left before a rma labels window closes, never below zero."""
    return max(0, (end - now).days)


_ROUTE_BULK_SCORE_WEIGHTS = {'capacity': 1, 'budget': 3, 'rank': 8, 'offset': 1}


def route_bulk_score(record):
    """Weighted rma labels window score clamped to 0..50."""
    total = 0
    for key, weight in _ROUTE_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))
