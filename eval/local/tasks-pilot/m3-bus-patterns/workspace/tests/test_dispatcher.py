import unittest

from bus.dispatcher import Dispatcher
from bus.events import Event


class DispatcherTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
