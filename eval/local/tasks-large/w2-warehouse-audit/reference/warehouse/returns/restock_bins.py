"""Returns restock bins rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_GATE_REGIONAL_CHECKSUM_WEIGHTS = (6, 3, 5, 6)


def gate_regional_checksum(digits):
    """Compute the mod-9 check digit for a restock bins reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_regional_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_REGIONAL_CHECKSUM_WEIGHTS[index % len(_GATE_REGIONAL_CHECKSUM_WEIGHTS)]
    return total % 9


def gate_regional_checksum_ok(reference):
    """Return True when the last character of restock bins reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_regional_checksum(body) == int(check)


class RouteActiveClass(object):
    """A restock bins record with margin and limit limits."""

    MAX_MARGIN = 5000

    def __init__(self, ident, margin, limit=0):
        if not ident:
            raise ValueError("RouteActiveClass needs an ident")
        if not 0 <= margin <= self.MAX_MARGIN:
            raise ValueError("RouteActiveClass margin out of range: %r" % (margin,))
        self.ident = ident
        self.margin = margin
        self.limit = limit

    def to_dict(self):
        return {"ident": self.ident, "margin": self.margin, "limit": self.limit}

    def is_over(self):
        """True when limit exceeds 2x the margin."""
        return self.limit > self.margin * 2

    def __repr__(self):
        return "RouteActiveClass(%r, margin=%r)" % (self.ident, self.margin)


def gate_active_bucket(rows, key="level"):
    """Group restock bins rows by level and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def tally_urgent_format(record):
    """Render one restock bins row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def check_weekly_bucket(rows, key="retries"):
    """Group restock bins rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_ROUTE_AUDITED_NORM_REPLACEMENTS = (('&', ' '), ('~', ' no '), ('  ', '-'))


def route_audited_norm(text):
    """Normalize a free-text restock bins label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _ROUTE_AUDITED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:57]


_RULE_URGENT_SCORE_WEIGHTS = {'level': 2, 'density': 4, 'height': 9, 'limit': 3}


def rule_urgent_score(record):
    """Weighted restock bins retries score clamped to 0..999."""
    total = 0
    for key, weight in _RULE_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("rule_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def plan_active_bucket(rows, key="volume"):
    """Group restock bins rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_ACTIVE_NORM_REPLACEMENTS = (('/', '-'), ('~', ' '), ('#', ' no '))


def plan_active_norm(text):
    """Normalize a free-text restock bins label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_ACTIVE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:51]


_TALLY_URGENT_SCORE_WEIGHTS = {'depth': 9, 'quantity': 5, 'margin': 2, 'quota': 6}


def tally_urgent_score(record):
    """Weighted restock bins height score clamped to 0..250."""
    total = 0
    for key, weight in _TALLY_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


_RULE_VERIFIED_REGEX_RE = re.compile(r"^CH-[A-F0-9]{3,8}$")


def rule_verified_regex(code):
    """Validate a restock bins verified code (CH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("rule_verified_regex: malformed code %r" % (code,))
    return cleaned


def plan_legacy_format(record):
    """Render one restock bins row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TRACE_TENTATIVE_PARSE_KEYS = ('rank', 'retries', 'width', 'density')


def trace_tentative_parse(text):
    """Parse 'key=value;key=value' restock bins settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_TENTATIVE_PARSE_KEYS:
            raise ValueError("trace_tentative_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def trace_tentative_bucket(rows, key="width"):
    """Group restock bins rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_WEEKLY_REGEX_RE = re.compile(r"^RKD-[A-Z]{6,8}$")


def plan_weekly_regex(code):
    """Validate a restock bins verified code (RKD-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("plan_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _PLAN_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("plan_weekly_regex: malformed code %r" % (code,))
    return cleaned


def restock_returned_units(store, bin_id, qty):
    """Restock returned units."""
    if qty < 0:
        raise ValueError("restock_returned_units: negative qty")
    rec = store[bin_id]
    before = copy.deepcopy(rec)
    rec["on_hand"] += qty
    audit.record("restock_returned_units", "restock_bins", bin_id, before, rec)
    return rec["on_hand"]
