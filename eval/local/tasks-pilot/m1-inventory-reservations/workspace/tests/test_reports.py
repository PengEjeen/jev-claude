import unittest

from inv.reports import low_stock, render
from inv.store import Store


def sample():
    s = Store()
    s.add_item("A1", "bolt", qty=5, reorder_level=5)
    s.add_item("B2", "nut", qty=9, reorder_level=3)
    s.add_item("C3", "washer", qty=0, reorder_level=0)
    return s


class ReportTest(unittest.TestCase):
    def test_low_stock_is_inclusive_and_sorted(self):
        self.assertEqual(low_stock(sample()), ["A1", "C3"])

    def test_render(self):
        self.assertEqual(render(sample()), "A1 bolt 5\nB2 nut 9\nC3 washer 0")

    def test_render_empty(self):
        self.assertEqual(render(Store()), "")


if __name__ == "__main__":
    unittest.main()
