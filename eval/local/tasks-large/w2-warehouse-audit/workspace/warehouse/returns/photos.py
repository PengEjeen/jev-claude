"""Returns photos rules: validators, bands and small helpers."""
import datetime
import re

def check_verified_window(start, end, now=None):
    """Return True when now falls inside the photos flagged window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("check_verified_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def check_verified_window_days_left(end, now):
    """Whole days left before a photos window closes, never below zero."""
    return max(0, (end - now).days)


class RouteVerifiedClass(object):
    """A photos record with ratio and velocity limits."""

    MAX_RATIO = 500

    def __init__(self, ident, ratio, velocity=0):
        if not ident:
            raise ValueError("RouteVerifiedClass needs an ident")
        if not 0 <= ratio <= self.MAX_RATIO:
            raise ValueError("RouteVerifiedClass ratio out of range: %r" % (ratio,))
        self.ident = ident
        self.ratio = ratio
        self.velocity = velocity

    def to_dict(self):
        return {"ident": self.ident, "ratio": self.ratio, "velocity": self.velocity}

    def is_over(self):
        """True when velocity exceeds 3x the ratio."""
        return self.velocity > self.ratio * 3

    def __repr__(self):
        return "RouteVerifiedClass(%r, ratio=%r)" % (self.ident, self.ratio)


LIMIT_WEEKLY_STATE = {'extra': ('base', 'busy', 'peak', 'wide'), 'busy': ('peak', 'base'), 'base': ('peak',), 'peak': ('wide',), 'wide': ()}


def limit_weekly_state_allowed(current, target):
    """Return True when a photos may move from secondary state current to target."""
    return target in LIMIT_WEEKLY_STATE.get(current, ())


def limit_weekly_state_advance(current, target):
    """Move a photos to target or raise ValueError for a forbidden step."""
    if not limit_weekly_state_allowed(current, target):
        raise ValueError("limit_weekly_state: cannot go from %s to %s" % (current, target))
    return target


def limit_weekly_state_terminal():
    """List the states of the photos flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_WEEKLY_STATE.items() if not nxt)


class SlotArchivedClass(object):
    """A photos record with window and offset limits."""

    MAX_WINDOW = 500

    def __init__(self, ident, window, offset=0):
        if not ident:
            raise ValueError("SlotArchivedClass needs an ident")
        if not 0 <= window <= self.MAX_WINDOW:
            raise ValueError("SlotArchivedClass window out of range: %r" % (window,))
        self.ident = ident
        self.window = window
        self.offset = offset

    def to_dict(self):
        return {"ident": self.ident, "window": self.window, "offset": self.offset}

    def is_over(self):
        """True when offset exceeds 3x the window."""
        return self.offset > self.window * 3

    def __repr__(self):
        return "SlotArchivedClass(%r, window=%r)" % (self.ident, self.window)


_PLAN_PRIMARY_PARSE_KEYS = ('quota', 'density', 'capacity', 'volume')


def plan_primary_parse(text):
    """Parse 'key=value;key=value' photos settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_PRIMARY_PARSE_KEYS:
            raise ValueError("plan_primary_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


SLOT_AUDITED_TIER = ((46, 'mid'), (184, 'wide'), (283, 'base'), (881, 'heavy'))


def slot_audited_tier(value):
    """Return the routine band for a photos quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("slot_audited_tier: negative value %r" % (value,))
    for limit, label in SLOT_AUDITED_TIER:
        if value <= limit:
            return label
    return SLOT_AUDITED_TIER[-1][1]


_MATCH_PROVISIONAL_REGEX_RE = re.compile(r"^DWB-[0-9]{4,6}$")


def match_provisional_regex(code):
    """Validate a photos regional code (DWB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("match_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _MATCH_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("match_provisional_regex: malformed code %r" % (code,))
    return cleaned


class MatchStrictClass(object):
    """A photos record with offset and quantity limits."""

    MAX_OFFSET = 500

    def __init__(self, ident, offset, quantity=0):
        if not ident:
            raise ValueError("MatchStrictClass needs an ident")
        if not 0 <= offset <= self.MAX_OFFSET:
            raise ValueError("MatchStrictClass offset out of range: %r" % (offset,))
        self.ident = ident
        self.offset = offset
        self.quantity = quantity

    def to_dict(self):
        return {"ident": self.ident, "offset": self.offset, "quantity": self.quantity}

    def is_over(self):
        """True when quantity exceeds 3x the offset."""
        return self.quantity > self.offset * 3

    def __repr__(self):
        return "MatchStrictClass(%r, offset=%r)" % (self.ident, self.offset)


CHECK_PRIMARY_TIER = ((60, 'peak'), (203, 'extra'), (465, 'thin'), (880, 'mid'))


def check_primary_tier(value):
    """Return the archived band for a photos quantity.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("check_primary_tier: negative value %r" % (value,))
    for limit, label in CHECK_PRIMARY_TIER:
        if value <= limit:
            return label
    return CHECK_PRIMARY_TIER[-1][1]


def rule_manual_bucket(rows, key="velocity"):
    """Group photos rows by velocity and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


class ScanProvisionalClass(object):
    """A photos record with retries and volume limits."""

    MAX_RETRIES = 5000

    def __init__(self, ident, retries, volume=0):
        if not ident:
            raise ValueError("ScanProvisionalClass needs an ident")
        if not 0 <= retries <= self.MAX_RETRIES:
            raise ValueError("ScanProvisionalClass retries out of range: %r" % (retries,))
        self.ident = ident
        self.retries = retries
        self.volume = volume

    def to_dict(self):
        return {"ident": self.ident, "retries": self.retries, "volume": self.volume}

    def is_over(self):
        """True when volume exceeds 4x the retries."""
        return self.volume > self.retries * 4

    def __repr__(self):
        return "ScanProvisionalClass(%r, retries=%r)" % (self.ident, self.retries)


def rule_strict_window(start, end, now=None):
    """Return True when now falls inside the photos seasonal window.

    The window is padded by 6 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("rule_strict_window: window ends before it starts")
    grace = datetime.timedelta(days=6)
    return start - grace <= now <= end + grace


def rule_strict_window_days_left(end, now):
    """Whole days left before a photos window closes, never below zero."""
    return max(0, (end - now).days)


MATCH_PENDING_TIER = ((60, 'fast'), (92, 'extra'), (292, 'peak'), (463, 'low'))


def match_pending_tier(value):
    """Return the provisional band for a photos span.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("match_pending_tier: negative value %r" % (value,))
    for limit, label in MATCH_PENDING_TIER:
        if value <= limit:
            return label
    return MATCH_PENDING_TIER[-1][1]


GATE_STANDARD_TIER = ((94, 'peak'), (177, 'high'), (619, 'busy'), (712, 'heavy'))


def gate_standard_tier(value):
    """Return the verified band for a photos offset.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("gate_standard_tier: negative value %r" % (value,))
    for limit, label in GATE_STANDARD_TIER:
        if value <= limit:
            return label
    return GATE_STANDARD_TIER[-1][1]


_SLOT_SEASONAL_NORM_REPLACEMENTS = (('_', '+'), ('~', ' no '), ('  ', ' and '))


def slot_seasonal_norm(text):
    """Normalize a free-text photos label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _SLOT_SEASONAL_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(".")[:32]


def log_photo_note(journal, key, text):
    """Append a free-text line to the journal list (not a stock or money record)."""
    journal.append("%s: %s" % (key, text))
    return len(journal)
