from warehouse.core.currency import EXPONENT, convert_minor, require_currency
from warehouse.reporting.columns import line


def _amount(minor, currency):
    digits = EXPONENT[currency]
    sign = "-" if minor < 0 else ""
    whole, frac = divmod(abs(minor), 10 ** digits)
    return "%s%s%s" % (sign, format(whole, ","), ".%0*d" % (digits, frac) if digits else "")


def render_sales_report_in(rows, currency="USD"):
    require_currency(currency)
    ordered = sorted(rows, key=lambda row: (row["day"], row["region"]))
    converted = [convert_minor(r["amount_cents"], "USD", currency) for r in ordered]
    head = line("DAY", "REGION", "AMOUNT (%s)" % currency)
    out = [head, "-" * len(head)]
    out += [line(r["day"], r["region"], _amount(a, currency)) for r, a in zip(ordered, converted)]
    out.append("-" * len(head))
    out.append(line("TOTAL", "", _amount(sum(converted), currency)))
    return "\n".join(out)
