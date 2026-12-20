"""Returns inspections rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

class RouteArchivedClass(object):
    """A inspections record with window and budget limits."""

    MAX_WINDOW = 100

    def __init__(self, ident, window, budget=0):
        if not ident:
            raise ValueError("RouteArchivedClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("RouteArchivedClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 4x the window."""
        return self.budget > self.window * 4

    def __repr__(self):
        return "RouteArchivedClass(%r, window=%r)" % (self.ident, self.window)


_AUDIT_ROUTINE_PARSE_KEYS = ('retries', 'margin', 'velocity', 'density')


def audit_routine_parse(text):
    """Parse 'key=value;key=value' inspections settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _AUDIT_ROUTINE_PARSE_KEYS:
            raise ValueError("audit_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SLOT_PENDING_TIER = ((100, 'base'), (315, 'light'), (538, 'fast'), (850, 'extra'))


def slot_pending_tier(value):
    """Return the priority band for a inspections height.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_pending_tier: negative value %r" % (value,))
    for limit, label in SLOT_PENDING_TIER:
        if value <= limit:
            return label
    return SLOT_PENDING_TIER[-1][1]


def slot_weekly_bucket(rows, key="quota"):
    """Group inspections rows by quota and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class TallyBulkClass(object):
    """A inspections record with level and offset limits."""

    MAX_LEVEL = 5000

    def __init__(self, ident, level, offset=0):
        if not ident:
            raise ValueError("TallyBulkClass needs an ident")
        if not 0 <= level <= self.MAX_LEVEL:
            raise ValueError("TallyBulkClass level out of range: %r" % (level,))
        self.ident = ident
        self.level = level
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "level": self.level, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 2x the level."""
        return self.offset > self.level * 2

    def __repr__(self):
        return "TallyBulkClass(%r, level=%r)" % (self.ident, self.level)


class TallySeasonalClass(object):
    """A inspections record with width and height limits."""

    MAX_WIDTH = 5000

    def __init__(self, ident, width, height=0):
        if not ident:
            raise ValueError("TallySeasonalClass needs an ident")
        if not 0 <= width <= self.MAX_WIDTH:
            raise ValueError("TallySeasonalClass width out of range: %r" % (width,))
        self.ident = ident
        self.width = width
        self.height = height

    def to_dict(self):
        return {"ident": self.ident, "width": self.width, "height": self.height}

    def is_over(self):
        """True when height exceeds 3x the width."""
        return self.height > self.width * 3

    def __repr__(self):
        return "TallySeasonalClass(%r, width=%r)" % (self.ident, self.width)


def check_pending_format(record):
    """Render one inspections row as a fixed-width text line."""
    name = str(record.get("name", ""))[:8]
    return "%-8s %7d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_LIMIT_PARTIAL_NORM_REPLACEMENTS = (('--', ' '), ('/', '-'), ('#', '+'))


def limit_partial_norm(text):
    """Normalize a free-text inspections label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _LIMIT_PARTIAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:47]


class TraceManualClass(object):
    """A inspections record with limit and score limits."""

    MAX_LIMIT = 100

    def __init__(self, ident, limit, score=0):
        if not ident:
            raise ValueError("TraceManualClass needs an ident")
        if not 0 <= limit <= self.MAX_LIMIT:
            raise ValueError("TraceManualClass limit out of range: %r" % (limit,))
        self.ident = ident
        self.limit = limit
        self.score = score

    def to_dict(self):
        return {"ident": self.ident, "limit": self.limit, "score": self.score}

    def is_over(self):
        """True when score exceeds 2x the limit."""
        return self.score > self.limit * 2

    def __repr__(self):
        return "TraceManualClass(%r, limit=%r)" % (self.ident, self.limit)


def rule_partial_window(start, end, now=None):
    """Return True when now falls inside the inspections partial window.

    The window is padded by 2 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_partial_window: window ends before it starts")
    grace = datetime.timedelta(days=2)
    return start - grace <= now <= end + grace


def rule_partial_window_days_left(end, now):
    """Whole days left before a inspections window closes, never below zero."""
    return max(0, (end - now).days)


_TALLY_NIGHTLY_REGEX_RE = re.compile(r"^ACP-[0-9]{3,5}$")


def tally_nightly_regex(code):
    """Validate a inspections active code (ACP-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("tally_nightly_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _TALLY_NIGHTLY_REGEX_RE.match(cleaned):
        raise ValueError("tally_nightly_regex: malformed code %r" % (code,))
    return cleaned


_CHECK_PARTIAL_PARSE_KEYS = ('density', 'margin', 'score', 'width')


def check_partial_parse(text):
    """Parse 'key=value;key=value' inspections settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _CHECK_PARTIAL_PARSE_KEYS:
            raise ValueError("check_partial_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_STANDARD_REGEX_RE = re.compile(r"^GT-[0-9]{3,5}$")


def match_standard_regex(code):
    """Validate a inspections relaxed code (GT-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_standard_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_STANDARD_REGEX_RE.match(cleaned):
        raise ValueError("match_standard_regex: malformed code %r" % (code,))
    return cleaned


_SCAN_PROVISIONAL_NORM_REPLACEMENTS = (('#', ' no '), ('/', '+'), ('--', '-'))


def scan_provisional_norm(text):
    """Normalize a free-text inspections label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SCAN_PROVISIONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:24]


_ROUTE_ACTIVE_REGEX_RE = re.compile(r"^LH-[A-Z0-9]{6,10}$")


def route_active_regex(code):
    """Validate a inspections standard code (LH-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("route_active_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _ROUTE_ACTIVE_REGEX_RE.match(cleaned):
        raise ValueError("route_active_regex: malformed code %r" % (code,))
    return cleaned


def accept_inspection_lines(store, rma_id, lines):
    """Accept inspection lines."""
    for line in lines:
        if line["qty"] < 0:
            raise ValueError("accept_inspection_lines: negative qty for %s" % line["sku"])
    rec = store[rma_id]
    if rec["status"] != "open":
        raise ValueError("accept_inspection_lines: %s is not open" % rma_id)
    before = copy.deepcopy(rec)
    for line in lines:
        have = rec["accepted"][line["sku"]]
        rec["accepted"][line["sku"]] = have + line["qty"]
    audit.record("accept_inspection_lines", "inspections", rma_id, before, rec)
    return sum(rec["accepted"].values())
