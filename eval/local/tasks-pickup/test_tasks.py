"""Exercise the benchmark fixture entirely locally, without Claude or a listening socket."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


TASK = Path(__file__).with_name("w1-bookshop-pickup")


class PickupFixture(unittest.TestCase):
    def grade(self, reference=False):
        with tempfile.TemporaryDirectory() as work:
            parts = ("workspace", "reference", "hidden") if reference else ("workspace", "hidden")
            for part in parts:
                shutil.copytree(TASK / part, work, dirs_exist_ok=True)
            spec = json.loads((TASK / "task.json").read_text(encoding="utf-8"))
            return subprocess.run(spec["test_cmd"], cwd=work, timeout=spec["test_timeout_s"],
                                  capture_output=True, text=True)

    def test_starter_fails_on_missing_pickup_features(self):
        result = self.grade()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("404 != 201", result.stderr)
        self.assertNotIn("\nERROR:", result.stderr)
        self.assertIn("JEV_INTEGRATION_TESTS=0/3", result.stdout)
        self.assertIn("test_catalog_cart_and_admin_remain_available (__main__.ExistingRoutes) ... ok", result.stderr)

    def test_reference_passes_every_acceptance_check(self):
        result = self.grade(reference=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("JEV_INTEGRATION_TESTS=3/3", result.stdout)
