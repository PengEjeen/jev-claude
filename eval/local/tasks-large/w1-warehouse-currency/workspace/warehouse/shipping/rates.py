"""Carrier rate quotes. Amounts are USD cents unless a carrier publishes a native table."""
import importlib

from warehouse.core.money import round_half_up

CARRIER_IDS = ("swiftline", "northfreight", "aeroparcel", "harborline", "kpost")


def load_carrier(carrier_id):
    if carrier_id not in CARRIER_IDS:
        raise ValueError("unknown carrier %r" % (carrier_id,))
    return importlib.import_module("warehouse.shipping.carriers." + carrier_id)


def bracket_fee(table, weight_g):
    if weight_g <= 0:
        raise ValueError("weight must be positive")
    for limit, fee in table:
        if limit is None or weight_g <= limit:
            return fee


def fuel_surcharge(base, fuel_bps):
    return round_half_up(base * fuel_bps, 10000)


def quote_cents(carrier_id, weight_g):
    carrier = load_carrier(carrier_id)
    base = bracket_fee(carrier.TABLE, weight_g)
    return base + fuel_surcharge(base, carrier.FUEL_BPS)
