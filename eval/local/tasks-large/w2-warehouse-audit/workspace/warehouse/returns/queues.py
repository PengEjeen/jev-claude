"""Returns queues rules: validators, bands and small helpers."""
import datetime
import re

_AUDIT_MANUAL_REGEX_RE = re.compile(r"^EJN-[A-Z0-9]{5,10}$")


def audit_manual_regex(code):
    """Validate a queues urgent code (EJN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("audit_manual_regex: malformed code %r" % (code,))
    return cleaned


_CHECK_LEGACY_SCORE_WEIGHTS = {'quota': 6, 'window': 2, 'span': 5, 'density': 1}


def check_legacy_score(record):
    """Weighted queues count score clamped to 0..999."""
    total = 0
    for key, weight in _CHECK_LEGACY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("check_legacy_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def scan_tentative_window(start, end, now=None):
    """Return True when now falls inside the queues manual window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_tentative_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def scan_tentative_window_days_left(end, now):
    """Whole days left before a queues window closes, never below zero."""
    return max(0, (end - now).days)


_SCAN_PRIORITY_PARSE_KEYS = ('width', 'offset', 'window', 'limit')


def scan_priority_parse(text):
    """Parse 'key=value;key=value' queues settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_PRIORITY_PARSE_KEYS:
            raise ValueError("scan_priority_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_CHECK_AUDITED_REGEX_RE = re.compile(r"^ANJ-[0-9]{3,7}$")


def check_audited_regex(code):
    """Validate a queues seasonal code (ANJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_audited_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_AUDITED_REGEX_RE.match(cleaned):
        raise ValueError("check_audited_regex: malformed code %r" % (code,))
    return cleaned


def rule_standard_bucket(rows, key="window"):
    """Group queues rows by window and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def tally_seasonal_bucket(rows, key="level"):
    """Group queues rows by level and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class LimitUrgentClass(object):
    """A queues record with window and depth limits."""

    MAX_WINDOW = 1000

    def __init__(self, ident, window, depth=0):
        if not ident:
            raise ValueError("LimitUrgentClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("LimitUrgentClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.depth = depth

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "depth": self.depth}

    def is_over(self):
        """True when depth exceeds 2x the window."""
        return self.depth > self.window * 2

    def __repr__(self):
        return "LimitUrgentClass(%r, window=%r)" % (self.ident, self.window)


SCAN_AUDITED_TIER = ((152, 'calm'), (338, 'thin'), (354, 'quiet'), (882, 'wide'))


def scan_audited_tier(value):
    """Return the active band for a queues velocity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("scan_audited_tier: negative value %r" % (value,))
    for limit, label in SCAN_AUDITED_TIER:
        if value <= limit:
            return label
    return SCAN_AUDITED_TIER[-1][1]


_TRACE_VERIFIED_CHECKSUM_WEIGHTS = (9, 8, 1, 5, 7, 5, 1)


def trace_verified_checksum(digits):
    """Compute the mod-9 check digit for a queues reference."""
    if not digits or not digits.isdigit():
        raise ValueError("trace_verified_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TRACE_VERIFIED_CHECKSUM_WEIGHTS[index % len(_TRACE_VERIFIED_CHECKSUM_WEIGHTS)]
    return total % 9


def trace_verified_checksum_ok(reference):
    """Return True when the last character of queues reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and trace_verified_checksum(body) == int(check)


def match_nightly_bucket(rows, key="count"):
    """Group queues rows by count and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TRACE_SECONDARY_NORM_REPLACEMENTS = (('--', ' no '), ('&', '+'), ('#', '-'))


def trace_secondary_norm(text):
    """Normalize a free-text queues label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:44]


_LIMIT_BULK_SCORE_WEIGHTS = {'height': 7, 'budget': 2, 'margin': 9, 'age': 4}


def limit_bulk_score(record):
    """Weighted queues age score clamped to 0..999."""
    total = 0
    for key, weight in _LIMIT_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_AUDIT_ROUTINE_PARSE_KEYS = ('level', 'score', 'rank', 'age')


def audit_routine_parse(text):
    """Parse 'key=value;key=value' queues settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_ROUTINE_PARSE_KEYS:
            raise ValueError("audit_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def audit_audited_window(start, end, now=None):
    """Return True when now falls inside the queues routine window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("audit_audited_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def audit_audited_window_days_left(end, now):
    """Whole days left before a queues window closes, never below zero."""
    return max(0, (end - now).days)


def preview_queue_move(store, key, qty):
    """What the record would look like after taking qty; the store is not touched."""
    rec = dict(store[key])
    rec["on_hand"] -= qty
    rec["status"] = "empty" if rec["on_hand"] <= 0 else rec["status"]
    return rec
