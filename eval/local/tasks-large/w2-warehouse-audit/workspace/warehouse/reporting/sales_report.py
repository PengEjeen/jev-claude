"""Plain-text sales report. Rows: {"day", "region", "amount_cents"} in USD cents."""
from warehouse.reporting.columns import format_amount_col, line


def render_sales_report(rows):
    ordered = sorted(rows, key=lambda row: (row["day"], row["region"]))
    head = line("DAY", "REGION", "AMOUNT (USD)")
    out = [head, "-" * len(head)]
    out += [line(r["day"], r["region"], format_amount_col(r["amount_cents"])) for r in ordered]
    out.append("-" * len(head))
    out.append(line("TOTAL", "", format_amount_col(sum(r["amount_cents"] for r in ordered))))
    return "\n".join(out)
