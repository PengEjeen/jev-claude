"""Reporting pagination rules: validators, bands and small helpers."""
import datetime
import re

_SCAN_SECONDARY_NORM_REPLACEMENTS = (('--', ' and '), ('_', '+'), ('/', ' '))


def scan_secondary_norm(text):
    """Normalize a free-text pagination label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:58]


def scan_seasonal_bucket(rows, key="volume"):
    """Group pagination rows by volume and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TALLY_ROUTINE_NORM_REPLACEMENTS = (('  ', '-'), ('&', ' no '), ('_', ' and '))


def tally_routine_norm(text):
    """Normalize a free-text pagination label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TALLY_ROUTINE_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:49]


AUDIT_URGENT_STATE = {'fast': ('wide',), 'slow': ('high',), 'wide': ('low',), 'high': ('low',), 'low': ()}


def audit_urgent_state_allowed(current, target):
    """Return True when a pagination may move from regional state current to target."""
    return target in AUDIT_URGENT_STATE.get(current, ())


def audit_urgent_state_advance(current, target):
    """Move a pagination to target or raise ValueError for a forbidden step."""
    if not audit_urgent_state_allowed(current, target):
        raise ValueError("audit_urgent_state: cannot go from %s to %s" % (current, target))
    return target


def audit_urgent_state_terminal():
    """List the states of the pagination flow that have no outgoing step."""
    return sorted(state for state, nxt in AUDIT_URGENT_STATE.items() if not nxt)


_AUDIT_BULK_REGEX_RE = re.compile(r"^KF-[A-Z]{5,7}$")


def audit_bulk_regex(code):
    """Validate a pagination manual code (KF-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_BULK_REGEX_RE.match(cleaned):
        raise ValueError("audit_bulk_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_LEGACY_CHECKSUM_WEIGHTS = (5, 9, 4, 5, 7)


def match_legacy_checksum(digits):
    """Compute the mod-7 check digit for a pagination reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_LEGACY_CHECKSUM_WEIGHTS[index % len(_MATCH_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 7


def match_legacy_checksum_ok(reference):
    """Return True when the last character of pagination reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_legacy_checksum(body) == int(check)


_GATE_STRICT_CHECKSUM_WEIGHTS = (1, 7, 2, 5, 6, 1, 9)


def gate_strict_checksum(digits):
    """Compute the mod-7 check digit for a pagination reference."""
    if not digits or not digits.isdigit():
        raise ValueError("gate_strict_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _GATE_STRICT_CHECKSUM_WEIGHTS[index % len(_GATE_STRICT_CHECKSUM_WEIGHTS)]
    return total % 7


def gate_strict_checksum_ok(reference):
    """Return True when the last character of pagination reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and gate_strict_checksum(body) == int(check)


def rule_bulk_bucket(rows, key="offset"):
    """Group pagination rows by offset and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


TALLY_FLAGGED_TIER = ((49, 'wide'), (185, 'rush'), (329, 'peak'), (421, 'quiet'))


def tally_flagged_tier(value):
    """Return the secondary band for a pagination count.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_flagged_tier: negative value %r" % (value,))
    for limit, label in TALLY_FLAGGED_TIER:
        if value <= limit:
            return label
    return TALLY_FLAGGED_TIER[-1][1]


CHECK_AUDITED_TIER = ((339, 'mid'), (383, 'peak'), (679, 'rush'), (762, 'low'))


def check_audited_tier(value):
    """Return the primary band for a pagination window.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_audited_tier: negative value %r" % (value,))
    for limit, label in CHECK_AUDITED_TIER:
        if value <= limit:
            return label
    return CHECK_AUDITED_TIER[-1][1]


_SLOT_PRIORITY_REGEX_RE = re.compile(r"^APL-[A-Z]{4,8}$")


def slot_priority_regex(code):
    """Validate a pagination bulk code (APL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_priority_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_PRIORITY_REGEX_RE.match(cleaned):
        raise ValueError("slot_priority_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_STRICT_REGEX_RE = re.compile(r"^MJ-[A-F0-9]{3,5}$")


def match_strict_regex(code):
    """Validate a pagination active code (MJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_strict_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_STRICT_REGEX_RE.match(cleaned):
        raise ValueError("match_strict_regex: malformed code %r" % (code,))
    return cleaned


_MATCH_RELAXED_PARSE_KEYS = ('window', 'offset', 'limit', 'level')


def match_relaxed_parse(text):
    """Parse 'key=value;key=value' pagination settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _MATCH_RELAXED_PARSE_KEYS:
            raise ValueError("match_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


class TraceNightlyClass(object):
    """A pagination record with count and span limits."""

    MAX_COUNT = 1000

    def __init__(self, ident, count, span=0):
        if not ident:
            raise ValueError("TraceNightlyClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("TraceNightlyClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.span = span

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "span": self.span}

    def is_over(self):
        """True when span exceeds 2x the count."""
        return self.span > self.count * 2

    def __repr__(self):
        return "TraceNightlyClass(%r, count=%r)" % (self.ident, self.count)


_GATE_ROUTINE_SCORE_WEIGHTS = {'weight': 4, 'velocity': 2, 'limit': 3, 'offset': 4}


def gate_routine_score(record):
    """Weighted pagination age score clamped to 0..100."""
    total = 0
    for key, weight in _GATE_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))
