"""Orders promotions rules: validators, bands and small helpers."""
import datetime
import re

SLOT_VERIFIED_STATE = {'peak': ('high',), 'quiet': ('thin', 'high'), 'high': ('thin',), 'base': ('thin',), 'thin': ()}


def slot_verified_state_allowed(current, target):
    """Return True when a promotions may move from weekly state current to target."""
    return target in SLOT_VERIFIED_STATE.get(current, ())


def slot_verified_state_advance(current, target):
    """Move a promotions to target or raise ValueError for a forbidden step."""
    if not slot_verified_state_allowed(current, target):
        raise ValueError("slot_verified_state: cannot go from %s to %s" % (current, target))
    return target


def slot_verified_state_terminal():
    """List the states of the promotions flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_VERIFIED_STATE.items() if not nxt)


_AUDIT_WEEKLY_NORM_REPLACEMENTS = (('  ', ' no '), ('&', '-'), ('--', ' and '))


def audit_weekly_norm(text):
    """Normalize a free-text promotions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:54]


CHECK_SECONDARY_TIER = ((69, 'rush'), (489, 'slow'), (512, 'wide'), (815, 'base'))


def check_secondary_tier(value):
    """Return the routine band for a promotions level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_secondary_tier: negative value %r" % (value,))
    for limit, label in CHECK_SECONDARY_TIER:
        if value <= limit:
            return label
    return CHECK_SECONDARY_TIER[-1][1]


_SCAN_URGENT_NORM_REPLACEMENTS = (('~', ' and '), ('  ', ' no '), ('--', '-'))


def scan_urgent_norm(text):
    """Normalize a free-text promotions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_URGENT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:57]


_CHECK_STRICT_PARSE_KEYS = ('ratio', 'quantity', 'volume', 'margin')


def check_strict_parse(text):
    """Parse 'key=value;key=value' promotions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_STRICT_PARSE_KEYS:
            raise ValueError("check_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_BULK_PARSE_KEYS = ('capacity', 'score', 'width', 'margin')


def match_bulk_parse(text):
    """Parse 'key=value;key=value' promotions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_BULK_PARSE_KEYS:
            raise ValueError("match_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_AUDIT_TENTATIVE_SCORE_WEIGHTS = {'depth': 4, 'ratio': 8, 'capacity': 2, 'offset': 4}


def audit_tentative_score(record):
    """Weighted promotions level score clamped to 0..50."""
    total = 0
    for key, weight in _AUDIT_TENTATIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_tentative_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_RULE_STRICT_PARSE_KEYS = ('limit', 'retries', 'density', 'volume')


def rule_strict_parse(text):
    """Parse 'key=value;key=value' promotions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_STRICT_PARSE_KEYS:
            raise ValueError("rule_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_PLAN_ROUTINE_PARSE_KEYS = ('rank', 'quota', 'offset', 'height')


def plan_routine_parse(text):
    """Parse 'key=value;key=value' promotions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_ROUTINE_PARSE_KEYS:
            raise ValueError("plan_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_ROUTINE_REGEX_RE = re.compile(r"^FL-[0-9]{5,7}$")


def route_routine_regex(code):
    """Validate a promotions nightly code (FL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("route_routine_regex: malformed code %r" % (code,))
    return cleaned


_PLAN_NIGHTLY_NORM_REPLACEMENTS = (('--', ' no '), ('&', ' '), ('#', '-'))


def plan_nightly_norm(text):
    """Normalize a free-text promotions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:55]


_PLAN_MANUAL_NORM_REPLACEMENTS = (('--', ' no '), ('&', ' '), ('  ', ' and '))


def plan_manual_norm(text):
    """Normalize a free-text promotions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:26]


SLOT_BULK_TIER = ((167, 'fast'), (342, 'low'), (426, 'calm'), (804, 'busy'))


def slot_bulk_tier(value):
    """Return the nightly band for a promotions margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_bulk_tier: negative value %r" % (value,))
    for limit, label in SLOT_BULK_TIER:
        if value <= limit:
            return label
    return SLOT_BULK_TIER[-1][1]


def plan_bulk_window(start, end, now=None):
    """Return True when now falls inside the promotions archived window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def plan_bulk_window_days_left(end, now):
    """Whole days left before a promotions window closes, never below zero."""
    return max(0, (end - now).days)


_PLAN_ACTIVE_PARSE_KEYS = ('limit', 'density', 'score', 'retries')


def plan_active_parse(text):
    """Parse 'key=value;key=value' promotions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_ACTIVE_PARSE_KEYS:
            raise ValueError("plan_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result
