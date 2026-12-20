"""Multi-currency acceptance tests. Imports happen inside tests so a missing module fails one test, not the run."""
from importlib import import_module
import unittest

ITEMS = [
    {"qty": 10, "unit_cost_cents": 1999},
    {"qty": 3, "unit_cost_cents": 1250, "expiry_days": 10},
    {"qty": 5, "unit_cost_cents": 400, "status": "quarantine"},
    {"qty": 0, "unit_cost_cents": 9},
    {"qty": 7, "unit_cost_cents": 333, "expiry_days": 30},
]
ROWS = [
    {"day": "2026-01-02", "region": "west", "amount_cents": 123456},
    {"day": "2026-01-02", "region": "east", "amount_cents": 99},
    {"day": "2026-01-01", "region": "east", "amount_cents": -250050},
]


def mod(name):
    return import_module("warehouse." + name)


class CoreCurrency(unittest.TestCase):
    def test_convert_minor_rounds_half_up_away_from_zero(self):
        convert = mod("core.currency").convert_minor
        self.assertEqual(convert(10000, "USD", "EUR"), 9200)
        self.assertEqual(convert(10000, "USD", "KRW"), 135000)
        self.assertEqual(convert(1350, "KRW", "USD"), 100)
        self.assertEqual(convert(9200, "EUR", "USD"), 10000)
        self.assertEqual(convert(1, "EUR", "KRW"), 15)
        self.assertEqual((convert(5, "USD", "KRW"), convert(-5, "USD", "KRW")), (68, -68))

    def test_unsupported_currency_is_a_value_error(self):
        currency = mod("core.currency")
        self.assertEqual(currency.require_currency("EUR"), "EUR")
        for bad in ("JPY", "eur", "", None):
            with self.assertRaises(ValueError):
                currency.require_currency(bad)
        with self.assertRaises(ValueError):
            currency.convert_minor(1, "USD", "JPY")


class Inventory(unittest.TestCase):
    def test_lines_are_converted_one_by_one(self):
        value = mod("inventory.valuation_fx").stock_value_in
        self.assertEqual(value(ITEMS), 25133)
        self.assertEqual(value(ITEMS, "USD"), 25133)
        self.assertEqual(value(ITEMS, "EUR"), 23123)
        self.assertEqual(value(ITEMS, "KRW"), 339296)

    def test_unsupported_currency(self):
        with self.assertRaises(ValueError):
            mod("inventory.valuation_fx").stock_value_in(ITEMS, "JPY")


class Orders(unittest.TestCase):
    def price(self, qty, price, currency):
        return mod("orders.pricing_fx").price_order_in([{"qty": qty, "unit_price_cents": price}], currency)

    def test_subtotal_and_discount_are_converted_separately(self):
        self.assertEqual(self.price(41, 7777, "EUR"),
                         {"currency": "EUR", "subtotal": 293348, "discount": 17601, "total": 275747})
        self.assertEqual(self.price(12, 19999, "KRW"),
                         {"currency": "KRW", "subtotal": 3239838, "discount": 194387, "total": 3045451})

    def test_discount_tier_is_decided_in_usd(self):
        self.assertEqual(self.price(2, 100000, "KRW"),
                         {"currency": "KRW", "subtotal": 2700000, "discount": 81000, "total": 2619000})
        self.assertEqual(self.price(1, 50000, "KRW")["discount"], 0)

    def test_usd_matches_existing_pricing_and_bad_currency_fails(self):
        self.assertEqual(self.price(3, 33333, "USD"),
                         {"currency": "USD", "subtotal": 99999, "discount": 3000, "total": 96999})
        with self.assertRaises(ValueError):
            self.price(1, 100, "JPY")


class Billing(unittest.TestCase):
    def invoice(self, lines, currency):
        return mod("billing.invoice_fx").build_invoice_in(
            [dict(sku=s, qty=q, unit_price_cents=p, tax_bps=t) for s, q, p, t in lines], currency)

    def test_tax_uses_bankers_rounding_on_the_converted_net(self):
        usd = self.invoice([("A", 1, 25, 1000)], "USD")
        self.assertEqual((usd["net_total"], usd["tax_total"], usd["total"]), (25, 2, 27))
        eur = self.invoice([("A", 1, 27, 1000), ("B", 1, 49, 1000)], "EUR")
        self.assertEqual(eur["lines"], [{"sku": "A", "net": 25, "tax": 2}, {"sku": "B", "net": 45, "tax": 4}])
        self.assertEqual((eur["currency"], eur["net_total"], eur["tax_total"], eur["total"]), ("EUR", 70, 6, 76))

    def test_krw_has_no_minor_digits(self):
        inv = self.invoice([("A", 3, 199, 1000)], "KRW")
        self.assertEqual(inv["lines"], [{"sku": "A", "net": 8060, "tax": 806}])
        self.assertEqual(inv["total"], 8866)

    def test_bad_currency(self):
        with self.assertRaises(ValueError):
            self.invoice([("A", 1, 25, 0)], "JPY")


