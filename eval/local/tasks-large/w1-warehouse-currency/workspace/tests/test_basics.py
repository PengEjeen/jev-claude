import unittest

from warehouse.billing.invoice import build_invoice
from warehouse.core import cli
from warehouse.inventory.valuation import stock_value_cents
from warehouse.orders.pricing import price_order
from warehouse.reporting.sales_report import render_sales_report
from warehouse.returns.fees import restocking_fee_cents
from warehouse.shipping.rates import quote_cents


class Basics(unittest.TestCase):
    def test_inventory(self):
        items = [{"qty": 2, "unit_cost_cents": 500}, {"qty": 1, "unit_cost_cents": 900, "status": "damaged"}]
        self.assertEqual(stock_value_cents(items), 1000)

    def test_orders(self):
        total = price_order([{"qty": 1, "unit_price_cents": 100000}])
        self.assertEqual(total, {"subtotal_cents": 100000, "discount_cents": 3000, "total_cents": 97000})

    def test_billing(self):
        invoice = build_invoice([{"sku": "A", "qty": 1, "unit_price_cents": 25, "tax_bps": 1000}])
        self.assertEqual(invoice["tax_total_cents"], 2)

    def test_shipping(self):
        self.assertEqual(quote_cents("swiftline", 400), 486)

    def test_returns(self):
        self.assertEqual(restocking_fee_cents("unwanted", 1000), 300)

    def test_reporting(self):
        text = render_sales_report([{"day": "2026-01-02", "region": "east", "amount_cents": 123456}])
        self.assertIn("1,234.56", text.splitlines()[-1])

    def test_cli(self):
        self.assertEqual(cli.main(["ship-quote", '{"carrier": "kpost", "weight_g": 100}']), 0)
