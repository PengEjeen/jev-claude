"""Billing schedules rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def gate_audited_window(start, end, now=None):
    """Return True when now falls inside the schedules partial window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("gate_audited_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def gate_audited_window_days_left(end, now):
    """Whole days left before a schedules window closes, never below zero."""
    return max(0, (end - now).days)


_GATE_PENDING_NORM_REPLACEMENTS = (('#', ' and '), ('_', ' no '), ('--', '+'))


def gate_pending_norm(text):
    """Normalize a free-text schedules label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_PENDING_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:30]


_LIMIT_NIGHTLY_NORM_REPLACEMENTS = (('&', ' and '), ('  ', '-'), ('_', ' no '))


def limit_nightly_norm(text):
    """Normalize a free-text schedules label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:63]


class TallyTentativeClass(object):
    """A schedules record with score and weight limits."""

    MAX_SCORE = 100

    def __init__(self, ident, score, weight=0):
        if not ident:
            raise ValueError("TallyTentativeClass needs an ident")
        if not 0 <= score <= self.MAX_SCORE:
            raise ValueError("TallyTentativeClass score out of range: %r" % (score,))
        self.ident = ident
        self.score = score
        self.weight = weight

    def to_dict(self):
        return {"ident": self.ident, "score": self.score, "weight": self.weight}

    def is_over(self):
        """True when weight exceeds 2x the score."""
        return self.weight > self.score * 2

    def __repr__(self):
        return "TallyTentativeClass(%r, score=%r)" % (self.ident, self.score)


_TRACE_PROVISIONAL_PARSE_KEYS = ('ratio', 'limit', 'retries', 'width')


def trace_provisional_parse(text):
    """Parse 'key=value;key=value' schedules settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_PROVISIONAL_PARSE_KEYS:
            raise ValueError("trace_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class RuleProvisionalClass(object):
    """A schedules record with margin and offset limits."""

    MAX_MARGIN = 5000

    def __init__(self, ident, margin, offset=0):
        if not ident:
            raise ValueError("RuleProvisionalClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("RuleProvisionalClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 5x the margin."""
        return self.offset > self.margin * 5

    def __repr__(self):
        return "RuleProvisionalClass(%r, margin=%r)" % (self.ident, self.margin)


def slot_seasonal_format(record):
    """Render one schedules row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TALLY_SEASONAL_STATE = {'rush': ('light', 'base', 'mid'), 'quiet': ('mid',), 'base': ('mid', 'light'), 'mid': ('light',), 'light': ()}


def tally_seasonal_state_allowed(current, target):
    """Return True when a schedules may move from routine state current to target."""
    return target in TALLY_SEASONAL_STATE.get(current, ())


def tally_seasonal_state_advance(current, target):
    """Move a schedules to target or raise ValueError for a forbidden step."""
    if not tally_seasonal_state_allowed(current, target):
        raise ValueError("tally_seasonal_state: cannot go from %s to %s" % (current, target))
    return target


def tally_seasonal_state_terminal():
    """List the states of the schedules flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_SEASONAL_STATE.items() if not nxt)


_MATCH_TENTATIVE_NORM_REPLACEMENTS = (('#', '+'), ('  ', '-'), ('&', ' '))


def match_tentative_norm(text):
    """Normalize a free-text schedules label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_TENTATIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:31]


def match_strict_bucket(rows, key="span"):
    """Group schedules rows by span and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class CheckNightlyClass(object):
    """A schedules record with limit and quantity limits."""

    MAX_LIMIT = 5000

    def __init__(self, ident, limit, quantity=0):
        if not ident:
            raise ValueError("CheckNightlyClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("CheckNightlyClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 3x the limit."""
        return self.quantity > self.limit * 3

    def __repr__(self):
        return "CheckNightlyClass(%r, limit=%r)" % (self.ident, self.limit)


_GATE_PRIORITY_REGEX_RE = re.compile(r"^RG-[A-F0-9]{3,5}$")


def gate_priority_regex(code):
    """Validate a schedules provisional code (RG-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_priority_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_PRIORITY_REGEX_RE.match(cleaned):
        raise ValueError("gate_priority_regex: malformed code %r" % (code,))
    return cleaned


def slot_seasonal_bucket(rows, key="width"):
    """Group schedules rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def plan_secondary_format(record):
    """Render one schedules row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TALLY_SEASONAL_TIER = ((182, 'light'), (218, 'low'), (358, 'wide'), (843, 'slow'))


def tally_seasonal_tier(value):
    """Return the standard band for a schedules budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_seasonal_tier: negative value %r" % (value,))
    for limit, label in TALLY_SEASONAL_TIER:
        if value <= limit:
            return label
    return TALLY_SEASONAL_TIER[-1][1]


class InstallmentPlan(object):
    """Keeps collected_cents records by id."""

    def __init__(self, records=None):
        self.records = {} if records is None else records

    def collect_installment(self, plan_id, amount_cents):
        """Collect installment."""
        if amount_cents < 0:
            raise ValueError("collect_installment: negative amount_cents")
        rec = self.records.get(plan_id)
        if rec is None:
            return None
        before = copy.deepcopy(rec)
        self._shift(rec, amount_cents)
        audit.record("collect_installment", "schedules", plan_id, before, rec)
        return rec["collected_cents"]

    def _shift(self, rec, n):
        rec["collected_cents"] += n
