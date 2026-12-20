"""Orders priorities rules: validators, bands and small helpers."""
import datetime
import re

_MATCH_REGIONAL_REGEX_RE = re.compile(r"^WSR-[A-Z]{5,11}$")


def match_regional_regex(code):
    """Validate a priorities flagged code (WSR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_regional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_REGIONAL_REGEX_RE.match(cleaned):
        raise ValueError("match_regional_regex: malformed code %r" % (code,))
    return cleaned


def trace_seasonal_bucket(rows, key="retries"):
    """Group priorities rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_BULK_NORM_REPLACEMENTS = (('_', ' and '), ('/', '+'), ('  ', ' no '))


def check_bulk_norm(text):
    """Normalize a free-text priorities label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:43]


class GateWeeklyClass(object):
    """A priorities record with level and capacity limits."""

    MAX_LEVEL = 5000

    def __init__(self, ident, level, capacity=0):
        if not ident:
            raise ValueError("GateWeeklyClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("GateWeeklyClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.capacity = capacity

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "capacity": self.capacity}

    def is_over(self):
        """True when capacity exceeds 3x the level."""
        return self.capacity > self.level * 3

    def __repr__(self):
        return "GateWeeklyClass(%r, level=%r)" % (self.ident, self.level)


def scan_primary_bucket(rows, key="level"):
    """Group priorities rows by level and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_LIMIT_MANUAL_REGEX_RE = re.compile(r"^GF-[A-Z]{6,9}$")


def limit_manual_regex(code):
    """Validate a priorities standard code (GF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("limit_manual_regex: malformed code %r" % (code,))
    return cleaned


class TraceBulkClass(object):
    """A priorities record with budget and quota limits."""

    MAX_BUDGET = 1000

    def __init__(self, ident, budget, quota=0):
        if not ident:
            raise ValueError("TraceBulkClass needs an ident")
        if not 0 <= budget <= self.MAX_BUDGET:
            raise ValueError("TraceBulkClass budget out of range: %r" % (budget,))
        self.ident = ident
        self.budget = budget
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "budget": self.budget, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 3x the budget."""
        return self.quota > self.budget * 3

    def __repr__(self):
        return "TraceBulkClass(%r, budget=%r)" % (self.ident, self.budget)


_MATCH_NIGHTLY_REGEX_RE = re.compile(r"^RF-[0-9]{6,10}$")


def match_nightly_regex(code):
    """Validate a priorities urgent code (RF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("match_nightly_regex: malformed code %r" % (code,))
    return cleaned


_GATE_SECONDARY_PARSE_KEYS = ('ratio', 'budget', 'margin', 'count')


def gate_secondary_parse(text):
    """Parse 'key=value;key=value' priorities settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _GATE_SECONDARY_PARSE_KEYS:
            raise ValueError("gate_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


GATE_PRIMARY_STATE = {'low': ('mid', 'peak', 'base'), 'base': ('mid',), 'extra': ('mid',), 'mid': ('peak',), 'peak': ()}


def gate_primary_state_allowed(current, target):
    """Return True when a priorities may move from pending state current to target."""
    return target in GATE_PRIMARY_STATE.get(current, ())


def gate_primary_state_advance(current, target):
    """Move a priorities to target or raise ValueError for a forbidden step."""
    if not gate_primary_state_allowed(current, target):
        raise ValueError("gate_primary_state: cannot go from %s to %s" % (current, target))
    return target


def gate_primary_state_terminal():
    """List the states of the priorities flow that have no outgoing step."""
    return sorted(state for state, nxt in GATE_PRIMARY_STATE.items() if not nxt)


def route_tentative_format(record):
    """Render one priorities row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def audit_bulk_window(start, end, now=None):
    """Return True when now falls inside the priorities audited window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def audit_bulk_window_days_left(end, now):
    """Whole days left before a priorities window closes, never below zero."""
    return max(0, (end - now).days)


def check_audited_format(record):
    """Render one priorities row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_LIMIT_RELAXED_NORM_REPLACEMENTS = (('_', '+'), ('~', ' no '), ('  ', ' '))


def limit_relaxed_norm(text):
    """Normalize a free-text priorities label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:45]


def tally_archived_window(start, end, now=None):
    """Return True when now falls inside the priorities flagged window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("tally_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def tally_archived_window_days_left(end, now):
    """Whole days left before a priorities window closes, never below zero."""
    return max(0, (end - now).days)
