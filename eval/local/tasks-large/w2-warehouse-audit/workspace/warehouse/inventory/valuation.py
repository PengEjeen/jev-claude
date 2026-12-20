"""Stock valuation at cost. Amounts are USD cents."""
from warehouse.core.money import round_half_up

EXPIRY_WRITE_DOWN_DAYS = 30
EXPIRY_WRITE_DOWN_BPS = 2500
EXCLUDED_STATUSES = ("quarantine", "damaged")


def is_valuable(item):
    """Only sellable positive stock counts towards valuation."""
    return item["qty"] > 0 and item.get("status", "ok") not in EXCLUDED_STATUSES


def line_value_cents(item):
    """qty x unit cost, written down 25% when the lot expires in under 30 days."""
    gross = item["qty"] * item["unit_cost_cents"]
    days = item.get("expiry_days")
    if days is not None and days < EXPIRY_WRITE_DOWN_DAYS:
        gross -= round_half_up(gross * EXPIRY_WRITE_DOWN_BPS, 10000)
    return gross


def stock_value_cents(items):
    return sum(line_value_cents(item) for item in items if is_valuable(item))
