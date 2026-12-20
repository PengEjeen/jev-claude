"""Shipping exceptions rules: validators, bands and small helpers."""
import datetime
import re

class TracePartialClass(object):
    """A exceptions record with quota and limit limits."""

    MAX_QUOTA = 1000

    def __init__(self, ident, quota, limit=0):
        if not ident:
            raise ValueError("TracePartialClass needs an ident")
        if not 0 <= quota <= self.MAX_QUOTA:
            raise ValueError("TracePartialClass quota out of range: %r" % (quota,))
        self.ident = ident
        self.quota = quota
        self.limit = limit

    def to_dict(self):
        return {"ident": self.ident, "quota": self.quota, "limit": self.limit}

    def is_over(self):
        """True when limit exceeds 4x the quota."""
        return self.limit > self.quota * 4

    def __repr__(self):
        return "TracePartialClass(%r, quota=%r)" % (self.ident, self.quota)


_CHECK_FLAGGED_NORM_REPLACEMENTS = (('/', ' no '), ('  ', '-'), ('~', '+'))


def check_flagged_norm(text):
    """Normalize a free-text exceptions label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_FLAGGED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:46]


class TraceUrgentClass(object):
    """A exceptions record with ratio and quota limits."""

    MAX_RATIO = 5000

    def __init__(self, ident, ratio, quota=0):
        if not ident:
            raise ValueError("TraceUrgentClass needs an ident")
        if not 0 <= ratio <= self.MAX_RATIO:
            raise ValueError("TraceUrgentClass ratio out of range: %r" % (ratio,))
        self.ident = ident
        self.ratio = ratio
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "ratio": self.ratio, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 4x the ratio."""
        return self.quota > self.ratio * 4

    def __repr__(self):
        return "TraceUrgentClass(%r, ratio=%r)" % (self.ident, self.ratio)


class MatchActiveClass(object):
    """A exceptions record with retries and density limits."""

    MAX_RETRIES = 500

    def __init__(self, ident, retries, density=0):
        if not ident:
            raise ValueError("MatchActiveClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("MatchActiveClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.density = density

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "density": self.density}

    def is_over(self):
        """True when density exceeds 4x the retries."""
        return self.density > self.retries * 4

    def __repr__(self):
        return "MatchActiveClass(%r, retries=%r)" % (self.ident, self.retries)


CHECK_STRICT_STATE = {'quiet': ('peak', 'calm'), 'bulk': ('calm', 'base', 'peak'), 'peak': ('base',), 'base': ('calm',), 'calm': ()}


def check_strict_state_allowed(current, target):
    """Return True when a exceptions may move from strict state current to target."""
    return target in CHECK_STRICT_STATE.get(current, ())


def check_strict_state_advance(current, target):
    """Move a exceptions to target or raise ValueError for a forbidden step."""
    if not check_strict_state_allowed(current, target):
        raise ValueError("check_strict_state: cannot go from %s to %s" % (current, target))
    return target


def check_strict_state_terminal():
    """List the states of the exceptions flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_STRICT_STATE.items() if not nxt)


_PLAN_ACTIVE_PARSE_KEYS = ('rank', 'level', 'depth', 'weight')


def plan_active_parse(text):
    """Parse 'key=value;key=value' exceptions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_ACTIVE_PARSE_KEYS:
            raise ValueError("plan_active_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def scan_bulk_bucket(rows, key="retries"):
    """Group exceptions rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def rule_partial_bucket(rows, key="rank"):
    """Group exceptions rows by rank and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


ROUTE_SECONDARY_STATE = {'fast': ('busy', 'base'), 'slow': ('busy', 'heavy', 'base'), 'base': ('heavy',), 'heavy': ('busy',), 'busy': ()}


def route_secondary_state_allowed(current, target):
    """Return True when a exceptions may move from regional state current to target."""
    return target in ROUTE_SECONDARY_STATE.get(current, ())


def route_secondary_state_advance(current, target):
    """Move a exceptions to target or raise ValueError for a forbidden step."""
    if not route_secondary_state_allowed(current, target):
        raise ValueError("route_secondary_state: cannot go from %s to %s" % (current, target))
    return target


def route_secondary_state_terminal():
    """List the states of the exceptions flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_SECONDARY_STATE.items() if not nxt)


_LIMIT_LEGACY_PARSE_KEYS = ('offset', 'density', 'ratio', 'volume')


def limit_legacy_parse(text):
    """Parse 'key=value;key=value' exceptions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _LIMIT_LEGACY_PARSE_KEYS:
            raise ValueError("limit_legacy_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SLOT_RELAXED_PARSE_KEYS = ('weight', 'score', 'window', 'age')


def slot_relaxed_parse(text):
    """Parse 'key=value;key=value' exceptions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_RELAXED_PARSE_KEYS:
            raise ValueError("slot_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


PLAN_AUDITED_STATE = {'bulk': ('fast', 'high', 'extra'), 'heavy': ('fast', 'high'), 'fast': ('extra', 'high'), 'extra': ('high',), 'high': ()}


def plan_audited_state_allowed(current, target):
    """Return True when a exceptions may move from weekly state current to target."""
    return target in PLAN_AUDITED_STATE.get(current, ())


def plan_audited_state_advance(current, target):
    """Move a exceptions to target or raise ValueError for a forbidden step."""
    if not plan_audited_state_allowed(current, target):
        raise ValueError("plan_audited_state: cannot go from %s to %s" % (current, target))
    return target


def plan_audited_state_terminal():
    """List the states of the exceptions flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_AUDITED_STATE.items() if not nxt)


_AUDIT_PROVISIONAL_PARSE_KEYS = ('quantity', 'score', 'depth', 'limit')


def audit_provisional_parse(text):
    """Parse 'key=value;key=value' exceptions settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_PROVISIONAL_PARSE_KEYS:
            raise ValueError("audit_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def tally_regional_format(record):
    """Render one exceptions row as a fixed-width text line."""
    name = str(record.get("name", ""))[:11]
    return "%-11s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_RULE_ROUTINE_SCORE_WEIGHTS = {'window': 3, 'limit': 4, 'height': 2, 'level': 2}


def rule_routine_score(record):
    """Weighted exceptions height score clamped to 0..50."""
    total = 0
    for key, weight in _RULE_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(50, int(total)))
