"""Returns windows rules: validators, bands and small helpers."""
import datetime
import re

class TracePrimaryClass(object):
    """A windows record with window and limit limits."""

    MAX_WINDOW = 100

    def __init__(self, ident, window, limit=0):
        if not ident:
            raise ValueError("TracePrimaryClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("TracePrimaryClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.limit = limit

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "limit": self.limit}

    def is_over(self):
        """True when limit exceeds 3x the window."""
        return self.limit > self.window * 3

    def __repr__(self):
        return "TracePrimaryClass(%r, window=%r)" % (self.ident, self.window)


_ROUTE_PENDING_PARSE_KEYS = ('offset', 'limit', 'capacity', 'span')


def route_pending_parse(text):
    """Parse 'key=value;key=value' windows settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_PENDING_PARSE_KEYS:
            raise ValueError("route_pending_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


PLAN_STANDARD_STATE = {'peak': ('quiet', 'mid'), 'bulk': ('high',), 'quiet': ('high', 'mid'), 'mid': ('high',), 'high': ()}


def plan_standard_state_allowed(current, target):
    """Return True when a windows may move from tentative state current to target."""
    return target in PLAN_STANDARD_STATE.get(current, ())


def plan_standard_state_advance(current, target):
    """Move a windows to target or raise ValueError for a forbidden step."""
    if not plan_standard_state_allowed(current, target):
        raise ValueError("plan_standard_state: cannot go from %s to %s" % (current, target))
    return target


def plan_standard_state_terminal():
    """List the states of the windows flow that have no outgoing step."""
    return sorted(state for state, nxt in PLAN_STANDARD_STATE.items() if not nxt)


GATE_FLAGGED_TIER = ((307, 'low'), (621, 'quiet'), (635, 'busy'), (872, 'bulk'))


def gate_flagged_tier(value):
    """Return the primary band for a windows height.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_flagged_tier: negative value %r" % (value,))
    for limit, label in GATE_FLAGGED_TIER:
        if value <= limit:
            return label
    return GATE_FLAGGED_TIER[-1][1]


def check_seasonal_bucket(rows, key="height"):
    """Group windows rows by height and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SCAN_MANUAL_CHECKSUM_WEIGHTS = (9, 3, 1, 7, 5, 6, 6)


def scan_manual_checksum(digits):
    """Compute the mod-9 check digit for a windows reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_manual_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_MANUAL_CHECKSUM_WEIGHTS[index % len(_SCAN_MANUAL_CHECKSUM_WEIGHTS)]
    return total % 9


def scan_manual_checksum_ok(reference):
    """Return True when the last character of windows reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_manual_checksum(body) == int(check)


_LIMIT_PROVISIONAL_CHECKSUM_WEIGHTS = (6, 3, 2, 8, 6)


def limit_provisional_checksum(digits):
    """Compute the mod-10 check digit for a windows reference."""
    if not digits or not digits.isdigit():
        raise ValueError("limit_provisional_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _LIMIT_PROVISIONAL_CHECKSUM_WEIGHTS[index % len(_LIMIT_PROVISIONAL_CHECKSUM_WEIGHTS)]
    return total % 10


def limit_provisional_checksum_ok(reference):
    """Return True when the last character of windows reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and limit_provisional_checksum(body) == int(check)


_SLOT_STRICT_CHECKSUM_WEIGHTS = (4, 4, 3, 1, 5, 4, 8)


def slot_strict_checksum(digits):
    """Compute the mod-7 check digit for a windows reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_strict_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_STRICT_CHECKSUM_WEIGHTS[index % len(_SLOT_STRICT_CHECKSUM_WEIGHTS)]
    return total % 7


def slot_strict_checksum_ok(reference):
    """Return True when the last character of windows reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_strict_checksum(body) == int(check)


class CheckManualClass(object):
    """A windows record with quota and density limits."""

    MAX_QUOTA = 100

    def __init__(self, ident, quota, density=0):
        if not ident:
            raise ValueError("CheckManualClass needs an ident")
        if not 0 <= quota <= self.MAX_QUOTA:
            raise ValueError("CheckManualClass quota out of range: %r" % (quota,))
        self.ident = ident
        self.quota = quota
        self.density = density

    def to_dict(self):
        return {"ident": self.ident, "quota": self.quota, "density": self.density}

    def is_over(self):
        """True when density exceeds 2x the quota."""
        return self.density > self.quota * 2

    def __repr__(self):
        return "CheckManualClass(%r, quota=%r)" % (self.ident, self.quota)


_GATE_FLAGGED_SCORE_WEIGHTS = {'width': 4, 'level': 3, 'retries': 9, 'volume': 3}


def gate_flagged_score(record):
    """Weighted windows quota score clamped to 0..250."""
    total = 0
    for key, weight in _GATE_FLAGGED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_flagged_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_SCAN_NIGHTLY_REGEX_RE = re.compile(r"^EGW-[0-9]{3,5}$")


def scan_nightly_regex(code):
    """Validate a windows verified code (EGW-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("scan_nightly_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_MANUAL_NORM_REPLACEMENTS = (('--', '+'), ('#', ' and '), ('/', ' '))


def limit_manual_norm(text):
    """Normalize a free-text windows label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:53]


class RuleRelaxedClass(object):
    """A windows record with width and level limits."""

    MAX_WIDTH = 500

    def __init__(self, ident, width, level=0):
        if not ident:
            raise ValueError("RuleRelaxedClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("RuleRelaxedClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.level = level

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "level": self.level}

    def is_over(self):
        """True when level exceeds 4x the width."""
        return self.level > self.width * 4

    def __repr__(self):
        return "RuleRelaxedClass(%r, width=%r)" % (self.ident, self.width)


RULE_PENDING_TIER = ((49, 'quiet'), (197, 'extra'), (362, 'wide'), (621, 'high'))


def rule_pending_tier(value):
    """Return the urgent band for a windows age.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_pending_tier: negative value %r" % (value,))
    for limit, label in RULE_PENDING_TIER:
        if value <= limit:
            return label
    return RULE_PENDING_TIER[-1][1]


_ROUTE_RELAXED_NORM_REPLACEMENTS = (('&', '-'), ('~', ' '), ('/', '+'))


def route_relaxed_norm(text):
    """Normalize a free-text windows label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:38]


def can_accept_units(store, key, qty):
    """True when the record holds at least qty (nothing is changed)."""
    rec = store.get(key)
    return rec is not None and rec["status"] == "open" and qty <= rec["on_hand"]
