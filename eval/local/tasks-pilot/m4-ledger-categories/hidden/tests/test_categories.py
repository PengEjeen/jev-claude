import unittest
from collections import namedtuple

from ledger.entries import Entry, parse_line, parse_lines
from ledger.report import render
from ledger import summary

CAT_TEXT = "\n".join([
    "2024-01-05,Coffee,-3.50,Food",
    "2024-01-06,Lunch,-9.00, food ",
    "2024-01-07,Train,-2.75,Travel",
    "2024-01-20,Salary,1000,",
    "2024-02-02,Gift,-5",
])


Row = namedtuple("Row", "date description cents")  # an entry-like object with no category


class EntryShapeTest(unittest.TestCase):
    def test_category_is_the_fourth_positional_parameter_with_default_none(self):
        self.assertEqual(Entry("2024-01-05", "A", 100, "x").category, "x")
        self.assertEqual(Entry("2024-01-05", "A", 100, category="y").category, "y")
        self.assertIsNone(Entry("2024-01-05", "A", 100).category)
        e = Entry(date="2024-01-05", description="A", cents=100, category="z")
        self.assertEqual((e.date, e.description, e.cents, e.category), ("2024-01-05", "A", 100, "z"))
        self.assertEqual(e, Entry("2024-01-05", "A", 100, "z"))
        self.assertEqual(Entry("2024-01-05", "A", 100, None), Entry("2024-01-05", "A", 100))

    def test_entry_like_objects_without_category_count_as_uncategorized(self):
        rows = [Row("2024-01-05", "Coffee", -350), Row("2024-01-06", "Tea", -100)]
        self.assertEqual(summary.by_category(rows), {"uncategorized": -450})
        self.assertEqual(render(rows), "\n".join([
            "2024-01-05 Coffee           -3.50",
            "2024-01-06 Tea              -1.00",
            "Balance: -4.50",
        ]))
        mixed = rows + [Entry("2024-01-07", "Bus", -200, "travel")]
        self.assertEqual(summary.by_category(mixed), {"uncategorized": -450, "travel": -200})
        self.assertEqual(render(mixed).split("\n")[-3:],
                         ["By category:", "  travel: -2.00", "  uncategorized: -4.50"])

    def test_tuples_and_lists_of_entries_render_the_same(self):
        entries = parse_lines("2024-01-05,A,1\n2024-01-06,B,2,x")
        self.assertEqual(render(tuple(entries)), render(list(entries)))


class CategoryParseTest(unittest.TestCase):
    def test_fourth_column(self):
        e = parse_line("2024-01-05,Coffee,-3.50,Food")
        self.assertEqual((e.description, e.cents, e.category), ("Coffee", -350, "food"))

    def test_normalised(self):
        self.assertEqual(parse_line("2024-01-05,A,1,  TRAVEL ").category, "travel")

    def test_blank_or_missing_is_none(self):
        self.assertIsNone(parse_line("2024-01-05,A,1,").category)
        self.assertIsNone(parse_line("2024-01-05,A,1,   ").category)
        self.assertIsNone(parse_line("2024-01-05,A,1").category)

    def test_default_field_and_equality(self):
        self.assertEqual(Entry("2024-01-05", "A", 100), parse_line("2024-01-05,A,1"))
        self.assertEqual(Entry("2024-01-05", "A", 100, "x"), parse_line("2024-01-05,A,1,X"))

    def test_too_many_fields(self):
        with self.assertRaises(ValueError):
            parse_line("2024-01-05,A,1,food,extra")

    def test_parse_lines(self):
        self.assertEqual([e.category for e in parse_lines(CAT_TEXT)],
                         ["food", "food", "travel", None, None])


class CategorySummaryTest(unittest.TestCase):
    def test_by_category(self):
        self.assertEqual(summary.by_category(parse_lines(CAT_TEXT)),
                         {"food": -1250, "travel": -275, "uncategorized": 99500})

    def test_by_category_empty(self):
        self.assertEqual(summary.by_category([]), {})

    def test_literal_uncategorized_merges(self):
        got = summary.by_category(parse_lines("2024-01-01,A,1,uncategorized\n2024-01-02,B,2"))
        self.assertEqual(got, {"uncategorized": 300})


