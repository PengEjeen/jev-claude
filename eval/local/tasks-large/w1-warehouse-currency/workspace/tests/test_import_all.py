import importlib
import pkgutil
import unittest

import warehouse


class ImportAll(unittest.TestCase):
    def test_every_module_imports(self):
        names = [m.name for m in pkgutil.walk_packages(warehouse.__path__, "warehouse.")]
        self.assertGreater(len(names), 120)
        for name in names:
            importlib.import_module(name)
