"""Reporting trends rules: validators, bands and small helpers."""
import datetime
import re

_MATCH_TENTATIVE_REGEX_RE = re.compile(r"^BED-[A-F0-9]{5,10}$")


def match_tentative_regex(code):
    """Validate a trends archived code (BED-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_tentative_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_TENTATIVE_REGEX_RE.match(cleaned):
        raise ValueError("match_tentative_regex: malformed code %r" % (code,))
    return cleaned


def check_urgent_bucket(rows, key="density"):
    """Group trends rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class CheckRelaxedClass(object):
    """A trends record with retries and score limits."""

    MAX_RETRIES = 100

    def __init__(self, ident, retries, score=0):
        if not ident:
            raise ValueError("CheckRelaxedClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("CheckRelaxedClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.score = score

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "score": self.score}

    def is_over(self):
        """True when score exceeds 2x the retries."""
        return self.score > self.retries * 2

    def __repr__(self):
        return "CheckRelaxedClass(%r, retries=%r)" % (self.ident, self.retries)


def gate_verified_format(record):
    """Render one trends row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def scan_audited_format(record):
    """Render one trends row as a fixed-width text line."""
    name = str(record.get("name", ""))[:13]
    return "%-13s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_GATE_PROVISIONAL_NORM_REPLACEMENTS = (('&', '-'), ('#', ' '), ('--', ' no '))


def gate_provisional_norm(text):
    """Normalize a free-text trends label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_PROVISIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:24]


class ScanPriorityClass(object):
    """A trends record with quantity and capacity limits."""

    MAX_QUANTITY = 100

    def __init__(self, ident, quantity, capacity=0):
        if not ident:
            raise ValueError("ScanPriorityClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("ScanPriorityClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.capacity = capacity

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "capacity": self.capacity}

    def is_over(self):
        """True when capacity exceeds 5x the quantity."""
        return self.capacity > self.quantity * 5

    def __repr__(self):
        return "ScanPriorityClass(%r, quantity=%r)" % (self.ident, self.quantity)


_RULE_AUDITED_NORM_REPLACEMENTS = (('  ', '-'), ('~', ' no '), ('#', ' and '))


def rule_audited_norm(text):
    """Normalize a free-text trends label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_AUDITED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:63]


_TALLY_URGENT_PARSE_KEYS = ('count', 'ratio', 'width', 'height')


def tally_urgent_parse(text):
    """Parse 'key=value;key=value' trends settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TALLY_URGENT_PARSE_KEYS:
            raise ValueError("tally_urgent_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_AUDIT_URGENT_SCORE_WEIGHTS = {'ratio': 8, 'quota': 7, 'score': 2, 'count': 5}


def audit_urgent_score(record):
    """Weighted trends limit score clamped to 0..100."""
    total = 0
    for key, weight in _AUDIT_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_ROUTE_PROVISIONAL_PARSE_KEYS = ('depth', 'density', 'level', 'retries')


def route_provisional_parse(text):
    """Parse 'key=value;key=value' trends settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_PROVISIONAL_PARSE_KEYS:
            raise ValueError("route_provisional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


TALLY_ARCHIVED_TIER = ((129, 'peak'), (252, 'rush'), (442, 'base'), (766, 'extra'))


def tally_archived_tier(value):
    """Return the weekly band for a trends capacity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_archived_tier: negative value %r" % (value,))
    for limit, label in TALLY_ARCHIVED_TIER:
        if value <= limit:
            return label
    return TALLY_ARCHIVED_TIER[-1][1]


_TALLY_ACTIVE_SCORE_WEIGHTS = {'depth': 2, 'level': 1, 'quantity': 7, 'margin': 6}


def tally_active_score(record):
    """Weighted trends score score clamped to 0..100."""
    total = 0
    for key, weight in _TALLY_ACTIVE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_active_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_RULE_MANUAL_NORM_REPLACEMENTS = (('--', '+'), ('_', '-'), ('#', ' no '))


def rule_manual_norm(text):
    """Normalize a free-text trends label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_MANUAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:52]


def tally_manual_format(record):
    """Render one trends row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def trend_after_shift(store, key, qty):
    """What the record would look like after taking qty; the store is not touched."""
    rec = dict(store[key])
    rec["on_hand"] -= qty
    rec["status"] = "empty" if rec["on_hand"] <= 0 else rec["status"]
    return rec
