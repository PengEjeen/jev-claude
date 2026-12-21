import unittest

from bus.dispatcher import Dispatcher
from bus.events import Event
from bus.registry import Registry


def recorder(log, tag):
    return lambda e: log.append(tag)


class PatternTest(unittest.TestCase):
    def setUp(self):
        self.d = Dispatcher()
        self.log = []

    def test_prefix_wildcard(self):
        self.d.subscribe("user.*", recorder(self.log, "u"))
        self.assertEqual(self.d.publish(Event("user.created")), 1)
        self.assertEqual(self.d.publish(Event("user.profile.updated")), 1)
        self.assertEqual(self.d.publish(Event("user")), 0)
        self.assertEqual(self.d.publish(Event("user.")), 0)
        self.assertEqual(self.d.publish(Event("users.created")), 0)
        self.assertEqual(self.d.publish(Event("admin.user.created")), 0)
        self.assertEqual(self.log, ["u", "u"])

    def test_star_matches_everything(self):
        self.d.subscribe("*", recorder(self.log, "all"))
        self.assertEqual(self.d.publish(Event("a")), 1)
        self.assertEqual(self.d.publish(Event("a.b.c")), 1)

    def test_exact_and_wildcard_both_run(self):
        self.d.subscribe("user.created", recorder(self.log, "exact"))
        self.d.subscribe("user.*", recorder(self.log, "wild"))
        self.assertEqual(self.d.publish(Event("user.created")), 2)
        self.assertEqual(self.log, ["exact", "wild"])

    def test_bad_patterns(self):
        for bad in ("a*b", "*.x", "user.**", "us*", "a.*.b", "", "**"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    self.d.subscribe(bad, lambda e: None)

    def test_registry_lookup_with_wildcards(self):
        r = Registry()
        f = lambda e: None
        r.add("a.*", f)
        self.assertEqual(r.handlers_for("a.b"), [f])
        self.assertEqual(r.handlers_for("a"), [])


class PriorityTest(unittest.TestCase):
    def setUp(self):
        self.d = Dispatcher()
        self.log = []

    def test_higher_priority_first_ties_by_subscription(self):
        self.d.subscribe("e", recorder(self.log, "low"), priority=-1)
        self.d.subscribe("e", recorder(self.log, "mid1"))
        self.d.subscribe("e", recorder(self.log, "high"), priority=10)
        self.d.subscribe("e", recorder(self.log, "mid2"), priority=0)
        self.d.publish(Event("e"))
        self.assertEqual(self.log, ["high", "mid1", "mid2", "low"])

    def test_priority_across_exact_and_wildcard(self):
        self.d.subscribe("a.*", recorder(self.log, "wild"), priority=5)
        self.d.subscribe("a.b", recorder(self.log, "exact"))
        self.d.publish(Event("a.b"))
        self.assertEqual(self.log, ["wild", "exact"])


class UnsubscribeTest(unittest.TestCase):
    def setUp(self):
        self.d = Dispatcher()
        self.log = []

    def test_token_unsubscribe(self):
        t1 = self.d.subscribe("e", recorder(self.log, "one"))
        t2 = self.d.subscribe("e", recorder(self.log, "two"))
        self.assertIsNotNone(t1)
        self.assertNotEqual(t1, t2)
        self.assertTrue(self.d.unsubscribe(t1))
        self.assertFalse(self.d.unsubscribe(t1))
        self.assertEqual(self.d.publish(Event("e")), 1)
        self.assertEqual(self.log, ["two"])

    def test_same_handler_twice_is_called_twice_and_removed_separately(self):
        h = recorder(self.log, "h")
        t1 = self.d.subscribe("e", h)
        self.d.subscribe("e", h)
        self.assertEqual(self.d.publish(Event("e")), 2)
        self.d.unsubscribe(t1)
        self.assertEqual(self.d.publish(Event("e")), 1)

    def test_unknown_token(self):
        self.assertFalse(self.d.unsubscribe(object()))
        self.assertFalse(self.d.unsubscribe(None))

    def test_token_is_a_non_none_hashable_value(self):
        tokens = [self.d.subscribe("e", recorder(self.log, str(i))) for i in range(5)]
        for t in tokens:
            self.assertIsNotNone(t)
            hash(t)
        self.assertEqual(len(set(tokens)), 5)

    def test_token_is_only_valid_for_its_own_dispatcher(self):
        other, other_log = Dispatcher(), []
        mine = self.d.subscribe("e", recorder(self.log, "mine"))
        theirs = other.subscribe("e", recorder(other_log, "theirs"))
        self.assertNotEqual(mine, theirs)
        self.assertFalse(other.unsubscribe(mine))
        self.assertFalse(self.d.unsubscribe(theirs))
        self.assertEqual(self.d.publish(Event("e")), 1)
        self.assertEqual(other.publish(Event("e")), 1)
        self.assertTrue(other.unsubscribe(theirs))
        self.assertTrue(self.d.unsubscribe(mine))

    def test_keyword_arguments(self):
        t = self.d.subscribe(pattern="a.*", handler=recorder(self.log, "kw"), priority=3)
        self.d.subscribe(pattern="a.b", handler=recorder(self.log, "plain"))
        self.assertEqual(self.d.publish(Event("a.b")), 2)
        self.assertEqual(self.log, ["kw", "plain"])
        self.assertTrue(self.d.unsubscribe(t))
        with self.assertRaises(ValueError):
            self.d.subscribe(pattern="a*b", handler=lambda e: None)

    def test_old_name_keyword_is_an_alias_for_pattern(self):
        t = self.d.subscribe(name="a.*", handler=recorder(self.log, "old"), priority=1)
        self.d.subscribe(name="a.b", handler=recorder(self.log, "exact"))
        self.assertEqual(self.d.publish(Event("a.b")), 2)
        self.assertEqual(self.log, ["old", "exact"])
        self.assertTrue(self.d.unsubscribe(t))
        with self.assertRaises(ValueError):
            self.d.subscribe(name="a*b", handler=lambda e: None)

    def test_pattern_and_name_together_is_type_error(self):
        with self.assertRaises(TypeError):
            self.d.subscribe(pattern="a", name="a", handler=lambda e: None)
        with self.assertRaises(TypeError):
            self.d.subscribe("a", lambda e: None, name="a")
        self.assertEqual(self.d.publish(Event("a")), 0)

    def test_handlers_fixed_when_publish_starts(self):
        tokens = []

        def first(e):
            self.log.append("first")
            self.d.unsubscribe(tokens[1])
            self.d.subscribe("e", recorder(self.log, "late"))

        tokens.append(self.d.subscribe("e", first))
        tokens.append(self.d.subscribe("e", recorder(self.log, "second")))
        self.assertEqual(self.d.publish(Event("e")), 2)
        self.assertEqual(self.log, ["first", "second"])
        self.log.clear()
        self.assertEqual(self.d.publish(Event("e")), 2)
        self.assertEqual(self.log, ["first", "late"])


import unittest

from bus.registry import Registry


def h1(e):
    pass


def h2(e):
    pass


class VisibleRegistryTest(unittest.TestCase):
    def test_add_and_lookup_in_order(self):
        r = Registry()
        r.add("a", h1)
        r.add("a", h2)
        r.add("b", h1)
        self.assertEqual(r.handlers_for("a"), [h1, h2])
        self.assertEqual(r.handlers_for("b"), [h1])
        self.assertEqual(r.handlers_for("c"), [])

    def test_remove(self):
        r = Registry()
        r.add("a", h1)
        self.assertTrue(r.remove("a", h1))
        self.assertFalse(r.remove("a", h1))
        self.assertEqual(r.handlers_for("a"), [])




import unittest

from bus.dispatcher import Dispatcher
from bus.events import Event


class VisibleDispatcherTest(unittest.TestCase):
    def test_publish_calls_handlers_in_subscription_order(self):
        d, seen = Dispatcher(), []
        d.subscribe("x", lambda e: seen.append(("first", e.payload)))
        d.subscribe("x", lambda e: seen.append(("second", e.payload)))
        n = d.publish(Event("x", {"k": 1}))
        self.assertEqual(n, 2)
        self.assertEqual(seen, [("first", {"k": 1}), ("second", {"k": 1})])

    def test_other_names_not_called(self):
        d, seen = Dispatcher(), []
        d.subscribe("x", seen.append)
        self.assertEqual(d.publish(Event("y")), 0)
        self.assertEqual(seen, [])

    def test_handler_receives_event(self):
        d, seen = Dispatcher(), []
        d.subscribe("x", seen.append)
        ev = Event("x", {"a": 2})
        d.publish(ev)
        self.assertIs(seen[0], ev)



