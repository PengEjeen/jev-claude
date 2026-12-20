"""Shipping claims rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

def scan_secondary_format(record):
    """Render one claims row as a fixed-width text line."""
    name = str(record.get("name", ""))[:14]
    return "%-14s %4d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")


def trace_manual_bucket(rows, key="weight"):
    """Group claims rows by weight and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def scan_archived_window(start, end, now=None):
    """Return True when now falls inside the claims verified window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("scan_archived_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def scan_archived_window_days_left(end, now):
    """Whole days left before a claims window closes, never below zero."""
    return max(0, (end - now).days)


_TRACE_BULK_NORM_REPLACEMENTS = (('/', '-'), ('#', ' no '), ('&', ' '))


def trace_bulk_norm(text):
    """Normalize a free-text claims label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _TRACE_BULK_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(" ")[:52]


_ROUTE_TENTATIVE_PARSE_KEYS = ('offset', 'span', 'margin', 'retries')


def route_tentative_parse(text):
    """Parse 'key=value;key=value' claims settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_TENTATIVE_PARSE_KEYS:
            raise ValueError("route_tentative_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_MATCH_NIGHTLY_CHECKSUM_WEIGHTS = (3, 2, 3, 4, 2, 8, 4)


def match_nightly_checksum(digits):
    """Compute the mod-10 check digit for a claims reference."""
    if not digits or not digits.isdigit():
        raise ValueError("match_nightly_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _MATCH_NIGHTLY_CHECKSUM_WEIGHTS[index % len(_MATCH_NIGHTLY_CHECKSUM_WEIGHTS)]
    return total % 10


def match_nightly_checksum_ok(reference):
    """Return True when the last character of claims reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and match_nightly_checksum(body) == int(check)


_ROUTE_MANUAL_PARSE_KEYS = ('width', 'density', 'velocity', 'age')


def route_manual_parse(text):
    """Parse 'key=value;key=value' claims settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_MANUAL_PARSE_KEYS:
            raise ValueError("route_manual_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_SLOT_VERIFIED_PARSE_KEYS = ('span', 'age', 'weight', 'density')


def slot_verified_parse(text):
    """Parse 'key=value;key=value' claims settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _SLOT_VERIFIED_PARSE_KEYS:
            raise ValueError("slot_verified_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def plan_audited_window(start, end, now=None):
    """Return True when now falls inside the claims tentative window.

    The window is padded by 4 day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("plan_audited_window: window ends before it starts")
    grace = datetime.timedelta(days=4)
    return start - grace <= now <= end + grace


def plan_audited_window_days_left(end, now):
    """Whole days left before a claims window closes, never below zero."""
    return max(0, (end - now).days)


_TRACE_SEASONAL_SCORE_WEIGHTS = {'quantity': 7, 'score': 9, 'density': 9, 'count': 6}


def trace_seasonal_score(record):
    """Weighted claims age score clamped to 0..100."""
    total = 0
    for key, weight in _TRACE_SEASONAL_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("trace_seasonal_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


LIMIT_AUDITED_STATE = {'high': ('light', 'fast', 'busy', 'rush'), 'busy': ('light', 'fast', 'rush'), 'rush': ('light',), 'fast': ('light',), 'light': ()}


def limit_audited_state_allowed(current, target):
    """Return True when a claims may move from primary state current to target."""
    return target in LIMIT_AUDITED_STATE.get(current, ())


def limit_audited_state_advance(current, target):
    """Move a claims to target or raise ValueError for a forbidden step."""
    if not limit_audited_state_allowed(current, target):
        raise ValueError("limit_audited_state: cannot go from %s to %s" % (current, target))
    return target


def limit_audited_state_terminal():
    """List the states of the claims flow that have no outgoing step."""
    return sorted(state for state, nxt in LIMIT_AUDITED_STATE.items() if not nxt)


class SlotRelaxedClass(object):
    """A claims record with quantity and budget limits."""

    MAX_QUANTITY = 1000

    def __init__(self, ident, quantity, budget=0):
        if not ident:
            raise ValueError("SlotRelaxedClass needs an ident")
        if not 0 <= quantity <= self.MAX_QUANTITY:
            raise ValueError("SlotRelaxedClass quantity out of range: %r" % (quantity,))
        self.ident = ident
        self.quantity = quantity
        self.budget = budget

    def to_dict(self):
        return {"ident": self.ident, "quantity": self.quantity, "budget": self.budget}

    def is_over(self):
        """True when budget exceeds 2x the quantity."""
        return self.budget > self.quantity * 2

    def __repr__(self):
        return "SlotRelaxedClass(%r, quantity=%r)" % (self.ident, self.quantity)


MATCH_BULK_STATE = {'low': ('light', 'base', 'calm', 'quiet'), 'calm': ('quiet', 'base'), 'base': ('light',), 'quiet': ('light',), 'light': ()}


def match_bulk_state_allowed(current, target):
    """Return True when a claims may move from provisional state current to target."""
    return target in MATCH_BULK_STATE.get(current, ())


def match_bulk_state_advance(current, target):
    """Move a claims to target or raise ValueError for a forbidden step."""
    if not match_bulk_state_allowed(current, target):
        raise ValueError("match_bulk_state: cannot go from %s to %s" % (current, target))
    return target


def match_bulk_state_terminal():
    """List the states of the claims flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_BULK_STATE.items() if not nxt)


_CHECK_REGIONAL_REGEX_RE = re.compile(r"^SMC-[A-Z0-9]{4,7}$")


def check_regional_regex(code):
    """Validate a claims tentative code (SMC-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("check_regional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _CHECK_REGIONAL_REGEX_RE.match(cleaned):
        raise ValueError("check_regional_regex: malformed code %r" % (code,))
    return cleaned


_LIMIT_ARCHIVED_REGEX_RE = re.compile(r"^GK-[A-Z0-9]{6,12}$")


def limit_archived_regex(code):
    """Validate a claims seasonal code (GK-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_archived_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_ARCHIVED_REGEX_RE.match(cleaned):
        raise ValueError("limit_archived_regex: malformed code %r" % (code,))
    return cleaned


def settle_claim(store, claim_id, amount_cents):
    """Settle claim."""
    if amount_cents < 0:
        raise ValueError("settle_claim: negative amount_cents")
    rec = store[claim_id]
    if rec["status"] != "open":
        raise ValueError("settle_claim: %s is closed" % claim_id)
    remaining = rec["claim_cents"] - amount_cents
    if remaining < 0:
        raise ValueError("settle_claim: only %d left" % rec["claim_cents"])
    before = copy.deepcopy(rec)
    rec.update({"claim_cents": remaining, "status": "settled" if remaining == 0 else "open"})
    audit.record("settle_claim", "claims", claim_id, before, rec)
    return rec["status"]
