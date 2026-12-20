"""Billing exports rules: validators, bands and small helpers."""
import datetime
import re

_PLAN_URGENT_CHECKSUM_WEIGHTS = (4, 4, 6, 4)


def plan_urgent_checksum(digits):
    """Compute the mod-10 check digit for a exports reference."""
    if not digits or not digits.isdigit():
        raise ValueError("plan_urgent_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _PLAN_URGENT_CHECKSUM_WEIGHTS[index % len(_PLAN_URGENT_CHECKSUM_WEIGHTS)]
    return total % 10


def plan_urgent_checksum_ok(reference):
    """Return True when the last character of exports reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and plan_urgent_checksum(body) == int(check)


def rule_routine_format(record):
    """Render one exports row as a fixed-width text line."""
    name = str(record.get("name", ""))[:17]
    return "%-17s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_PLAN_NIGHTLY_SCORE_WEIGHTS = {'capacity': 1, 'span': 2, 'width': 4, 'height': 2}


def plan_nightly_score(record):
    """Weighted exports density score clamped to 0..999."""
    total = 0
    for key, weight in _PLAN_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("plan_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_AUDIT_FLAGGED_REGEX_RE = re.compile(r"^DN-[A-Z0-9]{5,8}$")


def audit_flagged_regex(code):
    """Validate a exports nightly code (DN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_flagged_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_FLAGGED_REGEX_RE.match(cleaned):
        raise ValueError("audit_flagged_regex: malformed code %r" % (code,))
    return cleaned


class LimitFlaggedClass(object):
    """A exports record with velocity and budget limits."""

    MAX_VELOCITY = 100

    def __init__(self, ident, velocity, budget=0):
        if not ident:
            raise ValueError("LimitFlaggedClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("LimitFlaggedClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 2x the velocity."""
        return self.budget > self.velocity * 2

    def __repr__(self):
        return "LimitFlaggedClass(%r, velocity=%r)" % (self.ident, self.velocity)


class RuleSecondaryClass(object):
    """A exports record with quantity and ratio limits."""

    MAX_QUANTITY = 5000

    def __init__(self, ident, quantity, ratio=0):
        if not ident:
            raise ValueError("RuleSecondaryClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("RuleSecondaryClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.ratio = ratio

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "ratio": self.ratio}

    def is_over(self):
        """True when ratio exceeds 3x the quantity."""
        return self.ratio > self.quantity * 3

    def __repr__(self):
        return "RuleSecondaryClass(%r, quantity=%r)" % (self.ident, self.quantity)


CHECK_RELAXED_STATE = {'mid': ('bulk', 'high', 'slow'), 'fast': ('bulk', 'high'), 'high': ('bulk', 'slow'), 'bulk': ('slow',), 'slow': ()}


def check_relaxed_state_allowed(current, target):
    """Return True when a exports may move from legacy state current to target."""
    return target in CHECK_RELAXED_STATE.get(current, ())


def check_relaxed_state_advance(current, target):
    """Move a exports to target or raise ValueError for a forbidden step."""
    if not check_relaxed_state_allowed(current, target):
        raise ValueError("check_relaxed_state: cannot go from %s to %s" % (current, target))
    return target


def check_relaxed_state_terminal():
    """List the states of the exports flow that have no outgoing step."""
    return sorted(state for state, nxt in CHECK_RELAXED_STATE.items() if not nxt)


TRACE_BULK_TIER = ((14, 'thin'), (144, 'light'), (273, 'bulk'), (389, 'low'))


def trace_bulk_tier(value):
    """Return the nightly band for a exports window.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("trace_bulk_tier: negative value %r" % (value,))
    for limit, label in TRACE_BULK_TIER:
        if value <= limit:
            return label
    return TRACE_BULK_TIER[-1][1]


_SLOT_BULK_PARSE_KEYS = ('quota', 'age', 'rank', 'limit')


def slot_bulk_parse(text):
    """Parse 'key=value;key=value' exports settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_BULK_PARSE_KEYS:
            raise ValueError("slot_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_ARCHIVED_REGEX_RE = re.compile(r"^GNC-[A-F0-9]{5,10}$")


def route_archived_regex(code):
    """Validate a exports nightly code (GNC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("route_archived_regex: malformed code %r" % (code,))
    return cleaned


class SlotAuditedClass(object):
    """A exports record with margin and height limits."""

    MAX_MARGIN = 100

    def __init__(self, ident, margin, height=0):
        if not ident:
            raise ValueError("SlotAuditedClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("SlotAuditedClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "height": self.height}

    def is_over(self):
        """True when height exceeds 2x the margin."""
        return self.height > self.margin * 2

    def __repr__(self):
        return "SlotAuditedClass(%r, margin=%r)" % (self.ident, self.margin)


SCAN_AUDITED_TIER = ((338, 'thin'), (571, 'bulk'), (641, 'base'), (819, 'quiet'))


def scan_audited_tier(value):
    """Return the routine band for a exports ratio.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_audited_tier: negative value %r" % (value,))
    for limit, label in SCAN_AUDITED_TIER:
        if value <= limit:
            return label
    return SCAN_AUDITED_TIER[-1][1]


_TALLY_SECONDARY_NORM_REPLACEMENTS = (('/', '+'), ('--', '-'), ('~', ' no '))


def tally_secondary_norm(text):
    """Normalize a free-text exports label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:43]


def trace_verified_bucket(rows, key="budget"):
    """Group exports rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_RELAXED_NORM_REPLACEMENTS = (('--', '+'), ('  ', ' and '), ('~', ' no '))


def check_relaxed_norm(text):
    """Normalize a free-text exports label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:49]
