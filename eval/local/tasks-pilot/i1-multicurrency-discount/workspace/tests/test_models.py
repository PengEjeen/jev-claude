import unittest

from orders.models import Line, Money, Order


class ModelsTest(unittest.TestCase):
    def test_line_total(self):
        self.assertEqual(Line("a", Money(250, "USD"), 3).total(), Money(750, "USD"))

    def test_order_defaults(self):
        self.assertEqual(Order((), "USD").percent_off, 0)


if __name__ == "__main__":
    unittest.main()
