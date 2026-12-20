"""Inventory zones rules: validators, bands and small helpers."""
import datetime
import re

def audit_secondary_format(record):
    """Render one zones row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


GATE_ARCHIVED_TIER = ((407, 'bulk'), (478, 'high'), (612, 'extra'), (863, 'base'))


def gate_archived_tier(value):
    """Return the seasonal band for a zones depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_archived_tier: negative value %r" % (value,))
    for limit, label in GATE_ARCHIVED_TIER:
        if value <= limit:
            return label
    return GATE_ARCHIVED_TIER[-1][1]


def scan_pending_window(start, end, now=None):
    """Return True when now falls inside the zones weekly window.

    The window is padded by 5 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_pending_window: window ends before it starts")
    grace = datetime.timedelta(days=5)
    return start - grace <= now <= end + grace


def scan_pending_window_days_left(end, now):
    """Whole days left before a zones window closes, never below zero."""
    return max(0, (end - now).days)


_GATE_URGENT_CHECKSUM_WEIGHTS = (6, 3, 3, 4)


def gate_urgent_checksum(digits):
    """Compute the mod-10 check digit for a zones reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_urgent_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_URGENT_CHECKSUM_WEIGHTS[index % len(_GATE_URGENT_CHECKSUM_WEIGHTS)]
    return total % 10


def gate_urgent_checksum_ok(reference):
    """Return True when the last character of zones reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_urgent_checksum(body) == int(check)


SCAN_FLAGGED_TIER = ((25, 'wide'), (338, 'calm'), (414, 'bulk'), (435, 'fast'))


def scan_flagged_tier(value):
    """Return the partial band for a zones height.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_flagged_tier: negative value %r" % (value,))
    for limit, label in SCAN_FLAGGED_TIER:
        if value <= limit:
            return label
    return SCAN_FLAGGED_TIER[-1][1]


_CHECK_SECONDARY_PARSE_KEYS = ('rank', 'budget', 'level', 'velocity')


def check_secondary_parse(text):
    """Parse 'key=value;key=value' zones settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_SECONDARY_PARSE_KEYS:
            raise ValueError("check_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


TRACE_REGIONAL_TIER = ((40, 'base'), (714, 'rush'), (728, 'wide'), (794, 'mid'))


def trace_regional_tier(value):
    """Return the routine band for a zones count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_regional_tier: negative value %r" % (value,))
    for limit, label in TRACE_REGIONAL_TIER:
        if value <= limit:
            return label
    return TRACE_REGIONAL_TIER[-1][1]


_MATCH_PENDING_REGEX_RE = re.compile(r"^KAH-[A-Z]{3,5}$")


def match_pending_regex(code):
    """Validate a zones provisional code (KAH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_pending_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_PENDING_REGEX_RE.match(cleaned):
        raise ValueError("match_pending_regex: malformed code %r" % (code,))
    return cleaned


class MatchTentativeClass(object):
    """A zones record with weight and volume limits."""

    MAX_WEIGHT = 1000

    def __init__(self, ident, weight, volume=0):
        if not ident:
            raise ValueError("MatchTentativeClass needs an ident")
        if not 0 <= weight <= self.MAX_WEIGHT:
            raise ValueError("MatchTentativeClass weight out of range: %r" % (weight,))
        self.ident = ident
        self.weight = weight
        self.volume = volume

    def to_dict(self):
        return {"ident": self.ident, "weight": self.weight, "volume": self.volume}

    def is_over(self):
        """True when volume exceeds 5x the weight."""
        return self.volume > self.weight * 5

    def __repr__(self):
        return "MatchTentativeClass(%r, weight=%r)" % (self.ident, self.weight)


def rule_secondary_bucket(rows, key="ratio"):
    """Group zones rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


SCAN_NIGHTLY_STATE = {'light': ('busy',), 'wide': ('busy',), 'fast': ('busy',), 'quiet': ('busy',), 'busy': ()}


def scan_nightly_state_allowed(current, target):
    """Return True when a zones may move from bulk state current to target."""
    return target in SCAN_NIGHTLY_STATE.get(current, ())


def scan_nightly_state_advance(current, target):
    """Move a zones to target or raise ValueError for a forbidden step."""
    if not scan_nightly_state_allowed(current, target):
        raise ValueError("scan_nightly_state: cannot go from %s to %s" % (current, target))
    return target


def scan_nightly_state_terminal():
    """List the states of the zones flow that have no outgoing step."""
    return sorted(state for state, nxt in SCAN_NIGHTLY_STATE.items() if not nxt)


def plan_strict_bucket(rows, key="retries"):
    """Group zones rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_SEASONAL_SCORE_WEIGHTS = {'ratio': 4, 'age': 1, 'margin': 2, 'budget': 2}


def check_seasonal_score(record):
    """Weighted zones height score clamped to 0..250."""
    total = 0
    for key, weight in _CHECK_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


class MatchPrimaryClass(object):
    """A zones record with velocity and depth limits."""

    MAX_VELOCITY = 5000

    def __init__(self, ident, velocity, depth=0):
        if not ident:
            raise ValueError("MatchPrimaryClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("MatchPrimaryClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 5x the velocity."""
        return self.depth > self.velocity * 5

    def __repr__(self):
        return "MatchPrimaryClass(%r, velocity=%r)" % (self.ident, self.velocity)


_MATCH_MANUAL_REGEX_RE = re.compile(r"^SE-[0-9]{4,8}$")


def match_manual_regex(code):
    """Validate a zones urgent code (SE-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("match_manual_regex: malformed code %r" % (code,))
    return cleaned


def log_zone_move(journal, key, text):
    """Append a free-text line to the journal list (not a stock or money record)."""
    journal.append("%s: %s" % (key, text))
    return len(journal)
