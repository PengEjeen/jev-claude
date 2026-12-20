from warehouse.core.currency import convert_minor, require_currency
from warehouse.core.money import round_half_up
from warehouse.returns.fees import RESTOCK_RULES


def refund_in(unit_price_cents, qty, reason, currency="USD"):
    require_currency(currency)
    if reason not in RESTOCK_RULES:
        raise ValueError("unknown return reason %r" % (reason,))
    bps, minimum, maximum = RESTOCK_RULES[reason]
    gross = convert_minor(unit_price_cents * qty, "USD", currency)
    fee = 0
    if bps:
        fee = round_half_up(gross * bps, 10000)
        fee = min(gross, max(convert_minor(minimum, "USD", currency), min(convert_minor(maximum, "USD", currency), fee)))
    return {"currency": currency, "gross": gross, "fee": fee, "refund": gross - fee}
