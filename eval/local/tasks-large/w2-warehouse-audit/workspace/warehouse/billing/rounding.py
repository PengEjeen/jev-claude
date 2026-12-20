"""Billing rounding policy: finance books tax with banker's rounding."""
from decimal import Decimal, ROUND_HALF_EVEN

TAX_ROUNDING = ROUND_HALF_EVEN


def tax_cents(net_cents, tax_bps):
    """Tax on one invoice line, rounded half to even (never summed first)."""
    return int((Decimal(net_cents) * tax_bps / 10000).quantize(Decimal(1), rounding=TAX_ROUNDING))
