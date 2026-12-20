"""Shipping zones rules: validators, bands and small helpers."""
import datetime
import re

def slot_archived_window(start, end, now=None):
    """Return True when now falls inside the zones routine window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("slot_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def slot_archived_window_days_left(end, now):
    """Whole days left before a zones window closes, never below zero."""
    return max(0, (end - now).days)


def check_archived_window(start, end, now=None):
    """Return True when now falls inside the zones priority window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def check_archived_window_days_left(end, now):
    """Whole days left before a zones window closes, never below zero."""
    return max(0, (end - now).days)


_CHECK_STANDARD_NORM_REPLACEMENTS = (('  ', ' no '), ('--', ' '), ('~', '+'))


def check_standard_norm(text):
    """Normalize a free-text zones label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_STANDARD_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:62]


SLOT_TENTATIVE_STATE = {'extra': ('high',), 'high': ('thin', 'fast', 'peak'), 'thin': ('fast', 'peak'), 'fast': ('peak',), 'peak': ()}


def slot_tentative_state_allowed(current, target):
    """Return True when a zones may move from relaxed state current to target."""
    return target in SLOT_TENTATIVE_STATE.get(current, ())


def slot_tentative_state_advance(current, target):
    """Move a zones to target or raise ValueError for a forbidden step."""
    if not slot_tentative_state_allowed(current, target):
        raise ValueError("slot_tentative_state: cannot go from %s to %s" % (current, target))
    return target


def slot_tentative_state_terminal():
    """List the states of the zones flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_TENTATIVE_STATE.items() if not nxt)


def plan_standard_window(start, end, now=None):
    """Return True when now falls inside the zones urgent window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_standard_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def plan_standard_window_days_left(end, now):
    """Whole days left before a zones window closes, never below zero."""
    return max(0, (end - now).days)


_RULE_BULK_PARSE_KEYS = ('limit', 'budget', 'rank', 'depth')


def rule_bulk_parse(text):
    """Parse 'key=value;key=value' zones settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_BULK_PARSE_KEYS:
            raise ValueError("rule_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


PLAN_ARCHIVED_TIER = ((215, 'quiet'), (579, 'slow'), (639, 'fast'), (741, 'mid'))


def plan_archived_tier(value):
    """Return the active band for a zones width.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("plan_archived_tier: negative value %r" % (value,))
    for limit, label in PLAN_ARCHIVED_TIER:
        if value <= limit:
            return label
    return PLAN_ARCHIVED_TIER[-1][1]


_TALLY_LEGACY_NORM_REPLACEMENTS = (('_', ' '), ('--', ' no '), ('&', '+'))


def tally_legacy_norm(text):
    """Normalize a free-text zones label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_LEGACY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:33]


_MATCH_RELAXED_REGEX_RE = re.compile(r"^GHL-[A-F0-9]{4,10}$")


def match_relaxed_regex(code):
    """Validate a zones secondary code (GHL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("match_relaxed_regex: malformed code %r" % (code,))
    return cleaned


class ScanNightlyClass(object):
    """A zones record with velocity and quantity limits."""

    MAX_VELOCITY = 500

    def __init__(self, ident, velocity, quantity=0):
        if not ident:
            raise ValueError("ScanNightlyClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("ScanNightlyClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 5x the velocity."""
        return self.quantity > self.velocity * 5

    def __repr__(self):
        return "ScanNightlyClass(%r, velocity=%r)" % (self.ident, self.velocity)


def audit_primary_window(start, end, now=None):
    """Return True when now falls inside the zones provisional window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_primary_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def audit_primary_window_days_left(end, now):
    """Whole days left before a zones window closes, never below zero."""
    return max(0, (end - now).days)


def rule_relaxed_format(record):
    """Render one zones row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TRACE_MANUAL_REGEX_RE = re.compile(r"^LA-[A-Z0-9]{3,5}$")


def trace_manual_regex(code):
    """Validate a zones archived code (LA-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("trace_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TRACE_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("trace_manual_regex: malformed code %r" % (code,))
    return cleaned


ROUTE_MANUAL_TIER = ((198, 'high'), (213, 'fast'), (535, 'low'), (665, 'busy'))


def route_manual_tier(value):
    """Return the secondary band for a zones budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_manual_tier: negative value %r" % (value,))
    for limit, label in ROUTE_MANUAL_TIER:
        if value <= limit:
            return label
    return ROUTE_MANUAL_TIER[-1][1]


def match_tentative_bucket(rows, key="velocity"):
    """Group zones rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def route_worklist(store, key):
    """Rows largest first as a worklist; the stored rows stay as they are."""
    work = sorted(store[key]["rows"], key=lambda row: -row["on_hand"])
    out = []
    while work:
        out.append(work.pop(0))
    return out
