import unittest

from inv.items import Item
from inv.reports import low_stock, render
from inv.store import Store


class ReservationTest(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        self.s.add_item("A1", "bolt", qty=10, reorder_level=4)

    def test_default_reserved_is_zero(self):
        self.assertEqual(Item("X", "x").reserved, 0)
        self.assertEqual(self.s.get("A1").reserved, 0)
        self.assertEqual(self.s.available("A1"), 10)

    def test_reserve_and_release(self):
        self.assertEqual(self.s.reserve("A1", 3), 3)
        self.assertEqual(self.s.reserve("A1", 2), 5)
        self.assertEqual(self.s.available("A1"), 5)
        self.assertEqual(self.s.get("A1").qty, 10)
        self.assertEqual(self.s.release("A1", 4), 1)
        self.assertEqual(self.s.available("A1"), 9)

    def test_reserve_limits(self):
        self.s.reserve("A1", 8)
        for n in (3, 0, -1):
            with self.assertRaises(ValueError):
                self.s.reserve("A1", n)
        self.assertEqual(self.s.get("A1").reserved, 8)
        self.assertEqual(self.s.reserve("A1", 2), 10)

    def test_release_limits(self):
        self.s.reserve("A1", 2)
        for n in (3, 0, -1):
            with self.assertRaises(ValueError):
                self.s.release("A1", n)
        self.assertEqual(self.s.get("A1").reserved, 2)

    def test_quantities_must_be_positive_ints(self):
        self.s.reserve("A1", 2)
        for bad in (1.0, 2.5, True, False, "1", None, 1 + 0j):
            for call in (self.s.reserve, self.s.release):
                with self.subTest(bad=bad, call=call.__name__):
                    with self.assertRaises(ValueError):
                        call("A1", bad)
        self.assertEqual(self.s.get("A1").reserved, 2)
        self.assertEqual(self.s.available("A1"), 8)

    def test_unknown_sku_is_checked_before_quantity(self):
        for call in (self.s.reserve, self.s.release):
            for n in (1, 0, 1.5):
                with self.assertRaises(KeyError):
                    call("nope", n)

    def test_return_values(self):
        self.assertEqual(self.s.available("A1"), 10)
        self.assertEqual(self.s.reserve("A1", 4), 4)
        self.assertEqual(self.s.available("A1"), 6)
        self.assertEqual(self.s.release("A1", 1), 3)
        self.assertEqual(self.s.available("A1"), 7)

    def test_adjust_cannot_cut_into_reserved_stock(self):
        self.s.reserve("A1", 6)
        self.assertEqual(self.s.adjust("A1", -4), 6)
        with self.assertRaises(ValueError):
            self.s.adjust("A1", -1)
        self.assertEqual(self.s.get("A1").qty, 6)
        self.assertEqual(self.s.adjust("A1", 5), 11)

    def test_unknown_sku(self):
        with self.assertRaises(KeyError):
            self.s.reserve("nope", 1)
        with self.assertRaises(KeyError):
            self.s.available("nope")

    def test_low_stock_uses_available(self):
        self.assertEqual(low_stock(self.s), [])
        self.s.reserve("A1", 6)
        self.assertEqual(low_stock(self.s), ["A1"])
        self.s.release("A1", 1)
        self.assertEqual(low_stock(self.s), [])

    def test_render_shows_reservations_only_when_present(self):
        self.s.add_item("B2", "nut", qty=2)
        self.s.reserve("A1", 3)
        self.assertEqual(render(self.s), "A1 bolt 10 (reserved 3)\nB2 nut 2")
        self.s.release("A1", 3)
        self.assertEqual(render(self.s), "A1 bolt 10\nB2 nut 2")


import unittest

from inv.store import Store


class VisibleStoreTest(unittest.TestCase):
    def test_add_and_get(self):
        s = Store()
        s.add_item("A1", "bolt", qty=5, reorder_level=2)
        self.assertEqual(s.get("A1").qty, 5)

    def test_duplicate_rejected(self):
        s = Store()
        s.add_item("A1", "bolt")
        with self.assertRaises(ValueError):
            s.add_item("A1", "nut")

    def test_adjust_returns_new_quantity(self):
        s = Store()
        s.add_item("A1", "bolt", qty=5)
        self.assertEqual(s.adjust("A1", -3), 2)
        self.assertEqual(s.adjust("A1", 10), 12)

    def test_adjust_below_zero_rejected(self):
        s = Store()
        s.add_item("A1", "bolt", qty=1)
        with self.assertRaises(ValueError):
            s.adjust("A1", -2)
        self.assertEqual(s.get("A1").qty, 1)

    def test_items_sorted_by_sku(self):
        s = Store()
        s.add_item("B", "b")
        s.add_item("A", "a")
        self.assertEqual([i.sku for i in s.items()], ["A", "B"])




import unittest

from inv.reports import low_stock, render
from inv.store import Store


def sample():
    s = Store()
    s.add_item("A1", "bolt", qty=5, reorder_level=5)
    s.add_item("B2", "nut", qty=9, reorder_level=3)
    s.add_item("C3", "washer", qty=0, reorder_level=0)
    return s


class VisibleReportTest(unittest.TestCase):
    def test_low_stock_is_inclusive_and_sorted(self):
        self.assertEqual(low_stock(sample()), ["A1", "C3"])

    def test_render(self):
        self.assertEqual(render(sample()), "A1 bolt 5\nB2 nut 9\nC3 washer 0")

    def test_render_empty(self):
        self.assertEqual(render(Store()), "")



