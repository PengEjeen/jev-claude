import unittest
from datetime import date

from util import dates


class DatesTest(unittest.TestCase):
    def test_add_days(self):
        self.assertEqual(dates.add_days(date(2024, 2, 28), 2), date(2024, 3, 1))

    def test_is_weekend(self):
        self.assertTrue(dates.is_weekend(date(2024, 3, 9)))
        self.assertFalse(dates.is_weekend(date(2024, 3, 8)))

    def test_same_week_midweek(self):
        self.assertTrue(dates.same_week(date(2024, 3, 5), date(2024, 3, 7)))

    def test_weeks_between_same_weekday(self):
        self.assertEqual(dates.weeks_between(date(2024, 3, 6), date(2024, 3, 20)), 2)


if __name__ == "__main__":
    unittest.main()
