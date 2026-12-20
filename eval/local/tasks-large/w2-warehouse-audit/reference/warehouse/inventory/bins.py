"""Inventory bins rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_MATCH_FLAGGED_PARSE_KEYS = ('score', 'level', 'offset', 'ratio')


def match_flagged_parse(text):
    """Parse 'key=value;key=value' bins settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_FLAGGED_PARSE_KEYS:
            raise ValueError("match_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class PlanRegionalClass(object):
    """A bins record with density and window limits."""

    MAX_DENSITY = 500

    def __init__(self, ident, density, window=0):
        if not ident:
            raise ValueError("PlanRegionalClass needs an ident")
        if not 0 <= density <= self.MAX_DENSITY:
            raise ValueError("PlanRegionalClass density out of range: %r" % (density,))
        self.ident = ident
        self.density = density
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "density": self.density, "window": self.window}

    def is_over(self):
        """True when window exceeds 2x the density."""
        return self.window > self.density * 2

    def __repr__(self):
        return "PlanRegionalClass(%r, density=%r)" % (self.ident, self.density)


_CHECK_SECONDARY_CHECKSUM_WEIGHTS = (4, 8, 8, 9)


def check_secondary_checksum(digits):
    """Compute the mod-9 check digit for a bins reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_secondary_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_SECONDARY_CHECKSUM_WEIGHTS[index % len(_CHECK_SECONDARY_CHECKSUM_WEIGHTS)]
    return total % 9


def check_secondary_checksum_ok(reference):
    """Return True when the last character of bins reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_secondary_checksum(body) == int(check)


_TRACE_STRICT_PARSE_KEYS = ('level', 'limit', 'window', 'offset')


def trace_strict_parse(text):
    """Parse 'key=value;key=value' bins settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_STRICT_PARSE_KEYS:
            raise ValueError("trace_strict_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def trace_regional_window(start, end, now=None):
    """Return True when now falls inside the bins seasonal window.

    The window is padded by 3 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_regional_window: window ends before it starts")
    grace = datetime.timedelta(days=3)
    return start - grace <= now <= end + grace


def trace_regional_window_days_left(end, now):
    """Whole days left before a bins window closes, never below zero."""
    return max(0, (end - now).days)


RULE_ACTIVE_TIER = ((212, 'high'), (637, 'bulk'), (801, 'wide'), (886, 'extra'))


def rule_active_tier(value):
    """Return the provisional band for a bins budget.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("rule_active_tier: negative value %r" % (value,))
    for limit, label in RULE_ACTIVE_TIER:
        if value <= limit:
            return label
    return RULE_ACTIVE_TIER[-1][1]


def audit_bulk_window(start, end, now=None):
    """Return True when now falls inside the bins strict window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_bulk_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def audit_bulk_window_days_left(end, now):
    """Whole days left before a bins window closes, never below zero."""
    return max(0, (end - now).days)


class TraceBulkClass(object):
    """A bins record with weight and depth limits."""

    MAX_WEIGHT = 500

    def __init__(self, ident, weight, depth=0):
        if not ident:
            raise ValueError("TraceBulkClass needs an ident")
        if not 0 <= weight <= self.MAX_WEIGHT:
            raise ValueError("TraceBulkClass weight out of range: %r" % (weight,))
        self.ident = ident
        self.weight = weight
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "weight": self.weight, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 2x the weight."""
        return self.depth > self.weight * 2

    def __repr__(self):
        return "TraceBulkClass(%r, weight=%r)" % (self.ident, self.weight)


def plan_archived_bucket(rows, key="depth"):
    """Group bins rows by depth and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class TallyNightlyClass(object):
    """A bins record with volume and width limits."""

    MAX_VOLUME = 500

    def __init__(self, ident, volume, width=0):
        if not ident:
            raise ValueError("TallyNightlyClass needs an ident")
        if not 0 <= volume <= self.MAX_VOLUME:
            raise ValueError("TallyNightlyClass volume out of range: %r" % (volume,))
        self.ident = ident
        self.volume = volume
        self.width = width

    def to_dict(self):
        return {"ident": self.ident, "volume": self.volume, "width": self.width}

    def is_over(self):
        """True when width exceeds 4x the volume."""
        return self.width > self.volume * 4

    def __repr__(self):
        return "TallyNightlyClass(%r, volume=%r)" % (self.ident, self.volume)


_TRACE_STRICT_NORM_REPLACEMENTS = (('#', ' '), ('~', '+'), ('  ', '-'))


def trace_strict_norm(text):
    """Normalize a free-text bins label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_STRICT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:24]


class GatePendingClass(object):
    """A bins record with rank and margin limits."""

    MAX_RANK = 5000

    def __init__(self, ident, rank, margin=0):
        if not ident:
            raise ValueError("GatePendingClass needs an ident")
        if not 0 <= rank <= self.MAX_RANK:
            raise ValueError("GatePendingClass rank out of range: %r" % (rank,))
        self.ident = ident
        self.rank = rank
        self.margin = margin

    def to_dict(self):
        return {"ident": self.ident, "rank": self.rank, "margin": self.margin}

    def is_over(self):
        """True when margin exceeds 3x the rank."""
        return self.margin > self.rank * 3

    def __repr__(self):
        return "GatePendingClass(%r, rank=%r)" % (self.ident, self.rank)


def audit_strict_format(record):
    """Render one bins row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


ROUTE_LEGACY_STATE = {'wide': ('high', 'slow', 'light', 'quiet'), 'high': ('quiet', 'light'), 'light': ('slow',), 'quiet': ('slow',), 'slow': ()}


def route_legacy_state_allowed(current, target):
    """Return True when a bins may move from standard state current to target."""
    return target in ROUTE_LEGACY_STATE.get(current, ())


def route_legacy_state_advance(current, target):
    """Move a bins to target or raise ValueError for a forbidden step."""
    if not route_legacy_state_allowed(current, target):
        raise ValueError("route_legacy_state: cannot go from %s to %s" % (current, target))
    return target


def route_legacy_state_terminal():
    """List the states of the bins flow that have no outgoing step."""
    return sorted(state for state, nxt in ROUTE_LEGACY_STATE.items() if not nxt)


_MATCH_ACTIVE_REGEX_RE = re.compile(r"^LBM-[A-Z]{4,6}$")


def match_active_regex(code):
    """Validate a bins routine code (LBM-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("match_active_regex: malformed code %r" % (code,))
    return cleaned


def pick_from_bin(store, bin_id, qty):
    """Pick from bin."""
    if qty < 0:
        raise ValueError("pick_from_bin: negative qty")
    rec = store[bin_id]
    if qty > rec["on_hand"]:
        raise ValueError("pick_from_bin: only %d left" % rec["on_hand"])
    before = copy.deepcopy(rec)
    rec["on_hand"] -= qty
    audit.record("pick_from_bin", "bins", bin_id, before, rec)
    return rec["on_hand"]


def bin_available(store, key):
    """Units free to promise: on hand minus reserved."""
    rec = store[key]
    return rec["on_hand"] - rec.get("reserved", 0)
