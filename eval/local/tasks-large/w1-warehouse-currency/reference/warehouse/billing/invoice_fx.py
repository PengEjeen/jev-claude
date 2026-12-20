from warehouse.billing.rounding import tax_cents
from warehouse.core.currency import convert_minor, require_currency


def build_invoice_in(lines, currency="USD"):
    require_currency(currency)
    out, net_total, tax_total = [], 0, 0
    for line in lines:
        net = convert_minor(line["qty"] * line["unit_price_cents"], "USD", currency)
        tax = tax_cents(net, line.get("tax_bps", 0))
        out.append({"sku": line["sku"], "net": net, "tax": tax})
        net_total += net
        tax_total += tax
    return {"currency": currency, "lines": out, "net_total": net_total, "tax_total": tax_total,
            "total": net_total + tax_total}
