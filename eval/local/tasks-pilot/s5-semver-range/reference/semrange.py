"""Semantic-version parsing, ordering and range matching."""
import re

_VERSION = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_COMPARATOR = re.compile(r"(>=|<=|>|<|=|\^|~)?(\S+)")


def parse_version(text):
    m = _VERSION.fullmatch(text) if isinstance(text, str) else None
    if not m:
        raise ValueError("invalid version %r" % (text,))
    pre = tuple(m.group(4).split(".")) if m.group(4) else ()
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), pre)


def _key(v):
    major, minor, patch, pre = v
    if not pre:
        return (major, minor, patch, (1,))
    ids = tuple((0, int(i), "") if i.isdigit() else (1, 0, i) for i in pre)
    return (major, minor, patch, (0, ids))


def compare_versions(a, b):
    ka, kb = _key(parse_version(a)), _key(parse_version(b))
    return (ka > kb) - (ka < kb)


def _expand(token):
    if token == "*":
        return []
    m = _COMPARATOR.fullmatch(token)
    if not m:
        raise ValueError("bad comparator %r" % token)
    op = m.group(1) or "="
    ver = parse_version(m.group(2))
    major, minor, patch, _ = ver
    if op == "^":
        if major > 0:
            upper = (major + 1, 0, 0)
        elif minor > 0:
            upper = (0, minor + 1, 0)
        else:
            upper = (0, 0, patch + 1)
        return [(">=", ver, True), ("<", upper + ((),), False)]
    if op == "~":
        return [(">=", ver, True), ("<", (major, minor + 1, 0, ()), False)]
    return [(op, ver, True)]


def _holds(op, v, c):
    kv, kc = _key(v), _key(c)
    return {
        "=": kv == kc, ">": kv > kc, ">=": kv >= kc, "<": kv < kc, "<=": kv <= kc,
    }[op]


def satisfies(version, range_expr):
    v = parse_version(version)
    matched = False
    for alt in range_expr.split("||"):
        tokens = [t for t in alt.split(" ") if t]  # spaces only
        if not tokens:
            raise ValueError("empty alternative")
        comps = []
        for t in tokens:
            comps.extend(_expand(t))
        ok = all(_holds(op, v, c) for op, c, _ in comps)
        if ok and v[3]:
            ok = any(c[3] and c[:3] == v[:3] for _, c, explicit in comps if explicit)
        matched = matched or ok
    return matched
