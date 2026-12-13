import unittest

from ledger.entries import Entry, parse_line, parse_lines


class EntryTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
