"""Order pricing. Amounts are USD cents."""
from warehouse.core.money import round_half_up

# (inclusive upper bound of the USD subtotal, discount in basis points)
DISCOUNT_TIERS = ((50000, 0), (200000, 300), (1000000, 600), (None, 900))


def line_total_cents(line):
    return line["qty"] * line["unit_price_cents"]


def discount_bps(subtotal_cents):
    for bound, bps in DISCOUNT_TIERS:
        if bound is None or subtotal_cents <= bound:
            return bps


def price_order(lines):
    subtotal = sum(line_total_cents(line) for line in lines)
    discount = round_half_up(subtotal * discount_bps(subtotal), 10000)
    return {"subtotal_cents": subtotal, "discount_cents": discount, "total_cents": subtotal - discount}
