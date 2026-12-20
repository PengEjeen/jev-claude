from warehouse.core.currency import convert_minor, require_currency
from warehouse.orders.pricing import price_order


def price_order_in(lines, currency="USD"):
    require_currency(currency)
    usd = price_order(lines)
    subtotal = convert_minor(usd["subtotal_cents"], "USD", currency)
    discount = convert_minor(usd["discount_cents"], "USD", currency)
    return {"currency": currency, "subtotal": subtotal, "discount": discount, "total": subtotal - discount}
