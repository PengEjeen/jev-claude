import unittest

from sched.plan import makespan, schedule
from sched.task import Task


class PlanTest(unittest.TestCase):
    def test_chain_and_parallel(self):
        tasks = [Task("a", 2), Task("b", 3, ("a",)), Task("c", 1, ("a",)), Task("d", 1, ("b", "c"))]
        self.assertEqual(schedule(tasks),
                         {"a": (0, 2), "b": (2, 5), "c": (2, 3), "d": (5, 6)})
        self.assertEqual(makespan(tasks), 6)

    def test_independent_tasks_start_together(self):
        self.assertEqual(schedule([Task("x", 4), Task("y", 7)]), {"x": (0, 4), "y": (0, 7)})

    def test_empty(self):
        self.assertEqual(schedule([]), {})
        self.assertEqual(makespan([]), 0)

    def test_cycle_propagates(self):
        with self.assertRaises(ValueError):
            schedule([Task("a", 1, ("a",))])


if __name__ == "__main__":
    unittest.main()
