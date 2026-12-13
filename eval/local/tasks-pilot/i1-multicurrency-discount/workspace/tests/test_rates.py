import unittest

from orders.models import Money
from orders.rates import convert


class ConvertTest(unittest.TestCase):
    def test_same_currency(self):
        self.assertEqual(convert(Money(123, "EUR"), "EUR"), Money(123, "EUR"))

    def test_directions(self):
        self.assertEqual(convert(Money(1000, "EUR"), "USD"), Money(1250, "USD"))
        self.assertEqual(convert(Money(1000, "USD"), "EUR"), Money(800, "EUR"))
        self.assertEqual(convert(Money(1000, "GBP"), "EUR"), Money(1067, "EUR"))

    def test_half_up(self):
        self.assertEqual(convert(Money(1, "EUR"), "USD"), Money(1, "USD"))
        self.assertEqual(convert(Money(2, "EUR"), "USD"), Money(3, "USD"))


if __name__ == "__main__":
    unittest.main()