class Shipping(unittest.TestCase):
    def test_converted_quotes(self):
        quote = mod("shipping.rates_fx").quote_in
        self.assertEqual([quote("swiftline", 1200, c) for c in ("USD", "EUR", "KRW")], [853, 785, 11516])
        self.assertEqual([quote("kpost", 1200, c) for c in ("USD", "EUR")], [738, 679])

    def test_kpost_uses_its_native_krw_table(self):
        quote = mod("shipping.rates_fx").quote_in
        self.assertEqual(quote("kpost", 1200, "KRW"), 9523)
        self.assertEqual(quote("kpost", 5000, "KRW"), 17655)
        self.assertEqual(quote("kpost", 20000, "KRW"), 35310)

    def test_errors(self):
        quote = mod("shipping.rates_fx").quote_in
        with self.assertRaises(ValueError):
            quote("nowhere", 100, "EUR")
        with self.assertRaises(ValueError):
            quote("swiftline", 100, "JPY")
        with self.assertRaises(ValueError):
            quote("swiftline", 0, "EUR")


class Returns(unittest.TestCase):
    def refund(self, price, qty, reason, currency):
        return mod("returns.refunds_fx").refund_in(price, qty, reason, currency)

    def test_fee_rules_apply_in_the_target_currency(self):
        self.assertEqual(self.refund(1000, 1, "unwanted", "USD"),
                         {"currency": "USD", "gross": 1000, "fee": 300, "refund": 700})
        self.assertEqual(self.refund(1000, 1, "unwanted", "EUR"),
                         {"currency": "EUR", "gross": 920, "fee": 276, "refund": 644})
        self.assertEqual(self.refund(1000, 1, "late_delivery", "KRW"),
                         {"currency": "KRW", "gross": 13500, "fee": 2025, "refund": 11475})

    def test_cap_is_converted_and_fee_never_exceeds_gross(self):
        self.assertEqual(self.refund(40000, 2, "unwanted", "KRW"),
                         {"currency": "KRW", "gross": 1080000, "fee": 67500, "refund": 1012500})
        self.assertEqual(self.refund(100, 1, "unwanted", "KRW"),
                         {"currency": "KRW", "gross": 1350, "fee": 1350, "refund": 0})

    def test_fee_free_reasons_and_errors(self):
        self.assertEqual(self.refund(1000, 1, "defective", "EUR")["refund"], 920)
        with self.assertRaises(ValueError):
            self.refund(1000, 1, "bored", "EUR")
        with self.assertRaises(ValueError):
            self.refund(1000, 1, "unwanted", "JPY")


class Reporting(unittest.TestCase):
    def render(self, currency):
        return mod("reporting.sales_report_fx").render_sales_report_in(ROWS, currency)

    def test_usd_equals_the_existing_report(self):
        self.assertEqual(self.render("USD"), mod("reporting.sales_report").render_sales_report(ROWS))

    def test_eur_report(self):
        self.assertEqual(self.render("EUR"), "\n".join([
            "DAY        REGION           AMOUNT (EUR)",
            "----------------------------------------",
            "2026-01-01 east                -2,300.46",
            "2026-01-02 east                     0.91",
            "2026-01-02 west                 1,135.80",
            "----------------------------------------",
            "TOTAL                          -1,163.75"]))

    def test_krw_report_has_no_decimals(self):
        self.assertEqual(self.render("KRW").splitlines()[2:], [
            "2026-01-01 east               -3,375,675",
            "2026-01-02 east                    1,337",
            "2026-01-02 west                1,666,656",
            "----------------------------------------",
            "TOTAL                         -1,707,682"])

    def test_bad_currency(self):
        with self.assertRaises(ValueError):
            self.render("JPY")


class Integration(unittest.TestCase):
    def test_order_total_matches_full_refund(self):
        order = mod("orders.pricing_fx").price_order_in([{"qty": 3, "unit_price_cents": 2599}], "EUR")
        refund = mod("returns.refunds_fx").refund_in(2599, 3, "defective", "EUR")
        self.assertEqual(order["total"], refund["refund"])
        self.assertEqual(refund["gross"], order["subtotal"])

    def test_invoiced_shipping_matches_carrier_quote(self):
        usd = mod("shipping.rates").quote_cents("swiftline", 1200)
        invoice = mod("billing.invoice_fx").build_invoice_in(
            [{"sku": "SHIP", "qty": 1, "unit_price_cents": usd, "tax_bps": 0}], "KRW")
        self.assertEqual(invoice["net_total"], mod("shipping.rates_fx").quote_in("swiftline", 1200, "KRW"))

    def test_stock_value_matches_report_total(self):
        valuation = mod("inventory.valuation")
        rows = [{"day": "2026-02-01", "region": "r%d" % i, "amount_cents": valuation.line_value_cents(item)}
                for i, item in enumerate(ITEMS) if valuation.is_valuable(item)]
        total = mod("inventory.valuation_fx").stock_value_in(ITEMS, "EUR")
        report = mod("reporting.sales_report_fx").render_sales_report_in(rows, "EUR")
        self.assertEqual(report.splitlines()[-1].split()[-1], "%d.%02d" % divmod(total, 100))


class GradeResult(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.integration_total = self.integration_passed = 0

    def startTest(self, test):
        super().startTest(test)
        self.integration_total += isinstance(test, Integration)

    def addSuccess(self, test):
        super().addSuccess(test)
        self.integration_passed += isinstance(test, Integration)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromName("__main__")
    result = unittest.TextTestRunner(verbosity=2, resultclass=GradeResult).run(suite)
    print(f"JEV_INTEGRATION_TESTS={result.integration_passed}/{result.integration_total}")
    raise SystemExit(not result.wasSuccessful())
