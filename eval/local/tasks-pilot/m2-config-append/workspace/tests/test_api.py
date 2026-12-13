import unittest

from cfg.api import load


class LoadTest(unittest.TestCase):
    def test_single_layer(self):
        self.assertEqual(load("db.host = a\nmode = x"), {"db": {"host": "a"}, "mode": "x"})

    def test_layers_override(self):
        self.assertEqual(load("db.host = a\ndb.port = 1", "db.port = 2"),
                         {"db": {"host": "a", "port": "2"}})

    def test_no_layers(self):
        self.assertEqual(load(), {})


if __name__ == "__main__":
    unittest.main()
