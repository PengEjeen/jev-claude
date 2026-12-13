import unittest

from logstats.parse import parse_duration, parse_line, parse_log
from logstats.records import Record


class ParseTest(unittest.TestCase):
    def test_durations(self):
        self.assertEqual(parse_duration("250ms"), 250.0)
        self.assertEqual(parse_duration("2s"), 2000.0)
        self.assertEqual(parse_duration("0ms"), 0.0)

    def test_bad_durations(self):
        for bad in ("abc", "", "ms", "12"):
            with self.assertRaises(ValueError):
                parse_duration(bad)

    def test_line(self):
        self.assertEqual(parse_line("2024-03-05T10:15:30 GET /search 200 250ms"),
                         Record("2024-03-05T10:15:30", "GET", "/search", 200, 250.0))

    def test_bad_line(self):
        with self.assertRaises(ValueError):
            parse_line("too few fields")

    def test_log_skips_blank_lines(self):
        text = "t1 GET /a 200 1ms\n\n t2 GET /b 500 2s \n"
        self.assertEqual([r.path for r in parse_log(text)], ["/a", "/b"])


if __name__ == "__main__":
    unittest.main()
