from .grouping import group_by_currency
from .models import Money
from .rates import convert


def discounted_group_totals(order):
    """One Money per currency group: group total minus the percentage discount
    (rounded half up), converted to the order currency."""
    parts = []
    for currency, lines in group_by_currency(order.lines).items():
        gross = sum(l.total().cents for l in lines)
        off = (gross * order.percent_off + 50) // 100
        parts.append(convert(Money(gross - off, currency), order.currency))
    return parts
