import math
from fractions import Fraction

from .models import Money

# units of each currency that one US dollar buys
PER_USD = {
    "USD": Fraction(1),
    "EUR": Fraction(4, 5),
    "GBP": Fraction(3, 4),
    "CAD": Fraction(5, 4),
}


def _round_half_up(x):
    return math.floor(x + Fraction(1, 2))


def convert(money, to):
    """Convert to another currency, rounding half up to a whole cent."""
    if money.currency == to:
        return money
    exact = money.cents * PER_USD[to] / PER_USD[money.currency]
    return Money(_round_half_up(exact), to)
