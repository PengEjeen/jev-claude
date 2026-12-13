import unittest

from cfg.api import load
from cfg.parser import parse


class AppendTest(unittest.TestCase):
    def test_within_one_layer(self):
        self.assertEqual(load("plugins += a\nplugins += b"), {"plugins": ["a", "b"]})

    def test_single_append_makes_a_list(self):
        self.assertEqual(load("plugins += a"), {"plugins": ["a"]})

    def test_no_spaces_needed(self):
        self.assertEqual(load("plugins+=a\nplugins+= b"), {"plugins": ["a", "b"]})

    def test_across_layers(self):
        self.assertEqual(load("plugins += a", "plugins += b", "plugins += c"),
                         {"plugins": ["a", "b", "c"]})

    def test_scalar_becomes_first_element(self):
        self.assertEqual(load("mode = fast", "mode += slow"), {"mode": ["fast", "slow"]})

    def test_plain_assignment_replaces_list(self):
        self.assertEqual(load("p += a\np += b", "p = z"), {"p": "z"})
        self.assertEqual(load("p += a\np = z\np += y"), {"p": ["z", "y"]})

    def test_dotted_key(self):
        self.assertEqual(load("db.hosts += h1", "db.hosts += h2\ndb.port = 1"),
                         {"db": {"hosts": ["h1", "h2"], "port": "1"}})

    def test_empty_value_is_appended(self):
        self.assertEqual(load("p += "), {"p": [""]})

    def test_value_containing_plus_equals(self):
        self.assertEqual(load("expr = a+=b"), {"expr": "a+=b"})

    def test_append_to_section_is_an_error(self):
        with self.assertRaises(ValueError):
            load("a.b = 1", "a += x")

    def test_missing_key_is_an_error(self):
        for bad in ("+= x", " += x", "a. += x"):
            with self.assertRaises(ValueError):
                load(bad)

    def test_loads_are_independent(self):
        first = load("p += a")
        first["p"].append("mutated")
        self.assertEqual(load("p += a"), {"p": ["a"]})

    def test_input_without_append_gives_exactly_the_old_result(self):
        # Expected values were produced by the original load() before the change.
        cases = [
            (("a.x = 1", "a = tmp\na.y = 2"), {"a": {"x": "1", "y": "2"}}),
            (("a.x = 1", "a = tmp"), {"a": "tmp"}),
            (("a = 1", "a.b = 2"), {"a": {"b": "2"}}),
            (("a.x = 1\na = tmp\na.y = 2",), {"a": {"y": "2"}}),
            (("a.x = 1", "a.y = 2", "a = z\na.w = 3"),
             {"a": {"x": "1", "y": "2", "w": "3"}}),
            (("a.b.c = 1", "a.b = s\na.b.d = 2"), {"a": {"b": {"c": "1", "d": "2"}}}),
            (("a.b.c = 1\na.d = 2", "a.b = s\na.b.d = 2\na.e = 3"),
             {"a": {"b": {"c": "1", "d": "2"}, "d": "2", "e": "3"}}),
            (("k = 1", "k = 2", "k = 3"), {"k": "3"}),
            (("# c\n\nurl = http://h/?x=a+b\nexpr = a+b", "expr = c=d"),
             {"url": "http://h/?x=a+b", "expr": "c=d"}),
            (("a+b = 1", "a + b = 2"), {"a+b": "1", "a + b": "2"}),
            (("a+ = 1",), {"a+": "1"}),
            (("x.y = 1", "x = s\nx.z = 2", "x.q = 3"),
             {"x": {"y": "1", "z": "2", "q": "3"}}),
            (("a = 1\na.b = 2\na = 3",), {"a": "3"}),
            (("a.b = 1", "a.b.c = 2"), {"a": {"b": {"c": "2"}}}),
        ]
        for layers, expected in cases:
            with self.subTest(layers):
                self.assertEqual(load(*layers), expected)

    def test_parse_of_plain_text_unchanged(self):
        self.assertEqual(parse("a = 1\n# c\nb=2"), [("a", "1"), ("b", "2")])


import unittest

from cfg.parser import parse


class VisibleParserTest(unittest.TestCase):
    def test_pairs(self):
        self.assertEqual(parse("a = 1\nb=2"), [("a", "1"), ("b", "2")])

    def test_comments_and_blanks(self):
        self.assertEqual(parse("# note\n\n  \nx = y\n  # more"), [("x", "y")])

    def test_value_may_contain_equals(self):
        self.assertEqual(parse("url = http://h/?a=b"), [("url", "http://h/?a=b")])

    def test_missing_equals(self):
        with self.assertRaises(ValueError):
            parse("just words")

    def test_empty_key(self):
        with self.assertRaises(ValueError):
            parse("= 3")




import unittest

from cfg.merge import deep_merge
from cfg.nesting import nest


class VisibleNestTest(unittest.TestCase):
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


class VisibleMergeTest(unittest.TestCase):
    def test_recursive(self):
        self.assertEqual(deep_merge({"a": {"x": "1", "y": "2"}}, {"a": {"y": "3"}, "b": "4"}),
                         {"a": {"x": "1", "y": "3"}, "b": "4"})

    def test_inputs_untouched(self):
        base, over = {"a": {"x": "1"}}, {"a": {"y": "2"}}
        deep_merge(base, over)
        self.assertEqual(base, {"a": {"x": "1"}})
        self.assertEqual(over, {"a": {"y": "2"}})




import unittest

from cfg.api import load


class VisibleLoadTest(unittest.TestCase):
    def test_single_layer(self):
        self.assertEqual(load("db.host = a\nmode = x"), {"db": {"host": "a"}, "mode": "x"})

    def test_layers_override(self):
        self.assertEqual(load("db.host = a\ndb.port = 1", "db.port = 2"),
                         {"db": {"host": "a", "port": "2"}})

    def test_no_layers(self):
        self.assertEqual(load(), {})



