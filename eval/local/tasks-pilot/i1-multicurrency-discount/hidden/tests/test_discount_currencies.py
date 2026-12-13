import unittest

from orders.grouping import group_by_currency
from orders.models import Line, Money, Order
from orders.totals import order_total


def L(sku, cents, cur, qty=1):
    return Line(sku, Money(cents, cur), qty)


class MultiCurrencyDiscountTest(unittest.TestCase):
    def test_two_currencies(self):
        o = Order((L("a", 1000, "EUR", 2), L("b", 500, "USD")), "USD", percent_off=10)
        self.assertEqual(order_total(o), Money(2700, "USD"))

    def test_three_currencies_foreign_order_currency(self):
        o = Order((L("a", 1000, "EUR"), L("b", 800, "GBP"), L("c", 500, "USD", 2)),
                  "CAD", percent_off=25)
        # EUR 750 -> 1171.875 -> 1172; GBP 600 -> 1000; USD 750 -> 937.5 -> 938
        self.assertEqual(order_total(o), Money(1172 + 1000 + 938, "CAD"))

    def test_same_currency_lines_share_one_group(self):
        o = Order((L("a", 333, "EUR"), L("b", 333, "USD"), L("c", 334, "EUR")), "EUR", percent_off=50)
        # EUR group 667 -> off 334 (333.5 half up) -> 333; USD 333 -> off 167 -> 166 -> 132.8 -> 133
        self.assertEqual(order_total(o), Money(333 + 133, "EUR"))

    def test_full_discount(self):
        o = Order((L("a", 1000, "EUR"), L("b", 500, "USD")), "GBP", percent_off=100)
        self.assertEqual(order_total(o), Money(0, "GBP"))

    def test_zero_discount_path_unchanged(self):
        lines = (L("a", 1000, "EUR"), L("b", 500, "USD"))
        plain = order_total(Order(lines, "USD"))
        self.assertEqual(plain, Money(1750, "USD"))

    def test_grouping_keeps_lines_in_their_own_currency(self):
        a, b, c = L("a", 1, "EUR"), L("b", 2, "USD"), L("c", 3, "EUR")
        self.assertEqual(group_by_currency([a, b, c]), {"EUR": [a, c], "USD": [b]})
        self.assertEqual(list(group_by_currency([b, a])), ["USD", "EUR"])


import unittest

from orders.models import Line, Money, Order


class VisibleModelsTest(unittest.TestCase):
    def test_line_total(self):
        self.assertEqual(Line("a", Money(250, "USD"), 3).total(), Money(750, "USD"))

    def test_order_defaults(self):
        self.assertEqual(Order((), "USD").percent_off, 0)




import unittest

from orders.models import Money
from orders.rates import convert


class VisibleConvertTest(unittest.TestCase):
    def test_same_currency(self):
        self.assertEqual(convert(Money(123, "EUR"), "EUR"), Money(123, "EUR"))

    def test_directions(self):
        self.assertEqual(convert(Money(1000, "EUR"), "USD"), Money(1250, "USD"))
        self.assertEqual(convert(Money(1000, "USD"), "EUR"), Money(800, "EUR"))
        self.assertEqual(convert(Money(1000, "GBP"), "EUR"), Money(1067, "EUR"))

    def test_half_up(self):
        self.assertEqual(convert(Money(1, "EUR"), "USD"), Money(1, "USD"))
        self.assertEqual(convert(Money(2, "EUR"), "USD"), Money(3, "USD"))




import unittest

from orders.grouping import group_by_currency
from orders.models import Line, Money


class VisibleGroupingTest(unittest.TestCase):
    def test_single_currency(self):
        a = Line("a", Money(100, "USD"), 1)
        b = Line("b", Money(200, "USD"), 2)
        self.assertEqual(group_by_currency([a, b]), {"USD": [a, b]})

    def test_empty(self):
        self.assertEqual(group_by_currency([]), {})




import unittest

from orders.models import Line, Money, Order
from orders.report import total_line
from orders.totals import order_total


def L(sku, cents, cur, qty=1):
    return Line(sku, Money(cents, cur), qty)


class VisibleTotalsTest(unittest.TestCase):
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



