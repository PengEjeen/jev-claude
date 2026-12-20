"""Exercise the large benchmark fixture locally, without Claude."""
import filecmp
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
PACKAGES = ("inventory", "orders", "billing", "shipping", "returns", "reporting")


def chars(path):
    return sum(len(p.read_text(encoding="utf-8")) for p in path.rglob("*.py"))


class Checks:
    """Fixture checks shared by the large tasks; a subclass sets TASK, GENERATOR and INTEGRATION."""
    INTEGRATION = 3

    INTEGRATION = 3

    def work(self, parts):
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work, True)
        for part in parts:
            shutil.copytree(self.TASK / part, work, dirs_exist_ok=True)
        return work

    def run_cmd(self, cmd, work, timeout=120):
        return subprocess.run(cmd, cwd=work, timeout=timeout, capture_output=True, text=True,
                              env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})

    def grade(self, reference=False):
        work = self.work(("workspace", "reference", "hidden") if reference else ("workspace", "hidden"))
        spec = json.loads((self.TASK / "task.json").read_text(encoding="utf-8"))
        return self.run_cmd(spec["test_cmd"], work, spec["test_timeout_s"])

    def test_starter_passes_its_own_tests(self):
        work = self.work(("workspace",))
        result = self.run_cmd([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."], work)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_starter_fails_acceptance(self):
        result = self.grade()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("JEV_INTEGRATION_TESTS=0/3", result.stdout)

    def test_reference_passes_acceptance(self):
        result = self.grade(reference=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("JEV_INTEGRATION_TESTS=3/3", result.stdout)

    def test_workspace_size_thresholds(self):
        ws = self.TASK / "workspace" / "warehouse"
        self.assertGreaterEqual(chars(ws), 600_000)
        for package in PACKAGES:
            self.assertGreaterEqual(chars(ws / package), 80_000, package)
            self.assertGreaterEqual(len(list((ws / package).glob("*.py"))), 15, package)

    def diff(self, a, b):
        cmp = filecmp.dircmp(a, b)
        bad = cmp.left_only + cmp.right_only + cmp.diff_files + cmp.funny_files
        for sub in cmp.common_dirs:
            bad += [sub + "/" + x for x in self.diff(Path(a) / sub, Path(b) / sub)]
        return [x for x in bad if x != "__pycache__"]


class LargeFixture(Checks, unittest.TestCase):
    TASK = HERE / "w1-warehouse-currency"

    def test_generator_is_deterministic(self):
        outs = []
        for _ in range(2):
            out = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, out, True)
            subprocess.run([sys.executable, "-B", str(HERE / "generate.py"), out + "/ws"], check=True)
            outs.append(Path(out) / "ws")
        self.assertEqual(self.diff(outs[0], outs[1]), [])
        self.assertEqual(self.diff(outs[0], self.TASK / "workspace"), [], "committed workspace is stale; rerun generate.py")


class AuditFixture(Checks, unittest.TestCase):
    """Task w2: the shared checks plus the shape of the seeded sites."""
    TASK = HERE / "w2-warehouse-audit"

    def test_generator_is_deterministic(self):
        outs = []
        for _ in range(2):
            out = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, out, True)
            subprocess.run([sys.executable, "-B", str(HERE / "generate_w2.py"), out], check=True)
            outs.append(Path(out))
        self.assertEqual(self.diff(outs[0], outs[1]), [])
        for part in ("workspace", "reference"):
            self.assertEqual(self.diff(outs[0] / part, self.TASK / part), [], part + " is stale; rerun generate_w2.py")
        for rel in ("task.json", "hidden/tests/audit_sites.py"):
            self.assertEqual((outs[0] / rel).read_bytes(), (self.TASK / rel).read_bytes(), rel)

    def test_skipping_the_audit_of_an_unchanged_record_passes(self):
        """Rule 1 audits only calls that change the record, so a solution may skip no-op calls such as a zero amount."""
        work = self.work(("workspace", "reference", "hidden"))
        audit = Path(work) / "warehouse" / "core" / "audit.py"
        audit.write_text(audit.read_text(encoding="utf-8").replace(
            "    LOG.append(", "    if before == after:\n        return\n    LOG.append("), encoding="utf-8")
        spec = json.loads((self.TASK / "task.json").read_text(encoding="utf-8"))
        result = self.run_cmd(spec["test_cmd"], work, spec["test_timeout_s"])
        self.assertEqual(result.returncode, 0, result.stdout[-3000:])
        self.assertIn("JEV_INTEGRATION_TESTS=3/3", result.stdout)

    def test_site_and_distractor_counts(self):
        namespace = {}
        exec((self.TASK / "hidden/tests/audit_sites.py").read_text(encoding="utf-8"), namespace)
        sites, distractors = namespace["SITES"], namespace["DISTRACTORS"]
        self.assertTrue(45 <= len(sites) <= 60, len(sites))
        self.assertGreaterEqual(len(distractors), 20)
        self.assertGreaterEqual(len({s["module"] for s in sites}), 35)
        for package in PACKAGES:
            self.assertGreaterEqual(len([s for s in sites if s["pkg"] == package]), 8, package)
            self.assertGreaterEqual(len([d for d in distractors if d["pkg"] == package]), 3, package)
        edited = [p for p in (self.TASK / "reference" / "warehouse").rglob("*.py") if p.name != "audit.py"]
        self.assertEqual(len(edited), len({s["module"] for s in sites}))

    def test_prompt_names_no_site(self):
        namespace = {}
        exec((self.TASK / "hidden/tests/audit_sites.py").read_text(encoding="utf-8"), namespace)
        prompt = json.loads((self.TASK / "task.json").read_text(encoding="utf-8"))["prompt"]
        for spec in namespace["SITES"]:
            self.assertNotIn(spec["action"], prompt)
            self.assertNotIn(spec["module"].replace(".", "/") + ".py", prompt)
