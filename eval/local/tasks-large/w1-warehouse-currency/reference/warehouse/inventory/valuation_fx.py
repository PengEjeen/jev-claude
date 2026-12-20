from warehouse.core.currency import convert_minor, require_currency
from warehouse.inventory.valuation import is_valuable, line_value_cents


def stock_value_in(items, currency="USD"):
    require_currency(currency)
    return sum(convert_minor(line_value_cents(i), "USD", currency) for i in items if is_valuable(i))
