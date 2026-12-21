"""Check the CooperBench-derived fixture locally, without Claude."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


# keep the caller PYTHONPATH: a ROS pytest plugin there aborted per-file collection isolation
ENV = {"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin:/usr/local/bin", "PYTHONPATH": os.environ.get("PYTHONPATH", "")}
TASK = Path(__file__).resolve().parent / "c1-dirty-equals-validators"


class CoopFixture(unittest.TestCase):
    def work(self, parts):
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work, True)
        for part in parts:
            shutil.copytree(TASK / part, work, dirs_exist_ok=True)
        return work

    def grade(self, parts):
        spec = json.loads((TASK / "task.json").read_text(encoding="utf-8"))
        return subprocess.run(spec["test_cmd"], cwd=self.work(parts), timeout=spec["test_timeout_s"],
                              capture_output=True, text=True,
                              env=ENV)

    def test_starter_passes_existing_tests(self):
        # hidden overlay absent: the original tests/test_other.py only
        result = self.grade(("workspace",))
        self.assertEqual(result.returncode, 0, result.stdout[-2000:])

    def test_starter_fails_hidden_tests(self):
        result = self.grade(("workspace", "hidden"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ImportError", result.stdout + result.stderr)
        self.assertIn("JEV_INTEGRATION_TESTS=0/", result.stdout)

    def test_reference_passes_everything(self):
        result = self.grade(("workspace", "reference", "hidden"))
        self.assertEqual(result.returncode, 0, result.stdout[-2000:])
        counts = re.findall(r"^FEATURE_TESTS (\w+)=(\d+)/(\d+)$", result.stdout, re.M)
        self.assertEqual([c[0] for c in counts], ["color", "credit_card", "hash", "ip"])
        self.assertTrue(all(p == t and int(t) > 0 for _, p, t in counts), counts)

    def test_one_missing_feature_fails_only_its_file(self):
        work = self.work(("workspace", "reference", "hidden"))
        init = Path(work, "dirty_equals/__init__.py")
        text = init.read_text(encoding="utf-8").replace("IsHash, ", "").replace("    'IsHash',\n", "")
        init.write_text(text, encoding="utf-8")
        spec = json.loads((TASK / "task.json").read_text(encoding="utf-8"))
        out = subprocess.run(spec["test_cmd"], cwd=work, capture_output=True, text=True,
                             env=ENV).stdout
        self.assertIn("FEATURE_TESTS hash=0/", out, out[-1500:])
        for name in ("color", "credit_card", "ip"):
            m = re.search(r"^FEATURE_TESTS %s=(\d+)/(\d+)$" % name, out, re.M)
            self.assertTrue(m and m.group(1) == m.group(2) and int(m.group(2)) > 0, name)

    def test_prompt_is_neutral(self):
        text = (TASK / "prompt.md").read_text(encoding="utf-8").lower()
        for word in ("parallel", "agent", "delegat", "hidden", "split"):
            self.assertNotIn(word, text)

    def test_workspace_has_no_feature_content(self):
        ws = TASK / "workspace"
        for name in ("IsIP", "IsCreditCard", "IsHash", "IsColor"):
            self.assertEqual(subprocess.run(["grep", "-rl", name, str(ws)], capture_output=True).returncode, 1, name)
        self.assertFalse((ws / ".git").exists())
        self.assertTrue((ws / "LICENSE").is_file())


if __name__ == "__main__":
    unittest.main()
