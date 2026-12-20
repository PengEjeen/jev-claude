"""Returns credits rules: validators, bands and small helpers."""
import copy
import datetime
import re

from warehouse.core import audit

_SLOT_TENTATIVE_CHECKSUM_WEIGHTS = (2, 1, 3, 6, 6, 8, 7)


def slot_tentative_checksum(digits):
    """Compute the mod-10 check digit for a credits reference."""
    if not digits or not digits.isdigit():
        raise ValueError("slot_tentative_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _SLOT_TENTATIVE_CHECKSUM_WEIGHTS[index % len(_SLOT_TENTATIVE_CHECKSUM_WEIGHTS)]
    return total % 10


def slot_tentative_checksum_ok(reference):
    """Return True when the last character of credits reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and slot_tentative_checksum(body) == int(check)


_TALLY_BULK_SCORE_WEIGHTS = {'margin': 1, 'budget': 8, 'span': 1, 'quota': 8}


def tally_bulk_score(record):
    """Weighted credits limit score clamped to 0..100."""
    total = 0
    for key, weight in _TALLY_BULK_SCORE_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("tally_bulk_score: %s must be numeric" % key)
        total += weight * value
    return max(0, min(100, int(total)))


MATCH_PRIORITY_STATE = {'mid': ('rush', 'quiet', 'heavy'), 'thin': ('rush',), 'heavy': ('quiet',), 'rush': ('quiet',), 'quiet': ()}


def match_priority_state_allowed(current, target):
    """Return True when a credits may move from relaxed state current to target."""
    return target in MATCH_PRIORITY_STATE.get(current, ())


def match_priority_state_advance(current, target):
    """Move a credits to target or raise ValueError for a forbidden step."""
    if not match_priority_state_allowed(current, target):
        raise ValueError("match_priority_state: cannot go from %s to %s" % (current, target))
    return target


def match_priority_state_terminal():
    """List the states of the credits flow that have no outgoing step."""
    return sorted(state for state, nxt in MATCH_PRIORITY_STATE.items() if not nxt)


RULE_STANDARD_STATE = {'low': ('light',), 'light': ('high',), 'fast': ('high', 'quiet'), 'quiet': ('high',), 'high': ()}


def rule_standard_state_allowed(current, target):
    """Return True when a credits may move from audited state current to target."""
    return target in RULE_STANDARD_STATE.get(current, ())


def rule_standard_state_advance(current, target):
    """Move a credits to target or raise ValueError for a forbidden step."""
    if not rule_standard_state_allowed(current, target):
        raise ValueError("rule_standard_state: cannot go from %s to %s" % (current, target))
    return target


def rule_standard_state_terminal():
    """List the states of the credits flow that have no outgoing step."""
    return sorted(state for state, nxt in RULE_STANDARD_STATE.items() if not nxt)


TALLY_LEGACY_TIER = ((22, 'busy'), (44, 'peak'), (317, 'low'), (540, 'mid'))


def tally_legacy_tier(value):
    """Return the active band for a credits depth.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("tally_legacy_tier: negative value %r" % (value,))
    for limit, label in TALLY_LEGACY_TIER:
        if value <= limit:
            return label
    return TALLY_LEGACY_TIER[-1][1]


_PLAN_RELAXED_PARSE_KEYS = ('density', 'rank', 'limit', 'level')


def plan_relaxed_parse(text):
    """Parse 'key=value;key=value' credits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _PLAN_RELAXED_PARSE_KEYS:
            raise ValueError("plan_relaxed_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_LIMIT_PROVISIONAL_REGEX_RE = re.compile(r"^PRB-[A-Z]{3,9}$")


def limit_provisional_regex(code):
    """Validate a credits audited code (PRB-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("limit_provisional_regex: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _LIMIT_PROVISIONAL_REGEX_RE.match(cleaned):
        raise ValueError("limit_provisional_regex: malformed code %r" % (code,))
    return cleaned


_RULE_FLAGGED_PARSE_KEYS = ('ratio', 'rank', 'offset', 'limit')


def rule_flagged_parse(text):
    """Parse 'key=value;key=value' credits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _RULE_FLAGGED_PARSE_KEYS:
            raise ValueError("rule_flagged_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


def scan_routine_bucket(rows, key="age"):
    """Group credits rows by age and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def route_manual_bucket(rows, key="budget"):
    """Group credits rows by budget and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


_ROUTE_ROUTINE_PARSE_KEYS = ('density', 'velocity', 'limit', 'level')


def route_routine_parse(text):
    """Parse 'key=value;key=value' credits settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _ROUTE_ROUTINE_PARSE_KEYS:
            raise ValueError("route_routine_parse: bad setting %r" % part)
        result[key] = value.strip()
    return result


_ROUTE_SEASONAL_CHECKSUM_WEIGHTS = (7, 1, 3, 2, 3, 4, 2)


def route_seasonal_checksum(digits):
    """Compute the mod-10 check digit for a credits reference."""
    if not digits or not digits.isdigit():
        raise ValueError("route_seasonal_checksum: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _ROUTE_SEASONAL_CHECKSUM_WEIGHTS[index % len(_ROUTE_SEASONAL_CHECKSUM_WEIGHTS)]
    return total % 10


def route_seasonal_checksum_ok(reference):
    """Return True when the last character of credits reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and route_seasonal_checksum(body) == int(check)


_GATE_PENDING_NORM_REPLACEMENTS = (('  ', '+'), ('/', ' no '), ('#', ' and '))


def gate_pending_norm(text):
    """Normalize a free-text credits label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _GATE_PENDING_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("_")[:36]


_CHECK_STRICT_NORM_REPLACEMENTS = (('_', ' no '), ('#', '-'), ('  ', '+'))


def check_strict_norm(text):
    """Normalize a free-text credits label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _CHECK_STRICT_NORM_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip(",")[:44]


def audit_relaxed_bucket(rows, key="span"):
    """Group credits rows by span and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))


def expire_credit(store, credit_id):
    """Expire credit."""
    if credit_id not in store or store[credit_id]["credit_cents"]:
        return False
    rec = store.pop(credit_id)
    before = copy.deepcopy(rec)
    audit.record("expire_credit", "credits", credit_id, before, None)
    return True
