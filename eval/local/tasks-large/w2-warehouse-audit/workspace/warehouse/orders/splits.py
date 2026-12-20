"""Orders splits rules: validators, bands and small helpers."""
import datetime
import re

def gate_pending_bucket(rows, key="window"):
    """Group splits rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


TALLY_FLAGGED_STATE = {'bulk': ('base', 'peak'), 'base': ('fast', 'peak'), 'fast': ('high', 'peak'), 'peak': ('high',), 'high': ()}


def tally_flagged_state_allowed(current, target):
    """Return True when a splits may move from weekly state current to target."""
    return target in TALLY_FLAGGED_STATE.get(current, ())


def tally_flagged_state_advance(current, target):
    """Move a splits to target or raise ValueError for a forbidden step."""
    if not tally_flagged_state_allowed(current, target):
        raise ValueError("tally_flagged_state: cannot go from %s to %s" % (current, target))
    return target


def tally_flagged_state_terminal():
    """List the states of the splits flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_FLAGGED_STATE.items() if not nxt)


def scan_provisional_bucket(rows, key="quota"):
    """Group splits rows by quota and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_ROUTINE_REGEX_RE = re.compile(r"^WKR-[0-9]{5,10}$")


def plan_routine_regex(code):
    """Validate a splits strict code (WKR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_routine_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_ROUTINE_REGEX_RE.match(cleaned):
        raise ValueError("plan_routine_regex: malformed code %r" % (code,))
    return cleaned


def rule_regional_bucket(rows, key="score"):
    """Group splits rows by score and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_PROVISIONAL_REGEX_RE = re.compile(r"^REH-[0-9]{5,10}$")


def gate_provisional_regex(code):
    """Validate a splits legacy code (REH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("gate_provisional_regex: malformed code %r" % (code,))
    return cleaned


_ROUTE_STRICT_SCORE_WEIGHTS = {'height': 3, 'span': 4, 'rank': 6, 'quota': 4}


def route_strict_score(record):
    """Weighted splits budget score clamped to 0..250."""
    total = 0
    for key, weight in _ROUTE_STRICT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("route_strict_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def plan_urgent_format(record):
    """Render one splits row as a fixed-width text line."""
    name = str(record.get("name", ""))[:9]
    return "%-9s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


AUDIT_URGENT_TIER = ((420, 'calm'), (779, 'fast'), (814, 'thin'), (826, 'bulk'))


def audit_urgent_tier(value):
    """Return the active band for a splits window.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("audit_urgent_tier: negative value %r" % (value,))
    for limit, label in AUDIT_URGENT_TIER:
        if value <= limit:
            return label
    return AUDIT_URGENT_TIER[-1][1]


def trace_tentative_window(start, end, now=None):
    """Return True when now falls inside the splits strict window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_tentative_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def trace_tentative_window_days_left(end, now):
    """Whole days left before a splits window closes, never below zero."""
    return max(0, (end - now).days)


_CHECK_MANUAL_PARSE_KEYS = ('margin', 'window', 'retries', 'density')


def check_manual_parse(text):
    """Parse 'key=value;key=value' splits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_MANUAL_PARSE_KEYS:
            raise ValueError("check_manual_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_RULE_ARCHIVED_NORM_REPLACEMENTS = (('  ', ' no '), ('/', ' '), ('--', '+'))


def rule_archived_norm(text):
    """Normalize a free-text splits label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_ARCHIVED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:57]


def check_nightly_window(start, end, now=None):
    """Return True when now falls inside the splits primary window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_nightly_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def check_nightly_window_days_left(end, now):
    """Whole days left before a splits window closes, never below zero."""
    return max(0, (end - now).days)


MATCH_MANUAL_TIER = ((203, 'light'), (280, 'quiet'), (399, 'high'), (742, 'extra'))


def match_manual_tier(value):
    """Return the secondary band for a splits velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_manual_tier: negative value %r" % (value,))
    for limit, label in MATCH_MANUAL_TIER:
        if value <= limit:
            return label
    return MATCH_MANUAL_TIER[-1][1]


LIMIT_RELAXED_TIER = ((53, 'mid'), (138, 'wide'), (142, 'quiet'), (680, 'rush'))


def limit_relaxed_tier(value):
    """Return the urgent band for a splits score.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_relaxed_tier: negative value %r" % (value,))
    for limit, label in LIMIT_RELAXED_TIER:
        if value <= limit:
            return label
    return LIMIT_RELAXED_TIER[-1][1]


def snapshot_split_state(store):
    """Independent copy of every record, for reports."""
    return {key: dict(rec) for key, rec in store.items()}
