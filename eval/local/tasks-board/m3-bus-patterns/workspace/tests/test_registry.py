import unittest

from bus.registry import Registry


def h1(e):
    pass


def h2(e):
    pass


class RegistryTest(unittest.TestCase):
    def test_add_and_lookup_in_order(self):
        r = Registry()
        r.add("a", h1)
        r.add("a", h2)
        r.add("b", h1)
        self.assertEqual(r.handlers_for("a"), [h1, h2])
        self.assertEqual(r.handlers_for("b"), [h1])
        self.assertEqual(r.handlers_for("c"), [])

    def test_remove(self):
        r = Registry()
        r.add("a", h1)
        self.assertTrue(r.remove("a", h1))
        self.assertFalse(r.remove("a", h1))
        self.assertEqual(r.handlers_for("a"), [])


if __name__ == "__main__":
    unittest.main()
