import unittest

from orders.models import Line, Money, Order
from orders.report import total_line
from orders.totals import order_total


def L(sku, cents, cur, qty=1):
    return Line(sku, Money(cents, cur), qty)


class TotalsTest(unittest.TestCase):
    def test_single_currency(self):
        o = Order((L("a", 500, "USD", 2), L("b", 250, "USD")), "USD")
        self.assertEqual(order_total(o), Money(1250, "USD"))

    def test_multi_currency_without_discount(self):
        o = Order((L("a", 1000, "EUR", 2), L("b", 500, "USD")), "USD")
        self.assertEqual(order_total(o), Money(3000, "USD"))

    def test_single_currency_discount(self):
        o = Order((L("a", 1000, "USD"), L("b", 500, "USD", 2)), "USD", percent_off=10)
        self.assertEqual(order_total(o), Money(1800, "USD"))

    def test_discount_rounds_half_up(self):
        o = Order((L("a", 1005, "USD"),), "USD", percent_off=10)
        self.assertEqual(order_total(o), Money(904, "USD"))

    def test_single_foreign_currency_discount(self):
        o = Order((L("a", 1000, "EUR"),), "USD", percent_off=20)
        self.assertEqual(order_total(o), Money(1000, "USD"))

    def test_percent_validation(self):
        for bad in (-1, 101):
            with self.assertRaises(ValueError):
                order_total(Order((), "USD", percent_off=bad))

    def test_empty_order(self):
        self.assertEqual(order_total(Order((), "EUR")), Money(0, "EUR"))

    def test_report(self):
        self.assertEqual(total_line(Money(123456, "USD")), "Total: 1234.56 USD")
        self.assertEqual(total_line(Money(-5, "EUR")), "Total: -0.05 EUR")


if __name__ == "__main__":
    unittest.main()
