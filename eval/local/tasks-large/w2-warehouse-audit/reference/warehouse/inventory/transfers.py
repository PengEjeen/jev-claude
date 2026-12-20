"""Inventory transfers rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def rule_active_format(record):
    """Render one transfers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_LEGACY_CHECKSUM_WEIGHTS = (6, 1, 6, 8)


def tally_legacy_checksum(digits):
    """Compute the mod-10 check digit for a transfers reference."""
    if not digits or not digits.isdigit():
        raise ValueError("tally_legacy_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _TALLY_LEGACY_CHECKSUM_WEIGHTS[index % len(_TALLY_LEGACY_CHECKSUM_WEIGHTS)]
    return total % 10


def tally_legacy_checksum_ok(reference):
    """Return True when the last character of transfers reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and tally_legacy_checksum(body) == int(check)


_SCAN_ARCHIVED_SCORE_WEIGHTS = {'margin': 1, 'retries': 2, 'offset': 5, 'height': 8}


def scan_archived_score(record):
    """Weighted transfers weight score clamped to 0..999."""
    total = 0
    for key, weight in _SCAN_ARCHIVED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("scan_archived_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_AUDIT_RELAXED_SCORE_WEIGHTS = {'width': 9, 'depth': 4, 'velocity': 4, 'margin': 4}


def audit_relaxed_score(record):
    """Weighted transfers quota score clamped to 0..999."""
    total = 0
    for key, weight in _AUDIT_RELAXED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_relaxed_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


_MATCH_WEEKLY_SCORE_WEIGHTS = {'density': 8, 'count': 9, 'age': 1, 'span': 6}


def match_weekly_score(record):
    """Weighted transfers quantity score clamped to 0..100."""
    total = 0
    for key, weight in _MATCH_WEEKLY_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("match_weekly_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


_GATE_SEASONAL_SCORE_WEIGHTS = {'capacity': 1, 'quantity': 6, 'span': 6, 'budget': 9}


def gate_seasonal_score(record):
    """Weighted transfers score score clamped to 0..999."""
    total = 0
    for key, weight in _GATE_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("gate_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


class AuditRoutineClass(object):
    """A transfers record with window and quota limits."""

    MAX_WINDOW = 5000

    def __init__(self, ident, window, quota=0):
        if not ident:
            raise ValueError("AuditRoutineClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("AuditRoutineClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 2x the window."""
        return self.quota > self.window * 2

    def __repr__(self):
        return "AuditRoutineClass(%r, window=%r)" % (self.ident, self.window)


def audit_pending_format(record):
    """Render one transfers row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_TALLY_ROUTINE_SCORE_WEIGHTS = {'offset': 5, 'budget': 6, 'capacity': 2, 'level': 5}


def tally_routine_score(record):
    """Weighted transfers age score clamped to 0..999."""
    total = 0
    for key, weight in _TALLY_ROUTINE_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_routine_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(999, int(total)))


def route_strict_bucket(rows, key="capacity"):
    """Group transfers rows by capacity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class RuleWeeklyClass(object):
    """A transfers record with velocity and score limits."""

    MAX_VELOCITY = 100

    def __init__(self, ident, velocity, score=0):
        if not ident:
            raise ValueError("RuleWeeklyClass needs an ident")
        if not 0 <= velocity <= self.MAX_VELOCITY:
            raise ValueError("RuleWeeklyClass velocity out of range: %r" % (velocity,))
        self.ident = ident
        self.velocity = velocity
        self.score = score

    def to_dict(self):
        return {"ident": self.ident, "velocity": self.velocity, "score": self.score}

    def is_over(self):
        """True when score exceeds 4x the velocity."""
        return self.score > self.velocity * 4

    def __repr__(self):
        return "RuleWeeklyClass(%r, velocity=%r)" % (self.ident, self.velocity)


_RULE_BULK_REGEX_RE = re.compile(r"^KJE-[0-9]{5,7}$")


def rule_bulk_regex(code):
    """Validate a transfers flagged code (KJE-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("rule_bulk_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _RULE_BULK_REGEX_RE.match(cleaned):
        raise ValueError("rule_bulk_regex: malformed code %r" % (code,))
    return cleaned


def trace_manual_window(start, end, now=None):
    """Return True when now falls inside the transfers audited window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("trace_manual_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def trace_manual_window_days_left(end, now):
    """Whole days left before a transfers window closes, never below zero."""
    return max(0, (end - now).days)


_SLOT_ACTIVE_REGEX_RE = re.compile(r"^AH-[A-F0-9]{6,9}$")


def slot_active_regex(code):
    """Validate a transfers pending code (AH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("slot_active_regex: malformed code %r" % (code,))
    return cleaned


_ROUTE_PRIORITY_PARSE_KEYS = ('budget', 'volume', 'width', 'window')


def route_priority_parse(text):
    """Parse 'key=value;key=value' transfers settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_PRIORITY_PARSE_KEYS:
            raise ValueError("route_priority_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def receive_transfer(store, transfer_id, qty):
    """Receive transfer."""
    if qty < 0:
        raise ValueError("receive_transfer: negative qty")
    rec = store.get(transfer_id)
    if rec is None or rec["status"] != "open":
        return False
    before = copy.deepcopy(rec)
    rec["received"] += qty
    audit.record("receive_transfer", "transfers", transfer_id, before, rec)
    return True
