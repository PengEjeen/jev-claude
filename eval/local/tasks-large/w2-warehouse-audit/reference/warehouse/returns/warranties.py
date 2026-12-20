"""Returns warranties rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

CHECK_PRIORITY_TIER = ((243, 'high'), (443, 'quiet'), (827, 'bulk'), (893, 'mid'))


def check_priority_tier(value):
    """Return the priority band for a warranties count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_priority_tier: negative value %r" % (value,))
    for limit, label in CHECK_PRIORITY_TIER:
        if value <= limit:
            return label
    return CHECK_PRIORITY_TIER[-1][1]


def slot_manual_bucket(rows, key="ratio"):
    """Group warranties rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


SLOT_SECONDARY_TIER = ((193, 'calm'), (476, 'thin'), (597, 'peak'), (672, 'extra'))


def slot_secondary_tier(value):
    """Return the primary band for a warranties rank.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_secondary_tier: negative value %r" % (value,))
    for limit, label in SLOT_SECONDARY_TIER:
        if value <= limit:
            return label
    return SLOT_SECONDARY_TIER[-1][1]


_RULE_TENTATIVE_NORM_REPLACEMENTS = (('#', ' and '), ('&', ' no '), ('/', '-'))


def rule_tentative_norm(text):
    """Normalize a free-text warranties label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_TENTATIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:64]


_MATCH_PROVISIONAL_PARSE_KEYS = ('budget', 'velocity', 'depth', 'density')


def match_provisional_parse(text):
    """Parse 'key=value;key=value' warranties settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_PROVISIONAL_PARSE_KEYS:
            raise ValueError("match_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SLOT_WEEKLY_REGEX_RE = re.compile(r"^EBD-[A-Z0-9]{5,9}$")


def slot_weekly_regex(code):
    """Validate a warranties weekly code (EBD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("slot_weekly_regex: malformed code %r" % (code,))
    return cleaned


def plan_bulk_format(record):
    """Render one warranties row as a fixed-width text line."""
    name = str(record.get("name", ""))[:16]
    return "%-16s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


class SlotProvisionalClass(object):
    """A warranties record with capacity and quantity limits."""

    MAX_CAPACITY = 500

    def __init__(self, ident, capacity, quantity=0):
        if not ident:
            raise ValueError("SlotProvisionalClass needs an ident")
        if not 0 <= capacity <= self.MAX_CAPACITY:
            raise ValueError("SlotProvisionalClass capacity out of range: %r" % (capacity,))
        self.ident = ident
        self.capacity = capacity
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "capacity": self.capacity, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 4x the capacity."""
        return self.quantity > self.capacity * 4

    def __repr__(self):
        return "SlotProvisionalClass(%r, capacity=%r)" % (self.ident, self.capacity)


_GATE_VERIFIED_CHECKSUM_WEIGHTS = (4, 2, 6, 5)


def gate_verified_checksum(digits):
    """Compute the mod-9 check digit for a warranties reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_VERIFIED_CHECKSUM_WEIGHTS[index % len(_GATE_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 9


def gate_verified_checksum_ok(reference):
    """Return True when the last character of warranties reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_verified_checksum(body) == int(check)


class RoutePendingClass(object):
    """A warranties record with limit and volume limits."""

    MAX_LIMIT = 5000

    def __init__(self, ident, limit, volume=0):
        if not ident:
            raise ValueError("RoutePendingClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("RoutePendingClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.volume = volume

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "volume": self.volume}

    def is_over(self):
        """True when volume exceeds 2x the limit."""
        return self.volume > self.limit * 2

    def __repr__(self):
        return "RoutePendingClass(%r, limit=%r)" % (self.ident, self.limit)


_CHECK_VERIFIED_PARSE_KEYS = ('quantity', 'retries', 'score', 'ratio')


def check_verified_parse(text):
    """Parse 'key=value;key=value' warranties settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_VERIFIED_PARSE_KEYS:
            raise ValueError("check_verified_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class MatchStrictClass(object):
    """A warranties record with span and rank limits."""

    MAX_SPAN = 5000

    def __init__(self, ident, span, rank=0):
        if not ident:
            raise ValueError("MatchStrictClass needs an ident")
        if not 0 <= span <= self.MAX_SPAN:
            raise ValueError("MatchStrictClass span out of range: %r" % (span,))
        self.ident = ident
        self.span = span
        self.rank = rank

    def to_dict(self):
        return {"ident": self.ident, "span": self.span, "rank": self.rank}

    def is_over(self):
        """True when rank exceeds 2x the span."""
        return self.rank > self.span * 2

    def __repr__(self):
        return "MatchStrictClass(%r, span=%r)" % (self.ident, self.span)


class PlanStandardClass(object):
    """A warranties record with score and window limits."""

    MAX_SCORE = 5000

    def __init__(self, ident, score, window=0):
        if not ident:
            raise ValueError("PlanStandardClass needs an ident")
        if not 0 <= score <= self.MAX_SCORE:
            raise ValueError("PlanStandardClass score out of range: %r" % (score,))
        self.ident = ident
        self.score = score
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "score": self.score, "window": self.window}

    def is_over(self):
        """True when window exceeds 5x the score."""
        return self.window > self.score * 5

    def __repr__(self):
        return "PlanStandardClass(%r, score=%r)" % (self.ident, self.score)


_AUDIT_REGIONAL_NORM_REPLACEMENTS = (('--', '+'), ('~', '-'), ('/', ' no '))


def audit_regional_norm(text):
    """Normalize a free-text warranties label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _AUDIT_REGIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:49]


def plan_pending_format(record):
    """Render one warranties row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def consume_warranty_cents(store, warranty_id, amount_cents):
    """Consume warranty cents."""
    if amount_cents < 0:
        raise ValueError("consume_warranty_cents: negative amount_cents")
    rec = store[warranty_id]
    if rec["status"] != "open":
        raise ValueError("consume_warranty_cents: %s is closed" % warranty_id)
    remaining = rec["remaining_cents"] - amount_cents
    if remaining < 0:
        raise ValueError("consume_warranty_cents: only %d left" % rec["remaining_cents"])
    before = copy.deepcopy(rec)
    rec.update({"remaining_cents": remaining, "status": "settled" if remaining == 0 else "open"})
    audit.record("consume_warranty_cents", "warranties", warranty_id, before, rec)
    return rec["status"]
