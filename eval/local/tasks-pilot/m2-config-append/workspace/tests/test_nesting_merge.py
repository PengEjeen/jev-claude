import unittest

from cfg.merge import deep_merge
from cfg.nesting import nest


class NestTest(unittest.TestCase):
    def test_dotted(self):
        self.assertEqual(nest([("db.host", "h"), ("db.port", "1"), ("name", "n")]),
                         {"db": {"host": "h", "port": "1"}, "name": "n"})

    def test_later_wins(self):
        self.assertEqual(nest([("a", "1"), ("a", "2")]), {"a": "2"})

    def test_section_replaces_scalar(self):
        self.assertEqual(nest([("a", "1"), ("a.b", "2")]), {"a": {"b": "2"}})

    def test_bad_key(self):
        for bad in ("a..b", ".a", "a."):
            with self.assertRaises(ValueError):
                nest([(bad, "x")])


class MergeTest(unittest.TestCase):
    def test_recursive(self):
        self.assertEqual(deep_merge({"a": {"x": "1", "y": "2"}}, {"a": {"y": "3"}, "b": "4"}),
                         {"a": {"x": "1", "y": "3"}, "b": "4"})

    def test_inputs_untouched(self):
        base, over = {"a": {"x": "1"}}, {"a": {"y": "2"}}
        deep_merge(base, over)
        self.assertEqual(base, {"a": {"x": "1"}})
        self.assertEqual(over, {"a": {"y": "2"}})


if __name__ == "__main__":
    unittest.main()
