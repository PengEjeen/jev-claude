from warehouse.core.currency import convert_minor, require_currency
from warehouse.shipping.rates import bracket_fee, fuel_surcharge, load_carrier, quote_cents


def quote_in(carrier_id, weight_g, currency="USD"):
    require_currency(currency)
    carrier = load_carrier(carrier_id)
    native = getattr(carrier, "NATIVE_TABLES", {}).get(currency)
    if native is not None and currency != "USD":
        base = bracket_fee(native, weight_g)
        return base + fuel_surcharge(base, carrier.FUEL_BPS)
    return convert_minor(quote_cents(carrier_id, weight_g), "USD", currency)
