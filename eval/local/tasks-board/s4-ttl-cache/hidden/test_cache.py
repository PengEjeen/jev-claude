import unittest

from cache import TTLCache


class Clock:
    def __init__(self, now=100):
        self.now = now

    def __call__(self):
        return self.now


class BasicTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.c = TTLCache(3, 10, self.clock)

    def test_put_get(self):
        self.c.put("a", 1)
        self.assertEqual(self.c.get("a"), 1)
        self.assertIsNone(self.c.get("zz"))
        self.assertEqual(self.c.get("zz", "d"), "d")

    def test_expiry_boundary(self):
        self.c.put("a", 1)
        self.clock.now = 109.9
        self.assertEqual(self.c.get("a"), 1)
        self.clock.now = 110
        self.assertEqual(self.c.get("a", "gone"), "gone")
        self.assertNotIn("a", self.c)

    def test_get_does_not_extend_ttl(self):
        self.c.put("a", 1)
        self.clock.now = 105
        self.assertEqual(self.c.get("a"), 1)
        self.clock.now = 110
        self.assertIsNone(self.c.get("a"))

    def test_put_restarts_ttl(self):
        self.c.put("a", 1)
        self.clock.now = 108
        self.c.put("a", 2)
        self.clock.now = 115
        self.assertEqual(self.c.get("a"), 2)
        self.clock.now = 118
        self.assertIsNone(self.c.get("a"))

    def test_per_key_ttl(self):
        self.c.put("short", 1, ttl=2)
        self.c.put("long", 2, ttl=50)
        self.c.put("default", 3)
        self.clock.now = 103
        self.assertIsNone(self.c.get("short"))
        self.assertEqual(self.c.get("default"), 3)
        self.clock.now = 140
        self.assertIsNone(self.c.get("default"))
        self.assertEqual(self.c.get("long"), 2)

    def test_len_counts_live_only(self):
        self.c.put("a", 1, ttl=1)
        self.c.put("b", 2)
        self.assertEqual(len(self.c), 2)
        self.clock.now = 101
        self.assertEqual(len(self.c), 1)

    def test_delete(self):
        self.c.put("a", 1)
        self.c.put("b", 2, ttl=1)
        self.clock.now = 102
        self.assertTrue(self.c.delete("a"))
        self.assertFalse(self.c.delete("a"))
        self.assertFalse(self.c.delete("b"))
        self.assertFalse(self.c.delete("never"))
        self.assertEqual(len(self.c), 0)

    def test_purge_counts(self):
        self.c.put("a", 1, ttl=1)
        self.c.put("b", 2, ttl=2)
        self.c.put("c", 3)
        self.clock.now = 102
        self.assertEqual(self.c.purge(), 2)
        self.assertEqual(self.c.purge(), 0)
        self.assertIn("c", self.c)


class EvictionTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.c = TTLCache(3, 10, self.clock)

    def fill(self):
        for k in "abc":
            self.c.put(k, k.upper())

    def test_lru_eviction(self):
        self.fill()
        self.c.put("d", "D")
        self.assertNotIn("a", self.c)
        self.assertEqual(len(self.c), 3)
        for k in "bcd":
            self.assertIn(k, self.c)

    def test_get_refreshes_recency(self):
        self.fill()
        self.c.get("a")
        self.c.put("d", "D")
        self.assertIn("a", self.c)
        self.assertNotIn("b", self.c)

    def test_contains_does_not_refresh(self):
        self.fill()
        self.assertIn("a", self.c)
        self.c.put("d", "D")
        self.assertNotIn("a", self.c)

    def test_put_existing_refreshes_and_never_evicts(self):
        self.fill()
        self.c.put("a", "A2")
        self.assertEqual(len(self.c), 3)
        self.c.put("d", "D")
        self.assertIn("a", self.c)
        self.assertNotIn("b", self.c)
        self.assertEqual(self.c.get("a"), "A2")

    def test_expired_dropped_before_live_lru(self):
        self.c.put("a", 1)
        self.c.put("b", 2, ttl=1)
        self.c.put("c", 3)
        self.clock.now = 101
        self.c.put("d", 4)
        self.assertIn("a", self.c)
        self.assertNotIn("b", self.c)
        self.assertIn("c", self.c)
        self.assertIn("d", self.c)

    def test_all_expired_makes_room(self):
        self.fill()
        self.clock.now = 200
        self.c.put("x", 1)
        self.c.put("y", 2)
        self.c.put("z", 3)
        self.assertEqual(len(self.c), 3)


class ConstructionTest(unittest.TestCase):
    """Builds its caches inside each test method (no setUp)."""

    def test_validation(self):
        clock = Clock()
        for args in ((0, 10), (-1, 10), (3, 0), (3, -5)):
            with self.assertRaises(ValueError):
                TTLCache(args[0], args[1], clock)
        with self.assertRaises(ValueError):
            TTLCache(3, 10, clock).put("a", 1, ttl=0)

    def test_ttl_must_be_a_number_greater_than_zero(self):
        clock = Clock()
        for bad in (float("nan"), True, False):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    TTLCache(3, bad, clock)
                c = TTLCache(3, 10, clock)
                with self.assertRaises(ValueError):
                    c.put("a", 1, ttl=bad)
                self.assertNotIn("a", c)
        c = TTLCache(3, 0.5, clock)
        c.put("a", 1, ttl=2.5)
        self.assertEqual(c.get("a"), 1)

    def test_capacity_must_be_a_number_at_least_one(self):
        clock = Clock()
        for bad in (float("nan"), True, False, 0.5):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    TTLCache(bad, 10, clock)

    def test_capacity_one(self):
        c = TTLCache(1, 10, Clock())
        c.put("a", 1)
        c.put("b", 2)
        self.assertNotIn("a", c)
        self.assertEqual(c.get("b"), 2)


if __name__ == "__main__":
    unittest.main()
