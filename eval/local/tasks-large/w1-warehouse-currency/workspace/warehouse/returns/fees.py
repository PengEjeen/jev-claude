"""Restocking fees. Amounts are USD cents."""
from warehouse.core.money import round_half_up

# reason -> (fee in bps of the gross, minimum fee, maximum fee). bps 0 means no fee at all.
RESTOCK_RULES = {
    "unwanted": (1500, 300, 5000),
    "wrong_size": (1000, 250, 3000),
    "defective": (0, 0, 0),
    "damaged_in_transit": (0, 0, 0),
    "late_delivery": (500, 150, 1500),
}


def restocking_fee_cents(reason, gross_cents):
    """Percentage fee clamped to [minimum, maximum] and never above the gross itself."""
    if reason not in RESTOCK_RULES:
        raise ValueError("unknown return reason %r" % (reason,))
    bps, minimum, maximum = RESTOCK_RULES[reason]
    if bps == 0:
        return 0
    fee = round_half_up(gross_cents * bps, 10000)
    return min(gross_cents, max(minimum, min(maximum, fee)))
