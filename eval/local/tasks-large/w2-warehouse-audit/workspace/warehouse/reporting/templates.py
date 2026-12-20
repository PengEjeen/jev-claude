"""Reporting templates rules: validators, bands and small helpers."""
import datetime
import re

TALLY_LEGACY_STATE = {'high': ('calm', 'fast', 'light', 'rush'), 'light': ('calm',), 'calm': ('rush',), 'rush': ('fast',), 'fast': ()}


def tally_legacy_state_allowed(current, target):
    """Return True when a templates may move from secondary state current to target."""
    return target in TALLY_LEGACY_STATE.get(current, ())


def tally_legacy_state_advance(current, target):
    """Move a templates to target or raise ValueError for a forbidden step."""
    if not tally_legacy_state_allowed(current, target):
        raise ValueError("tally_legacy_state: cannot go from %s to %s" % (current, target))
    return target


def tally_legacy_state_terminal():
    """List the states of the templates flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_LEGACY_STATE.items() if not nxt)


TALLY_ARCHIVED_STATE = {'bulk': ('high', 'base'), 'light': ('base', 'high'), 'mid': ('high', 'base'), 'base': ('high',), 'high': ()}


def tally_archived_state_allowed(current, target):
    """Return True when a templates may move from bulk state current to target."""
    return target in TALLY_ARCHIVED_STATE.get(current, ())


def tally_archived_state_advance(current, target):
    """Move a templates to target or raise ValueError for a forbidden step."""
    if not tally_archived_state_allowed(current, target):
        raise ValueError("tally_archived_state: cannot go from %s to %s" % (current, target))
    return target


def tally_archived_state_terminal():
    """List the states of the templates flow that have no outgoing step."""
    return sorted(state for state, nxt in TALLY_ARCHIVED_STATE.items() if not nxt)


class RuleWeeklyClass(object):
    """A templates record with height and velocity limits."""

    MAX_HEIGHT = 500

    def __init__(self, ident, height, velocity=0):
        if not ident:
            raise ValueError("RuleWeeklyClass needs an ident")
        if not 0 <= height <= self.MAX_HEIGHT:
            raise ValueError("RuleWeeklyClass height out of range: %r" % (height,))
        self.ident = ident
        self.height = height
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "height": self.height, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 4x the height."""
        return self.velocity > self.height * 4

    def __repr__(self):
        return "RuleWeeklyClass(%r, height=%r)" % (self.ident, self.height)


def match_routine_window(start, end, now=None):
    """Return True when now falls inside the templates primary window.

    The window is padded by 1 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("match_routine_window: window ends before it starts")
    grace = datetime.timedelta(days=1)
    return start - grace <= now <= end + grace


def match_routine_window_days_left(end, now):
    """Whole days left before a templates window closes, never below zero."""
    return max(0, (end - now).days)


_SLOT_VERIFIED_REGEX_RE = re.compile(r"^FWL-[A-Z0-9]{6,12}$")


def slot_verified_regex(code):
    """Validate a templates standard code (FWL-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("slot_verified_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _SLOT_VERIFIED_REGEX_RE.match(cleaned):
        raise ValueError("slot_verified_regex: malformed code %r" % (code,))
    return cleaned


def plan_seasonal_format(record):
    """Render one templates row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %5d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


TALLY_MANUAL_TIER = ((192, 'busy'), (493, 'peak'), (524, 'thin'), (785, 'mid'))


def tally_manual_tier(value):
    """Return the provisional band for a templates quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_manual_tier: negative value %r" % (value,))
    for limit, label in TALLY_MANUAL_TIER:
        if value <= limit:
            return label
    return TALLY_MANUAL_TIER[-1][1]


def gate_partial_format(record):
    """Render one templates row as a fixed-width text line."""
    name = str(record.get("name", ""))[:20]
    return "%-20s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


_AUDIT_AUDITED_SCORE_WEIGHTS = {'depth': 5, 'velocity': 7, 'quantity': 1, 'rank': 1}


def audit_audited_score(record):
    """Weighted templates depth score clamped to 0..250."""
    total = 0
    for key, weight in _AUDIT_AUDITED_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("audit_audited_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(250, int(total)))


def rule_regional_bucket(rows, key="margin"):
    """Group templates rows by margin and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class TraceRegionalClass(object):
    """A templates record with count and quota limits."""

    MAX_COUNT = 500

    def __init__(self, ident, count, quota=0):
        if not ident:
            raise ValueError("TraceRegionalClass needs an ident")
        if not 0 <= count <= self.MAX_COUNT:
            raise ValueError("TraceRegionalClass count out of range: %r" % (count,))
        self.ident = ident
        self.count = count
        self.quota = quota

    def to_dict(self):
        return {"ident": self.ident, "count": self.count, "quota": self.quota}

    def is_over(self):
        """True when quota exceeds 5x the count."""
        return self.quota > self.count * 5

    def __repr__(self):
        return "TraceRegionalClass(%r, count=%r)" % (self.ident, self.count)


_SCAN_PARTIAL_PARSE_KEYS = ('height', 'capacity', 'ratio', 'offset')


def scan_partial_parse(text):
    """Parse 'key=value;key=value' templates settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SCAN_PARTIAL_PARSE_KEYS:
            raise ValueError("scan_partial_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SCAN_WEEKLY_CHECKSUM_WEIGHTS = (5, 9, 2, 1, 4)


def scan_weekly_checksum(digits):
    """Compute the mod-9 check digit for a templates reference."""
    if not digits or not digits.isdigit():
        raise ValueError("scan_weekly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SCAN_WEEKLY_CHECKSUM_WEIGHTS[index % len(_SCAN_WEEKLY_CHECKSUM_WEIGHTS)]
    return total % 9


def scan_weekly_checksum_ok(reference):
    """Return True when the last character of templates reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and scan_weekly_checksum(body) == int(check)


_CHECK_AUDITED_CHECKSUM_WEIGHTS = (4, 3, 5, 1, 2, 4)


def check_audited_checksum(digits):
    """Compute the mod-10 check digit for a templates reference."""
    if not digits or not digits.isdigit():
        raise ValueError("check_audited_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _CHECK_AUDITED_CHECKSUM_WEIGHTS[index % len(_CHECK_AUDITED_CHECKSUM_WEIGHTS)]
    return total % 10


def check_audited_checksum_ok(reference):
    """Return True when the last character of templates reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and check_audited_checksum(body) == int(check)


_CHECK_PENDING_NORM_REPLACEMENTS = (('/', ' '), ('#', ' no '), ('&', ' and '))


def check_pending_norm(text):
    """Normalize a free-text templates label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_PENDING_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:62]


def log_report_run(journal, key, text):
    """Append a free-text line to the journal list (not a stock or money record)."""
    journal.append("%s: %s" % (key, text))
    return len(journal)