class CategoryRenderTest(unittest.TestCase):
    def test_render_with_categories(self):
        self.assertEqual(render(parse_lines(CAT_TEXT)), "\n".join([
            "2024-01-05 Coffee           -3.50",
            "2024-01-06 Lunch            -9.00",
            "2024-01-07 Train            -2.75",
            "2024-01-20 Salary         1000.00",
            "2024-02-02 Gift             -5.00",
            "Balance: 979.75",
            "By category:",
            "  food: -12.50",
            "  travel: -2.75",
            "  uncategorized: 995.00",
        ]))

    def test_render_without_categories_unchanged(self):
        self.assertEqual(render(parse_lines("2024-01-05,Coffee,-3.50")),
                         "2024-01-05 Coffee           -3.50\nBalance: -3.50")

    def test_uncategorized_last_even_when_alphabetically_early(self):
        text = "2024-01-01,A,1\n2024-01-02,B,2,zoo\n2024-01-03,C,3,apple"
        self.assertEqual(render(parse_lines(text)).split("\n")[-3:],
                         ["  apple: 3.00", "  zoo: 2.00", "  uncategorized: 1.00"])


import unittest

from ledger.money import format_cents, parse_amount


class VisibleMoneyTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_amount("12.50"), 1250)
        self.assertEqual(parse_amount("-3.5"), -350)
        self.assertEqual(parse_amount("7"), 700)
        self.assertEqual(parse_amount(" 0.05 "), 5)

    def test_parse_rejects_junk(self):
        for bad in ("", "1.234", "abc", "1,5", "--1"):
            with self.assertRaises(ValueError):
                parse_amount(bad)

    def test_format(self):
        self.assertEqual(format_cents(1250), "12.50")
        self.assertEqual(format_cents(-5), "-0.05")
        self.assertEqual(format_cents(0), "0.00")




import unittest

from ledger.entries import Entry, parse_line, parse_lines


class VisibleEntryTest(unittest.TestCase):
    def test_parse_line(self):
        self.assertEqual(parse_line("2024-01-05, Coffee ,-3.50"), Entry("2024-01-05", "Coffee", -350))

    def test_wrong_field_count(self):
        for bad in ("2024-01-05,Coffee", "2024-01-05"):
            with self.assertRaises(ValueError):
                parse_line(bad)

    def test_bad_date_and_description(self):
        with self.assertRaises(ValueError):
            parse_line("05/01/2024,Coffee,1")
        with self.assertRaises(ValueError):
            parse_line("2024-01-05, ,1")

    def test_parse_lines_skips_blanks(self):
        got = parse_lines("2024-01-05,A,1\n\n  \n2024-02-01,B,2\n")
        self.assertEqual([e.description for e in got], ["A", "B"])




import unittest

from ledger.entries import parse_lines
from ledger.report import render
from ledger.summary import balance, by_month

TEXT = "2024-01-05,Coffee,-3.50\n2024-01-20,Salary,1000\n2024-02-02,Books,-12.25"


class VisibleSummaryTest(unittest.TestCase):
    def test_balance(self):
        self.assertEqual(balance(parse_lines(TEXT)), 98425)
        self.assertEqual(balance([]), 0)

    def test_by_month(self):
        self.assertEqual(by_month(parse_lines(TEXT)), {"2024-01": 99650, "2024-02": -1225})
        self.assertEqual(list(by_month(reversed(parse_lines(TEXT)))), ["2024-01", "2024-02"])

    def test_render(self):
        self.assertEqual(render(parse_lines(TEXT)), "\n".join([
            "2024-01-05 Coffee           -3.50",
            "2024-01-20 Salary         1000.00",
            "2024-02-02 Books           -12.25",
            "Balance: 984.25",
        ]))

    def test_render_empty(self):
        self.assertEqual(render([]), "Balance: 0.00")



