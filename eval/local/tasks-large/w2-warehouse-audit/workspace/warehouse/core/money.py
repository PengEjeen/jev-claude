"""Integer money helpers. Every amount in the app is an int of USD cents."""
from decimal import Decimal, ROUND_HALF_UP


def round_half_up(numerator, denominator):
    """Divide two non-negative ints, rounding halves up."""
    if denominator <= 0 or numerator < 0:
        raise ValueError("round_half_up needs numerator >= 0 and denominator > 0")
    return (2 * numerator + denominator) // (2 * denominator)


def bps_of(amount_cents, bps, rounding=ROUND_HALF_UP):
    """amount * bps / 10000 as int cents using the given decimal rounding mode."""
    return int((Decimal(amount_cents) * bps / 10000).quantize(Decimal(1), rounding=rounding))


def format_usd(cents):
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return "%s$%s.%02d" % (sign, format(whole, ","), frac)
