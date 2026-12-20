"""Command line entry: python3 -m warehouse.core.cli <command> [json]."""
import json
import sys

from warehouse.billing.invoice import build_invoice
from warehouse.inventory.valuation import stock_value_cents
from warehouse.orders.pricing import price_order
from warehouse.reporting.sales_report import render_sales_report
from warehouse.returns.fees import restocking_fee_cents
from warehouse.shipping.rates import quote_cents

COMMANDS = {
    "stock-value": lambda a: stock_value_cents(a["items"]),
    "price-order": lambda a: price_order(a["lines"]),
    "invoice": lambda a: build_invoice(a["lines"]),
    "ship-quote": lambda a: quote_cents(a["carrier"], a["weight_g"]),
    "restock-fee": lambda a: restocking_fee_cents(a["reason"], a["gross_cents"]),
    "sales-report": lambda a: render_sales_report(a["rows"]),
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in COMMANDS:
        print("usage: cli <%s> [json-args]" % "|".join(sorted(COMMANDS)), file=sys.stderr)
        return 2
    args = json.loads(argv[1]) if len(argv) > 1 else {}
    result = COMMANDS[argv[0]](args)
    print(result if isinstance(result, str) else json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
