import unittest
from datetime import date

from planning.horizon import describe, weeks_left
from tasks.due import due_this_week, overdue
from timesheets.weekly import busiest_week, hours_per_week


class FeaturesTest(unittest.TestCase):
    def test_hours_midweek(self):
        entries = [{"day": date(2024, 3, 5), "hours": 4}, {"day": date(2024, 3, 7), "hours": 3.5}]
        self.assertEqual(list(hours_per_week(entries).values()), [7.5])

    def test_busiest_none(self):
        self.assertIsNone(busiest_week([]))

    def test_due_midweek(self):
        tasks = [{"name": "a", "due": date(2024, 3, 8)}, {"name": "b", "due": date(2024, 3, 20)}]
        self.assertEqual(due_this_week(tasks, date(2024, 3, 6)), ["a"])

    def test_overdue(self):
        tasks = [{"name": "a", "due": date(2024, 3, 1)}, {"name": "b", "due": date(2024, 3, 9)}]
        self.assertEqual(overdue(tasks, date(2024, 3, 6)), ["a"])

    def test_weeks_left_never_negative(self):
        self.assertEqual(weeks_left(date(2024, 3, 1), date(2024, 3, 20)), 0)

    def test_describe_this_week(self):
        self.assertEqual(describe(date(2024, 3, 8), date(2024, 3, 6)), "this week")


if __name__ == "__main__":
    unittest.main()
