"""Returns reasons rules: validators, bands and small helpers."""
import datetime
import re

def trace_manual_window(start, end, now=None):
    """Return True when now falls inside the reasons relaxed window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def trace_manual_window_days_left(end, now):
    """Whole days left before a reasons window closes, never below zero."""
    return max(0, (end - now).days)


SCAN_MANUAL_TIER = ((649, 'bulk'), (767, 'rush'), (857, 'extra'), (866, 'busy'))


def scan_manual_tier(value):
    """Return the urgent band for a reasons quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_manual_tier: negative value %r" % (value,))
    for limit, label in SCAN_MANUAL_TIER:
        if value <= limit:
            return label
    return SCAN_MANUAL_TIER[-1][1]


_ROUTE_SECONDARY_NORM_REPLACEMENTS = (('  ', '+'), ('--', ' and '), ('#', ' '))


def route_secondary_norm(text):
    """Normalize a free-text reasons label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:26]


TALLY_SEASONAL_TIER = ((52, 'rush'), (77, 'high'), (209, 'low'), (876, 'peak'))


def tally_seasonal_tier(value):
    """Return the urgent band for a reasons retries.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_seasonal_tier: negative value %r" % (value,))
    for limit, label in TALLY_SEASONAL_TIER:
        if value <= limit:
            return label
    return TALLY_SEASONAL_TIER[-1][1]


LIMIT_REGIONAL_TIER = ((101, 'fast'), (136, 'extra'), (286, 'low'), (464, 'base'))


def limit_regional_tier(value):
    """Return the priority band for a reasons density.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_regional_tier: negative value %r" % (value,))
    for limit, label in LIMIT_REGIONAL_TIER:
        if value <= limit:
            return label
    return LIMIT_REGIONAL_TIER[-1][1]


MATCH_PROVISIONAL_STATE = {'thin': ('rush', 'light'), 'mid': ('light', 'busy', 'rush'), 'rush': ('light', 'busy'), 'light': ('busy',), 'busy': ()}


def match_provisional_state_allowed(current, target):
    """Return True when a reasons may move from standard state current to target."""
    return target in MATCH_PROVISIONAL_STATE.get(current, ())


def match_provisional_state_advance(current, target):
    """Move a reasons to target or raise ValueError for a forbidden step."""
    if not match_provisional_state_allowed(current, target):
        raise ValueError("match_provisional_state: cannot go from %s to %s" % (current, target))
    return target


def match_provisional_state_terminal():
    """List the states of the reasons flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_PROVISIONAL_STATE.items() if not nxt)


_LIMIT_ROUTINE_NORM_REPLACEMENTS = (('&', '+'), ('_', ' '), ('#', ' no '))


def limit_routine_norm(text):
    """Normalize a free-text reasons label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_ROUTINE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:41]


def slot_primary_bucket(rows, key="velocity"):
    """Group reasons rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_STRICT_NORM_REPLACEMENTS = (('/', '+'), ('--', '-'), ('&', ' '))


def gate_strict_norm(text):
    """Normalize a free-text reasons label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_STRICT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:43]


LIMIT_STANDARD_TIER = ((18, 'mid'), (76, 'thin'), (154, 'busy'), (651, 'fast'))


def limit_standard_tier(value):
    """Return the relaxed band for a reasons ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_standard_tier: negative value %r" % (value,))
    for limit, label in LIMIT_STANDARD_TIER:
        if value <= limit:
            return label
    return LIMIT_STANDARD_TIER[-1][1]


def plan_secondary_bucket(rows, key="budget"):
    """Group reasons rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_ROUTE_PENDING_REGEX_RE = re.compile(r"^AWW-[A-F0-9]{3,8}$")


def route_pending_regex(code):
    """Validate a reasons seasonal code (AWW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_pending_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_PENDING_REGEX_RE.match(cleaned):
        raise ValueError("route_pending_regex: malformed code %r" % (code,))
    return cleaned


_RULE_SEASONAL_PARSE_KEYS = ('quantity', 'ratio', 'budget', 'offset')


def rule_seasonal_parse(text):
    """Parse 'key=value;key=value' reasons settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_SEASONAL_PARSE_KEYS:
            raise ValueError("rule_seasonal_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_GATE_WEEKLY_NORM_REPLACEMENTS = (('  ', '-'), ('--', ' and '), ('_', '+'))


def gate_weekly_norm(text):
    """Normalize a free-text reasons label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:33]


def limit_audited_window(start, end, now=None):
    """Return True when now falls inside the reasons audited window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_audited_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def limit_audited_window_days_left(end, now):
    """Whole days left before a reasons window closes, never below zero."""
    return max(0, (end - now).days)
