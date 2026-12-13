import unittest

from sched.graph import order
from sched.task import Task


class OrderTest(unittest.TestCase):
    def test_dependencies_first(self):
        tasks = [Task("c", 1, ("b",)), Task("b", 1, ("a",)), Task("a", 1)]
        self.assertEqual(order(tasks), ["a", "b", "c"])

    def test_ties_by_smallest_id(self):
        tasks = [Task("z", 1), Task("m", 1), Task("a", 1, ("z",))]
        self.assertEqual(order(tasks), ["m", "z", "a"])

    def test_cycle(self):
        with self.assertRaises(ValueError):
            order([Task("a", 1, ("b",)), Task("b", 1, ("a",))])

    def test_unknown_dependency(self):
        with self.assertRaises(ValueError):
            order([Task("a", 1, ("nope",))])

    def test_duplicate_ids(self):
        with self.assertRaises(ValueError):
            order([Task("a", 1), Task("a", 2)])

    def test_empty(self):
        self.assertEqual(order([]), [])


if __name__ == "__main__":
    unittest.main()
