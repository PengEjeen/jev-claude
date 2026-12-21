import unittest

from sched.graph import order
from sched.plan import makespan, schedule
from sched.task import Task


class SoftDependencyTest(unittest.TestCase):
    def test_default_is_empty(self):
        self.assertEqual(Task("a", 1).after, ())
        self.assertEqual(Task("a", 1, ("b",)).deps, ("b",))

    def test_after_orders_tasks_when_present(self):
        tasks = [Task("a", 1, after=("z",)), Task("z", 1)]
        self.assertEqual(order(tasks), ["z", "a"])

    def test_after_ignored_when_absent(self):
        tasks = [Task("b", 2, after=("ghost",)), Task("a", 1)]
        self.assertEqual(order(tasks), ["a", "b"])
        self.assertEqual(schedule(tasks), {"a": (0, 1), "b": (0, 2)})

    def test_hard_dependency_on_unknown_still_fails(self):
        with self.assertRaises(ValueError):
            order([Task("a", 1, deps=("ghost",), after=("ghost",))])

    def test_timing_uses_soft_dependencies(self):
        tasks = [Task("a", 2), Task("b", 3), Task("c", 1, deps=("a",), after=("b",))]
        self.assertEqual(schedule(tasks), {"a": (0, 2), "b": (0, 3), "c": (3, 4)})
        self.assertEqual(makespan(tasks), 4)

    def test_soft_only_later_than_hard(self):
        tasks = [Task("a", 5), Task("b", 1), Task("c", 1, deps=("b",), after=("a",))]
        self.assertEqual(schedule(tasks)["c"], (5, 6))

    def test_soft_cycle_is_an_error(self):
        with self.assertRaises(ValueError):
            order([Task("a", 1, after=("b",)), Task("b", 1, deps=("a",))])
        with self.assertRaises(ValueError):
            schedule([Task("a", 1, after=("b",)), Task("b", 1, after=("a",))])

    def test_self_after_is_a_cycle(self):
        with self.assertRaises(ValueError):
            order([Task("a", 1, after=("a",))])

    def test_soft_cycle_through_missing_task_is_fine(self):
        tasks = [Task("a", 1, after=("x",)), Task("b", 1, after=("a",))]
        self.assertEqual(order(tasks), ["a", "b"])

    def test_tie_break_still_smallest_id(self):
        tasks = [Task("b", 1, after=("a",)), Task("c", 1), Task("a", 1)]
        self.assertEqual(order(tasks), ["a", "b", "c"])


import unittest

from sched.graph import order
from sched.task import Task


class VisibleOrderTest(unittest.TestCase):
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




import unittest

from sched.plan import makespan, schedule
from sched.task import Task


class VisiblePlanTest(unittest.TestCase):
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



