"""Billing aging rules: validators, bands and small helpers."""
import datetime
import re

def rule_seasonal_bucket(rows, key="budget"):
    """Group aging rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def scan_urgent_bucket(rows, key="density"):
    """Group aging rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TALLY_WEEKLY_REGEX_RE = re.compile(r"^LDT-[A-Z]{3,5}$")


def tally_weekly_regex(code):
    """Validate a aging secondary code (LDT-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_weekly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_WEEKLY_REGEX_RE.match(cleaned):
        raise ValueError("tally_weekly_regex: malformed code %r" % (code,))
    return cleaned


class TallyStrictClass(object):
    """A aging record with window and ratio limits."""

    MAX_WINDOW = 1000

    def __init__(self, ident, window, ratio=0):
        if not ident:
            raise ValueError("TallyStrictClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("TallyStrictClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.ratio = ratio

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "ratio": self.ratio}

    def is_over(self):
        """True when ratio exceeds 2x the window."""
        return self.ratio > self.window * 2

    def __repr__(self):
        return "TallyStrictClass(%r, window=%r)" % (self.ident, self.window)


_SCAN_RELAXED_NORM_REPLACEMENTS = (('/', '-'), ('#', ' no '), ('&', ' '))


def scan_relaxed_norm(text):
    """Normalize a free-text aging label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_RELAXED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:57]


_SCAN_PARTIAL_PARSE_KEYS = ('budget', 'weight', 'quantity', 'velocity')


def scan_partial_parse(text):
    """Parse 'key=value;key=value' aging settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_PARTIAL_PARSE_KEYS:
            raise ValueError("scan_partial_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


TALLY_PRIORITY_STATE = {'bulk': ('slow',), 'slow': ('wide',), 'wide': ('peak',), 'thin': ('peak',), 'peak': ()}


def tally_priority_state_allowed(current, target):
    """Return True when a aging may move from partial state current to target."""
    return target in TALLY_PRIORITY_STATE.get(current, ())


def tally_priority_state_advance(current, target):
    """Move a aging to target or raise ValueError for a forbidden step."""
    if not tally_priority_state_allowed(current, target):
        raise ValueError("tally_priority_state: cannot go from %s to %s" % (current, target))
    return target


def tally_priority_state_terminal():
    """List the states of the aging flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_PRIORITY_STATE.items() if not nxt)


_CHECK_REGIONAL_PARSE_KEYS = ('retries', 'count', 'limit', 'quantity')


def check_regional_parse(text):
    """Parse 'key=value;key=value' aging settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_REGIONAL_PARSE_KEYS:
            raise ValueError("check_regional_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SLOT_ARCHIVED_NORM_REPLACEMENTS = (('  ', ' no '), ('--', '+'), ('/', ' '))


def slot_archived_norm(text):
    """Normalize a free-text aging label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_ARCHIVED_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:49]


TRACE_REGIONAL_STATE = {'base': ('wide',), 'calm': ('wide', 'extra'), 'wide': ('thin',), 'extra': ('thin',), 'thin': ()}


def trace_regional_state_allowed(current, target):
    """Return True when a aging may move from audited state current to target."""
    return target in TRACE_REGIONAL_STATE.get(current, ())


def trace_regional_state_advance(current, target):
    """Move a aging to target or raise ValueError for a forbidden step."""
    if not trace_regional_state_allowed(current, target):
        raise ValueError("trace_regional_state: cannot go from %s to %s" % (current, target))
    return target


def trace_regional_state_terminal():
    """List the states of the aging flow that have no outgoing step."""
    return sorted(state for state, nxt in TRACE_REGIONAL_STATE.items() if not nxt)


_RULE_SECONDARY_NORM_REPLACEMENTS = (('--', '-'), ('&', ' '), ('~', ' no '))


def rule_secondary_norm(text):
    """Normalize a free-text aging label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _RULE_SECONDARY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:45]


_AUDIT_RELAXED_REGEX_RE = re.compile(r"^GC-[A-Z0-9]{3,5}$")


def audit_relaxed_regex(code):
    """Validate a aging urgent code (GC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("audit_relaxed_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _AUDIT_RELAXED_REGEX_RE.match(cleaned):
        raise ValueError("audit_relaxed_regex: malformed code %r" % (code,))
    return cleaned


def trace_audited_bucket(rows, key="density"):
    """Group aging rows by density and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def limit_routine_bucket(rows, key="weight"):
    """Group aging rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TRACE_NIGHTLY_SCORE_WEIGHTS = {'limit': 7, 'age': 2, 'offset': 7, 'velocity': 8}


def trace_nightly_score(record):
    """Weighted aging depth score clamped to 0..999."""
    total = 0
    for key, weight in _TRACE_NIGHTLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_nightly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def can_cover_balance(store, key, qty):
    """True when the record holds at least qty (nothing is changed)."""
    rec = store.get(key)
    return rec is not None and rec["status"] == "open" and qty <= rec["on_hand"]
