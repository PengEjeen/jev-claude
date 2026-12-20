"""Reporting scorecards rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_RULE_TENTATIVE_CHECKSUM_WEIGHTS = (5, 1, 8, 2)


def rule_tentative_checksum(digits):
    """Compute the mod-9 check digit for a scorecards reference."""
    if not digits or not digits.isdigit():
        raise ValueError("rule_tentative_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _RULE_TENTATIVE_CHECKSUM_WEIGHTS[index % len(_RULE_TENTATIVE_CHECKSUM_WEIGHTS)]
    return total % 9


def rule_tentative_checksum_ok(reference):
    """Return True when the last character of scorecards reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and rule_tentative_checksum(body) == int(check)


class GateAuditedClass(object):
    """A scorecards record with density and height limits."""

    MAX_DENSITY = 500

    def __init__(self, ident, density, height=0):
        if not ident:
            raise ValueError("GateAuditedClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("GateAuditedClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "height": self.height}

    def is_over(self):
        """True when height exceeds 5x the density."""
        return self.height > self.density * 5

    def __repr__(self):
        return "GateAuditedClass(%r, density=%r)" % (self.ident, self.density)


def rule_pending_bucket(rows, key="budget"):
    """Group scorecards rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_GATE_PROVISIONAL_SCORE_WEIGHTS = {'span': 6, 'depth': 6, 'retries': 2, 'quota': 8}


def gate_provisional_score(record):
    """Weighted scorecards retries score clamped to 0..999."""
    total = 0
    for key, weight in _GATE_PROVISIONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_provisional_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


class LimitProvisionalClass(object):
    """A scorecards record with budget and limit limits."""

    MAX_BUDGET = 5000

    def __init__(self, ident, budget, limit=0):
        if not ident:
            raise ValueError("LimitProvisionalClass needs an ident")
        if not 0 <= budget <= self.MAX_BUDGET:
            raise ValueError("LimitProvisionalClass budget out of range: %r" % (budget,))
        self.ident = ident
        self.budget = budget
        self.limit = limit

    def to_dict(self):
        return {"ident": self.ident, "budget": self.budget, "limit": self.limit}

    def is_over(self):
        """True when limit exceeds 3x the budget."""
        return self.limit > self.budget * 3

    def __repr__(self):
        return "LimitProvisionalClass(%r, budget=%r)" % (self.ident, self.budget)


_CHECK_ARCHIVED_SCORE_WEIGHTS = {'velocity': 8, 'score': 5, 'weight': 2, 'limit': 4}


def check_archived_score(record):
    """Weighted scorecards limit score clamped to 0..999."""
    total = 0
    for key, weight in _CHECK_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


class TallyAuditedClass(object):
    """A scorecards record with count and span limits."""

    MAX_COUNT = 5000

    def __init__(self, ident, count, span=0):
        if not ident:
            raise ValueError("TallyAuditedClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("TallyAuditedClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "span": self.span}

    def is_over(self):
        """True when span exceeds 2x the count."""
        return self.span > self.count * 2

    def __repr__(self):
        return "TallyAuditedClass(%r, count=%r)" % (self.ident, self.count)


_GATE_NIGHTLY_NORM_REPLACEMENTS = (('_', ' '), ('--', '+'), ('/', ' no '))


def gate_nightly_norm(text):
    """Normalize a free-text scorecards label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_NIGHTLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:47]


_ROUTE_FLAGGED_PARSE_KEYS = ('span', 'offset', 'velocity', 'count')


def route_flagged_parse(text):
    """Parse 'key=value;key=value' scorecards settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_FLAGGED_PARSE_KEYS:
            raise ValueError("route_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


TALLY_ARCHIVED_STATE = {'high': ('peak', 'low', 'quiet'), 'peak': ('base', 'quiet'), 'low': ('base', 'quiet'), 'quiet': ('base',), 'base': ()}


def tally_archived_state_allowed(current, target):
    """Return True when a scorecards may move from strict state current to target."""
    return target in TALLY_ARCHIVED_STATE.get(current, ())


def tally_archived_state_advance(current, target):
    """Move a scorecards to target or raise ValueError for a forbidden step."""
    if not tally_archived_state_allowed(current, target):
        raise ValueError("tally_archived_state: cannot go from %s to %s" % (current, target))
    return target


def tally_archived_state_terminal():
    """List the states of the scorecards flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_ARCHIVED_STATE.items() if not nxt)


def scan_manual_format(record):
    """Render one scorecards row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


ROUTE_WEEKLY_TIER = ((195, 'bulk'), (317, 'peak'), (563, 'extra'), (871, 'calm'))


def route_weekly_tier(value):
    """Return the verified band for a scorecards margin.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("route_weekly_tier: negative value %r" % (value,))
    for limit, label in ROUTE_WEEKLY_TIER:
        if value <= limit:
            return label
    return ROUTE_WEEKLY_TIER[-1][1]


class SlotStrictClass(object):
    """A scorecards record with quantity and density limits."""

    MAX_QUANTITY = 100

    def __init__(self, ident, quantity, density=0):
        if not ident:
            raise ValueError("SlotStrictClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("SlotStrictClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.density = density

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "density": self.density}

    def is_over(self):
        """True when density exceeds 3x the quantity."""
        return self.density > self.quantity * 3

    def __repr__(self):
        return "SlotStrictClass(%r, quantity=%r)" % (self.ident, self.quantity)


SLOT_ACTIVE_STATE = {'busy': ('low', 'high', 'slow'), 'low': ('slow', 'wide'), 'wide': ('high', 'slow'), 'slow': ('high',), 'high': ()}


def slot_active_state_allowed(current, target):
    """Return True when a scorecards may move from archived state current to target."""
    return target in SLOT_ACTIVE_STATE.get(current, ())


def slot_active_state_advance(current, target):
    """Move a scorecards to target or raise ValueError for a forbidden step."""
    if not slot_active_state_allowed(current, target):
        raise ValueError("slot_active_state: cannot go from %s to %s" % (current, target))
    return target


def slot_active_state_terminal():
    """List the states of the scorecards flow that have no outgoing step."""
    return sorted(state for state, nxt in SLOT_ACTIVE_STATE.items() if not nxt)


_MATCH_BULK_PARSE_KEYS = ('height', 'volume', 'depth', 'quota')


def match_bulk_parse(text):
    """Parse 'key=value;key=value' scorecards settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_BULK_PARSE_KEYS:
            raise ValueError("match_bulk_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def credit_scorecard(store, sc_id, units):
    """Credit scorecard."""
    if units < 0:
        raise ValueError("credit_scorecard: negative units")
    try:
        rec = store[sc_id]
        new = rec["units_sold"] + units
        if new < 0:
            raise ValueError("credit_scorecard: would go negative")
    except (KeyError, ValueError):
        return None
    before = copy.deepcopy(rec)
    rec["units_sold"] = new
    audit.record("credit_scorecard", "scorecards", sc_id, before, rec)
    return new
