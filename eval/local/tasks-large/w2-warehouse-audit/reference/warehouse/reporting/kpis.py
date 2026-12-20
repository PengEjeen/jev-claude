"""Reporting kpis rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

MATCH_PENDING_TIER = ((111, 'low'), (146, 'high'), (650, 'extra'), (665, 'fast'))


def match_pending_tier(value):
    """Return the standard band for a kpis level.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_pending_tier: negative value %r" % (value,))
    for limit, label in MATCH_PENDING_TIER:
        if value <= limit:
            return label
    return MATCH_PENDING_TIER[-1][1]


def check_priority_format(record):
    """Render one kpis row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %3d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def route_secondary_bucket(rows, key="quantity"):
    """Group kpis rows by quantity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_SLOT_RELAXED_PARSE_KEYS = ('rank', 'volume', 'count', 'window')


def slot_relaxed_parse(text):
    """Parse 'key=value;key=value' kpis settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_RELAXED_PARSE_KEYS:
            raise ValueError("slot_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_CHECK_WEEKLY_NORM_REPLACEMENTS = (('#', '+'), ('--', ' '), ('&', ' no '))


def check_weekly_norm(text):
    """Normalize a free-text kpis label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_WEEKLY_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("-")[:42]


_TRACE_ROUTINE_PARSE_KEYS = ('budget', 'weight', 'width', 'span')


def trace_routine_parse(text):
    """Parse 'key=value;key=value' kpis settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _TRACE_ROUTINE_PARSE_KEYS:
            raise ValueError("trace_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_TRACE_AUDITED_SCORE_WEIGHTS = {'height': 3, 'retries': 2, 'depth': 7, 'limit': 5}


def trace_audited_score(record):
    """Weighted kpis score score clamped to 0..250."""
    total = 0
    for key, weight in _TRACE_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def scan_flagged_bucket(rows, key="ratio"):
    """Group kpis rows by ratio and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_CHECK_WEEKLY_CHECKSUM_WEIGHTS = (5, 8, 1, 4, 3, 3)


def check_weekly_checksum(digits):
    """Compute the mod-9 check digit for a kpis reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_weekly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_WEEKLY_CHECKSUM_WEIGHTS[index % len(_CHECK_WEEKLY_CHECKSUM_WEIGHTS)]
    return total % 9


def check_weekly_checksum_ok(reference):
    """Return True when the last character of kpis reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_weekly_checksum(body) == int(check)


_GATE_MANUAL_REGEX_RE = re.compile(r"^KR-[0-9]{4,10}$")


def gate_manual_regex(code):
    """Validate a kpis active code (KR-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("gate_manual_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _GATE_MANUAL_REGEX_RE.match(cleaned):
        raise ValueError("gate_manual_regex: malformed code %r" % (code,))
    return cleaned


class TallySeasonalClass(object):
    """A kpis record with count and quota limits."""

    MAX_COUNT = 100

    def __init__(self, ident, count, quota=0):
        if not ident:
            raise ValueError("TallySeasonalClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("TallySeasonalClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 4x the count."""
        return self.quota > self.count * 4

    def __repr__(self):
        return "TallySeasonalClass(%r, count=%r)" % (self.ident, self.count)


def tally_secondary_format(record):
    """Render one kpis row as a fixed-width text line."""
    name = str(record.get("name", ""))[:12]
    return "%-12s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def slot_tentative_format(record):
    """Render one kpis row as a fixed-width text line."""
    name = str(record.get("name", ""))[:19]
    return "%-19s %6d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def rule_urgent_window(start, end, now=None):
    """Return True when now falls inside the kpis partial window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_urgent_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def rule_urgent_window_days_left(end, now):
    """Whole days left before a kpis window closes, never below zero."""
    return max(0, (end - now).days)


def audit_priority_bucket(rows, key="retries"):
    """Group kpis rows by retries and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def close_kpi_budget(store, kpi_id, cents):
    """Close kpi budget."""
    if cents < 0:
        raise ValueError("close_kpi_budget: negative cents")
    rec = store[kpi_id]
    if rec["status"] != "open":
        raise ValueError("close_kpi_budget: %s is closed" % kpi_id)
    remaining = rec["budget_cents"] - cents
    if remaining < 0:
        raise ValueError("close_kpi_budget: only %d left" % rec["budget_cents"])
    before = copy.deepcopy(rec)
    rec.update({"budget_cents": remaining, "status": "settled" if remaining == 0 else "open"})
    audit.record("close_kpi_budget", "kpis", kpi_id, before, rec)
    return rec["status"]
