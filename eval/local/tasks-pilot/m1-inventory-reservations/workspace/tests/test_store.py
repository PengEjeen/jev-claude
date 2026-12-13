import unittest

from inv.store import Store


class StoreTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
