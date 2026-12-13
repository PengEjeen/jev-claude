import unittest

from logstats.aggregate import by_path
from logstats.parse import parse_duration, parse_log


class FractionalDurationTest(unittest.TestCase):
    def test_fractional_seconds(self):
        self.assertEqual(parse_duration("1.5s"), 1500.0)
        self.assertEqual(parse_duration("0.25s"), 250.0)
        self.assertEqual(parse_duration("10.0s"), 10000.0)

    def test_fractional_milliseconds(self):
        self.assertEqual(parse_duration("12.5ms"), 12.5)
        self.assertEqual(parse_duration("0.5ms"), 0.5)

    def test_whole_numbers_unchanged(self):
        self.assertEqual(parse_duration("250ms"), 250.0)
        self.assertEqual(parse_duration("3s"), 3000.0)

    def test_malformed(self):
        for bad in ("1.s", ".5s", "1.5", "1.5.2s", "s", "1,5s", "5 s", "x5s", "5sx", "1.5m"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    parse_duration(bad)

    def test_nothing_before_or_after_the_unit(self):
        for bad in ("1.5s\n", "1.5s ", " 1.5s", "250ms\n", "250ms\t"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    parse_duration(bad)

    def test_report_numbers(self):
        log = "\n".join([
            "t GET /search 200 120.5ms",
            "t GET /search 200 1.5s",
            "t GET /search 500 0.75s",
            "t GET /home 200 8ms",
        ])
        stats = by_path(parse_log(log))
        s = stats["/search"]
        self.assertEqual((s.count, s.p50, s.p95, s.max_ms, s.errors), (3, 750.0, 1500.0, 1500.0, 1))
        self.assertEqual(stats["/home"].max_ms, 8.0)

    def test_fields_separated_by_one_or_more_spaces(self):
        text = "t1  GET /a   200  1.5s\n\n   \n  t2 GET  /b 500 2ms  \n"
        records = parse_log(text)
        self.assertEqual([(r.ts, r.method, r.path, r.status, r.ms) for r in records],
                         [("t1", "GET", "/a", 200, 1500.0), ("t2", "GET", "/b", 500, 2.0)])


import unittest

from logstats.parse import parse_duration, parse_line, parse_log
from logstats.records import Record


class VisibleParseTest(unittest.TestCase):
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




import unittest

from logstats.percentile import percentile


class VisiblePercentileTest(unittest.TestCase):
    def test_nearest_rank(self):
        data = list(range(1, 101))
        self.assertEqual(percentile(data, 50), 50)
        self.assertEqual(percentile(data, 95), 95)
        self.assertEqual(percentile(data, 100), 100)

    def test_small_lists(self):
        self.assertEqual(percentile([7], 95), 7)
        self.assertEqual(percentile([3, 1, 2], 50), 2)
        self.assertEqual(percentile([1, 2, 3, 4], 50), 2)

    def test_errors(self):
        with self.assertRaises(ValueError):
            percentile([], 50)
        with self.assertRaises(ValueError):
            percentile([1], 0)




import unittest

from logstats.aggregate import by_path
from logstats.parse import parse_log
from logstats.render import render

LOG = "\n".join([
    "t GET /a 200 100ms",
    "t GET /a 200 300ms",
    "t GET /a 503 200ms",
    "t GET /b 200 2s",
])


class VisibleAggregateTest(unittest.TestCase):
    def test_by_path(self):
        stats = by_path(parse_log(LOG))
        self.assertEqual(list(stats), ["/a", "/b"])
        a = stats["/a"]
        self.assertEqual((a.count, a.p50, a.p95, a.max_ms, a.errors), (3, 200.0, 300.0, 300.0, 1))
        self.assertEqual(stats["/b"].max_ms, 2000.0)

    def test_render(self):
        out = render(by_path(parse_log(LOG))).split("\n")
        self.assertEqual(len(out), 3)
        self.assertTrue(out[1].startswith("/a"))
        self.assertIn("2000.0", out[2])



