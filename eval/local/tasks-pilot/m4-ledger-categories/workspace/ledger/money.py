import re

_AMOUNT = re.compile(r"^(-?)(\d+)(?:\.(\d{1,2}))?$")


def parse_amount(text):
    """'12.5' -> 1250, '-3' -> -300. At most two decimals."""
    m = _AMOUNT.match(text.strip())
    if not m:
        raise ValueError("bad amount %r" % text)
    sign, whole, frac = m.groups()
    cents = int(whole) * 100 + int((frac or "").ljust(2, "0") or 0)
    return -cents if sign else cents


def format_cents(cents):
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return "%s%d.%02d" % (sign, whole, frac)
