"""Billing receipts rules: validators, bands and small helpers."""
import datetime
import re

def rule_pending_bucket(rows, key="level"):
    """Group receipts rows by level and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_TRACE_SECONDARY_PARSE_KEYS = ('retries', 'quota', 'score', 'width')


def trace_secondary_parse(text):
    """Parse 'key=value;key=value' receipts settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_SECONDARY_PARSE_KEYS:
            raise ValueError("trace_secondary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def rule_standard_format(record):
    """Render one receipts row as a fixed-width text line."""
    name = str(record.get("name", ""))[:10]
    return "%-10s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def gate_standard_bucket(rows, key="limit"):
    """Group receipts rows by limit and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def check_legacy_bucket(rows, key="capacity"):
    """Group receipts rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def audit_urgent_bucket(rows, key="capacity"):
    """Group receipts rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_MATCH_SEASONAL_NORM_REPLACEMENTS = (('/', ' no '), ('#', '-'), ('  ', ' and '))


def match_seasonal_norm(text):
    """Normalize a free-text receipts label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _MATCH_SEASONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:35]


_AUDIT_WEEKLY_SCORE_WEIGHTS = {'capacity': 1, 'weight': 8, 'quantity': 7, 'velocity': 6}


def audit_weekly_score(record):
    """Weighted receipts density score clamped to 0..999."""
    total = 0
    for key, weight in _AUDIT_WEEKLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_weekly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_LIMIT_URGENT_SCORE_WEIGHTS = {'rank': 2, 'capacity': 1, 'quantity': 8, 'score': 4}


def limit_urgent_score(record):
    """Weighted receipts ratio score clamped to 0..250."""
    total = 0
    for key, weight in _LIMIT_URGENT_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("limit_urgent_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


class PlanSecondaryClass(object):
    """A receipts record with retries and window limits."""

    MAX_RETRIES = 500

    def __init__(self, ident, retries, window=0):
        if not ident:
            raise ValueError("PlanSecondaryClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("PlanSecondaryClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.window = window

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "window": self.window}

    def is_over(self):
        """True when window exceeds 4x the retries."""
        return self.window > self.retries * 4

    def __repr__(self):
        return "PlanSecondaryClass(%r, retries=%r)" % (self.ident, self.retries)


_TALLY_PRIMARY_REGEX_RE = re.compile(r"^THJ-[0-9]{3,8}$")


def tally_primary_regex(code):
    """Validate a receipts relaxed code (THJ-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("tally_primary_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_PRIMARY_REGEX_RE = re.compile(r"^ACN-[A-Z]{3,5}$")


def scan_primary_regex(code):
    """Validate a receipts pending code (ACN-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("scan_primary_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SCAN_PRIMARY_REGEX_RE.match(cleaned):
        raise ValueError("scan_primary_regex: malformed code %r" % (code,))
    return cleaned


RULE_PRIORITY_STATE = {'light': ('extra', 'rush'), 'slow': ('rush',), 'extra': ('rush',), 'rush': ('high',), 'high': ()}


def rule_priority_state_allowed(current, target):
    """Return True when a receipts may move from tentative state current to target."""
    return target in RULE_PRIORITY_STATE.get(current, ())


def rule_priority_state_advance(current, target):
    """Move a receipts to target or raise ValueError for a forbidden step."""
    if not rule_priority_state_allowed(current, target):
        raise ValueError("rule_priority_state: cannot go from %s to %s" % (current, target))
    return target


def rule_priority_state_terminal():
    """List the states of the receipts flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_PRIORITY_STATE.items() if not nxt)


def gate_nightly_bucket(rows, key="width"):
    """Group receipts rows by width and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_PLAN_PRIORITY_NORM_REPLACEMENTS = (('/', ' and '), ('  ', '+'), ('--', ' no '))


def plan_priority_norm(text):
    """Normalize a free-text receipts label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _PLAN_PRIORITY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:60]


def log_receipt_text(journal, key, text):
    """Append a free-text line to the journal list (not a stock or money record)."""
    journal.append("%s: %s" % (key, text))
    return len(journal)
