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


class AggregateTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
