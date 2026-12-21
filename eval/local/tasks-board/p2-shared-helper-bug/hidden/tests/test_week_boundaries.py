import ast
import os
import unittest
from datetime import date

from planning.horizon import describe, weeks_left
from tasks.due import due_this_week
from timesheets.weekly import busiest_week, hours_per_week
from util import dates

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEATURES = ["timesheets/weekly.py", "tasks/due.py", "planning/horizon.py"]
CALENDAR_ATTRS = {"weekday", "isoweekday", "isocalendar"}
CALENDAR_FORMATS = ("%w", "%u", "%W", "%U", "%a", "%A")

MON = date(2024, 3, 4)
SUN = date(2024, 3, 10)


class HelperTest(unittest.TestCase):
    def test_week_start_every_day(self):
        for offset in range(7):
            d = date(2024, 3, 4 + offset)
            self.assertEqual(dates.week_start(d), MON, d)
        self.assertEqual(dates.week_start(date(2024, 3, 11)), date(2024, 3, 11))

    def test_week_start_across_month_and_year(self):
        self.assertEqual(dates.week_start(date(2024, 1, 1)), date(2024, 1, 1))
        self.assertEqual(dates.week_start(date(2023, 12, 31)), date(2023, 12, 25))
        self.assertEqual(dates.week_start(date(2024, 3, 1)), date(2024, 2, 26))

    def test_week_end_is_sunday(self):
        for offset in range(7):
            self.assertEqual(dates.week_end(date(2024, 3, 4 + offset)), SUN)

    def test_same_week_boundaries(self):
        self.assertTrue(dates.same_week(MON, SUN))
        self.assertFalse(dates.same_week(SUN, date(2024, 3, 11)))
        self.assertFalse(dates.same_week(date(2024, 3, 3), MON))

    def test_weeks_between(self):
        self.assertEqual(dates.weeks_between(SUN, date(2024, 3, 11)), 1)
        self.assertEqual(dates.weeks_between(MON, SUN), 0)
        self.assertEqual(dates.weeks_between(date(2024, 3, 3), MON), 1)
        self.assertEqual(dates.weeks_between(date(2024, 3, 11), SUN), -1)


class FeatureTest(unittest.TestCase):
    def test_sunday_hours_stay_in_their_week(self):
        entries = [
            {"day": MON, "hours": 8},
            {"day": SUN, "hours": 2},
            {"day": date(2024, 3, 11), "hours": 5},
        ]
        self.assertEqual(hours_per_week(entries), {MON: 10, date(2024, 3, 11): 5})
        self.assertEqual(busiest_week(entries), MON)

    def test_due_this_week_on_a_sunday(self):
        tasks = [
            {"name": "mon", "due": MON},
            {"name": "sun", "due": SUN},
            {"name": "next", "due": date(2024, 3, 11)},
            {"name": "prev", "due": date(2024, 3, 3)},
        ]
        self.assertEqual(due_this_week(tasks, SUN), ["mon", "sun"])
        self.assertEqual(due_this_week(tasks, MON), ["mon", "sun"])

    def test_weeks_left_from_a_sunday(self):
        self.assertEqual(weeks_left(date(2024, 3, 11), SUN), 1)
        self.assertEqual(weeks_left(date(2024, 3, 17), SUN), 1)
        self.assertEqual(weeks_left(date(2024, 3, 18), SUN), 2)
        self.assertEqual(weeks_left(SUN, MON), 0)
        self.assertEqual(describe(date(2024, 3, 11), SUN), "next week")


def _read_tree(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return ast.parse(f.read(), rel)


def _scan_files():
    # The feature modules plus any new module under util/; root-level files (such as an added test) are not scanned.
    yield from FEATURES
    for n in sorted(os.listdir(os.path.join(ROOT, "util"))):
        if n.endswith(".py") and n != "dates.py" and not n.startswith("test_"):
            yield os.path.join("util", n)


def _helper_names(tree):
    """Names bound to util.dates members, and aliases bound to the util.dates module."""
    members, modules = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            for a in node.names:
                if node.module == "util.dates":
                    members.add(a.asname or a.name)
                elif node.module == "util" and a.name == "dates":
                    modules.add(a.asname or a.name)
    return members, modules


class SingleFixTest(unittest.TestCase):
    def test_features_call_the_shared_helper(self):
        for rel in FEATURES:
            with self.subTest(rel):
                tree = _read_tree(rel)
                members, modules = _helper_names(tree)
                calls = 0
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue
                    f = node.func
                    if isinstance(f, ast.Name) and f.id in members:
                        calls += 1
                    elif (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                          and f.value.id in modules):
                        calls += 1
                self.assertGreaterEqual(calls, 1, "%s does not call util.dates" % rel)

    def test_no_module_reimplements_week_logic(self):
        for rel in _scan_files():
            with self.subTest(rel):
                for node in ast.walk(_read_tree(rel)):
                    if isinstance(node, ast.Attribute):
                        self.assertNotIn(node.attr, CALENDAR_ATTRS, "%s uses .%s" % (rel, node.attr))
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        for fmt in CALENDAR_FORMATS:
                            self.assertNotIn(fmt, node.value, "%s formats weekdays" % rel)

    def test_features_define_no_week_helpers_of_their_own(self):
        for rel in FEATURES:
            with self.subTest(rel):
                for node in ast.walk(_read_tree(rel)):
                    if isinstance(node, ast.FunctionDef):
                        self.assertNotIn("week_start", node.name)
                        self.assertNotIn("monday", node.name.lower())
                        self.assertNotIn("sunday", node.name.lower())


if __name__ == "__main__":
    unittest.main()
