"""Invoice assembly. Amounts are USD cents."""
from warehouse.billing.rounding import tax_cents


def build_invoice(lines):
    out, net_total, tax_total = [], 0, 0
    for line in lines:
        net = line["qty"] * line["unit_price_cents"]
        tax = tax_cents(net, line.get("tax_bps", 0))
        out.append({"sku": line["sku"], "net_cents": net, "tax_cents": tax})
        net_total += net
        tax_total += tax
    return {"lines": out, "net_total_cents": net_total, "tax_total_cents": tax_total,
            "total_cents": net_total + tax_total}
