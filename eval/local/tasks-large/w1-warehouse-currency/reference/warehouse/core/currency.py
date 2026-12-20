"""Fixed-rate currency helpers. Amounts are ints in the currency's minor unit."""
from decimal import Decimal, ROUND_HALF_UP

SUPPORTED = ("USD", "EUR", "KRW")
EXPONENT = {"USD": 2, "EUR": 2, "KRW": 0}
PER_USD = {"USD": Decimal("1"), "EUR": Decimal("0.92"), "KRW": Decimal("1350")}


def require_currency(code):
    if not isinstance(code, str) or code not in SUPPORTED:
        raise ValueError("unsupported currency %r" % (code,))
    return code


def convert_minor(amount_minor, src, dst):
    require_currency(src)
    require_currency(dst)
    major = Decimal(amount_minor) / 10 ** EXPONENT[src] / PER_USD[src]
    return int((major * PER_USD[dst] * 10 ** EXPONENT[dst]).quantize(Decimal(1), rounding=ROUND_HALF_UP))
