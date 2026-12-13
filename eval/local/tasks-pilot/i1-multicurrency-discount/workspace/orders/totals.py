from .discounts import discounted_group_totals
from .models import Money
from .rates import convert


def order_total(order):
    if not 0 <= order.percent_off <= 100:
        raise ValueError("percent_off must be between 0 and 100")
    if order.percent_off == 0:
        parts = [convert(l.total(), order.currency) for l in order.lines]
    else:
        parts = discounted_group_totals(order)
    return Money(sum(p.cents for p in parts), order.currency)
