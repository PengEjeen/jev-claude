"""Orders holds rules: validators, bands and small helpers."""
import datetime
import re

def limit_partial_window(start, end, now=None):
    """Return True when now falls inside the holds pending window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("limit_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def limit_partial_window_days_left(end, now):
    """Whole days left before a holds window closes, never below zero."""
    return max(0, (end - now).days)


def limit_relaxed_bucket(rows, key="limit"):
    """Group holds rows by limit and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def trace_partial_window(start, end, now=None):
    """Return True when now falls inside the holds partial window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def trace_partial_window_days_left(end, now):
    """Whole days left before a holds window closes, never below zero."""
    return max(0, (end - now).days)


_PLAN_STANDARD_SCORE_WEIGHTS = {'budget': 2, 'score': 7, 'window': 9, 'quota': 9}


def plan_standard_score(record):
    """Weighted holds depth score clamped to 0..999."""
    total = 0
    for key, weight in _PLAN_STANDARD_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_standard_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


LIMIT_TENTATIVE_TIER = ((7, 'wide'), (199, 'fast'), (516, 'thin'), (692, 'high'))


def limit_tentative_tier(value):
    """Return the partial band for a holds quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("limit_tentative_tier: negative value %r" % (value,))
    for limit, label in LIMIT_TENTATIVE_TIER:
        if value <= limit:
            return label
    return LIMIT_TENTATIVE_TIER[-1][1]


_CHECK_ACTIVE_REGEX_RE = re.compile(r"^LC-[0-9]{3,9}$")


def check_active_regex(code):
    """Validate a holds primary code (LC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("check_active_regex: malformed code %r" % (code,))
    return cleaned


RULE_AUDITED_STATE = {'thin': ('wide', 'light'), 'heavy': ('base',), 'wide': ('base', 'light'), 'light': ('base',), 'base': ()}


def rule_audited_state_allowed(current, target):
    """Return True when a holds may move from tentative state current to target."""
    return target in RULE_AUDITED_STATE.get(current, ())


def rule_audited_state_advance(current, target):
    """Move a holds to target or raise ValueError for a forbidden step."""
    if not rule_audited_state_allowed(current, target):
        raise ValueError("rule_audited_state: cannot go from %s to %s" % (current, target))
    return target


def rule_audited_state_terminal():
    """List the states of the holds flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_AUDITED_STATE.items() if not nxt)


_AUDIT_LEGACY_PARSE_KEYS = ('density', 'depth', 'capacity', 'retries')


def audit_legacy_parse(text):
    """Parse 'key=value;key=value' holds settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_LEGACY_PARSE_KEYS:
            raise ValueError("audit_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


GATE_RELAXED_TIER = ((353, 'high'), (622, 'thin'), (679, 'mid'), (768, 'calm'))


def gate_relaxed_tier(value):
    """Return the active band for a holds height.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_relaxed_tier: negative value %r" % (value,))
    for limit, label in GATE_RELAXED_TIER:
        if value <= limit:
            return label
    return GATE_RELAXED_TIER[-1][1]


_GATE_REGIONAL_NORM_REPLACEMENTS = (('~', '+'), ('_', ' no '), ('#', ' and '))


def gate_regional_norm(text):
    """Normalize a free-text holds label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:61]


_LIMIT_BULK_REGEX_RE = re.compile(r"^FCM-[0-9]{5,7}$")


def limit_bulk_regex(code):
    """Validate a holds secondary code (FCM-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_BULK_REGEX_RE.match(cleaned):
        raise ValueError("limit_bulk_regex: malformed code %r" % (code,))
    return cleaned


class PlanRelaxedClass(object):
    """A holds record with velocity and count limits."""

    MAX_VELOCITY = 100

    def __init__(self, ident, velocity, count=0):
        if not ident:
            raise ValueError("PlanRelaxedClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("PlanRelaxedClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.count = count

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "count": self.count}

    def is_over(self):
        """True when count exceeds 4x the velocity."""
        return self.count > self.velocity * 4

    def __repr__(self):
        return "PlanRelaxedClass(%r, velocity=%r)" % (self.ident, self.velocity)


_LIMIT_TENTATIVE_SCORE_WEIGHTS = {'window': 8, 'offset': 5, 'ratio': 9, 'rank': 8}


def limit_tentative_score(record):
    """Weighted holds volume score clamped to 0..250."""
    total = 0
    for key, weight in _LIMIT_TENTATIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_tentative_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_MATCH_ROUTINE_SCORE_WEIGHTS = {'quota': 4, 'budget': 8, 'score': 5, 'rank': 4}


def match_routine_score(record):
    """Weighted holds limit score clamped to 0..50."""
    total = 0
    for key, weight in _MATCH_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))


_SLOT_ARCHIVED_SCORE_WEIGHTS = {'age': 2, 'limit': 5, 'height': 2, 'level': 2}


def slot_archived_score(record):
    """Weighted holds rank score clamped to 0..100."""
    total = 0
    for key, weight in _SLOT_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("slot_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))
