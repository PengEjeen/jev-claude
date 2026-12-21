"""Well-formedness checks for the board task set. Python 3.9, stdlib only.

Run from the repo root:
    python3 -m unittest eval/local/tasks-board/test_tasks.py -v

The generic checks of the pilot set (tasks-pilot/test_tasks.py) are reused: that module is
loaded as a library, pointed at this directory and widened to the `p` task kind. Nothing in
tasks-pilot is modified. Every check works on temporary copies.
"""
import filecmp
import importlib.util
import os
import re
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PILOT_DIR = os.path.join(os.path.dirname(HERE), "tasks-pilot")

_spec = importlib.util.spec_from_file_location("pilot_checks", os.path.join(PILOT_DIR, "test_tasks.py"))
pilot = importlib.util.module_from_spec(_spec)
_keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # leave tasks-pilot untouched
_spec.loader.exec_module(pilot)
sys.dont_write_bytecode = _keep

COPIED = ["s4-ttl-cache", "m3-bus-patterns", "m5-sched-soft-deps",
          "i1-multicurrency-discount", "r1-retry-question"]
EXPECTED_IDS = sorted(COPIED + ["p1-three-exporters", "p2-shared-helper-bug"])

pilot.HERE = HERE
pilot.ID_RE = re.compile(r"^([smirp])(\d)-[a-z0-9-]+$")
pilot.EXPECTED_IDS = EXPECTED_IDS
pilot.ALLOWED_IMPORTS = set(pilot.ALLOWED_IMPORTS) | {"ast", "datetime", "importlib"}

task_dirs, load_spec, rel_files, run_task = pilot.task_dirs, pilot.load_spec, pilot.rel_files, pilot.run_task
summarize, hidden_method_failures, of_kind = pilot.summarize, pilot.hidden_method_failures, pilot.of_kind


def tree_equal(a, b):
    cmp = filecmp.dircmp(a, b, ignore=["__pycache__"])
    if cmp.left_only or cmp.right_only or cmp.funny_files:
        return False
    if filecmp.cmpfiles(a, b, cmp.common_files, shallow=False)[1:] != ([], []):
        return False
    return all(tree_equal(os.path.join(a, d), os.path.join(b, d)) for d in cmp.common_dirs)


class BoardSetShape(unittest.TestCase):
    def test_seven_tasks_with_expected_ids(self):
        self.assertEqual(task_dirs(), EXPECTED_IDS)
        self.assertEqual(len(of_kind("p")), 2)

    def test_no_stray_entries(self):
        for name in sorted(os.listdir(HERE)):
            path = os.path.join(HERE, name)
            with self.subTest(name):
                if name == "__pycache__":
                    self.assertEqual([n for n in os.listdir(path) if not n.startswith("test_tasks.")], [])
                elif os.path.isdir(path) and not os.path.islink(path):
                    self.assertIn(name, EXPECTED_IDS)
                    self.assertEqual(sorted(os.listdir(path)),
                                     ["hidden", "reference", "task.json", "workspace"])
                else:
                    self.assertFalse(os.path.islink(path), name)
                    self.assertIn(name, {"README.md", "test_tasks.py"})

    def test_copied_tasks_are_unchanged_from_the_pilot(self):
        for tid in COPIED:
            with self.subTest(tid):
                self.assertTrue(tree_equal(os.path.join(HERE, tid), os.path.join(PILOT_DIR, tid)))


class BoardSpec(pilot.SpecAndLayout):
    pass


class BoardHygiene(pilot.Hygiene):
    pass


class BoardBehaviour(pilot.Behaviour):
    def test_sit_fail_without_reference_pass_with(self):
        for tid in of_kind("s") + of_kind("m") + of_kind("i") + of_kind("p"):
            with self.subTest(tid):
                ok, out = run_task(tid, ["workspace", "hidden"])
                self.assertFalse(ok, "hidden tests pass on the untouched workspace:\n" + out)
                ran, inside, imports = summarize(out, tid)
                self.assertGreater(ran, 0, "no test ran on the untouched workspace:\n" + out)
                self.assertEqual(imports, [], "import/discovery failure, not a test failure:\n" + out)
                self.assertGreaterEqual(len(inside), 1, "nothing failed inside a test:\n" + out)
                hidden_rels = rel_files(os.path.join(HERE, tid, "hidden"))
                self.assertGreaterEqual(len(hidden_method_failures(out, hidden_rels)), 1,
                                        "no failure inside a hidden test method:\n" + out)
                start = time.time()
                ok, out = run_task(tid, ["workspace", "reference", "hidden"])
                self.assertLess(time.time() - start, 10)
                self.assertTrue(ok, out)
                ran, inside, imports = summarize(out, tid)
                self.assertGreater(ran, 0, out)
                self.assertEqual(inside + imports, [], out)

    def test_p_tasks_visible_tests_pass_at_start_and_with_reference(self):
        for tid in of_kind("p"):
            with self.subTest(tid):
                ws = os.path.join(HERE, tid, "workspace")
                self.assertTrue(os.path.isfile(os.path.join(ws, "README.md")))
                with open(os.path.join(ws, "README.md"), encoding="utf-8") as f:
                    self.assertIn("python3 -m unittest -q", f.read())
                for parts in (["workspace"], ["workspace", "reference"]):
                    ok, out = run_task(tid, parts)
                    self.assertTrue(ok, out)
                    self.assertGreater(summarize(out)[0], 0, out)

    def test_p1_reference_adds_one_exporter_per_package_and_prompt_hides_the_convention(self):
        ref = rel_files(os.path.join(HERE, "p1-three-exporters", "reference"))
        self.assertEqual(ref, [os.path.join(p, "export.py") for p in ("billing", "crm", "shop")])
        prompt = load_spec("p1-three-exporters")["prompt"]
        with open(os.path.join(HERE, "p1-three-exporters", "workspace", "common", "fmt.py"),
                  encoding="utf-8") as f:
            fmt = f.read()
        self.assertIn("%d.%m.%Y", fmt)
        self.assertNotIn("%d.%m.%Y", prompt)
        for word in ("semicolon", "alphabetical", "apostrophe", "dd.mm", "thousands"):
            self.assertNotIn(word, prompt.lower())
        # the convention lives in code only: no docstrings or comments in the helper module
        self.assertNotRegex(fmt, r'"""|\'\'\'|#')

    def test_p2_prompt_does_not_name_the_changed_file_and_reference_fixes_the_helper_only(self):
        tid = "p2-shared-helper-bug"
        ref = rel_files(os.path.join(HERE, tid, "reference"))
        self.assertEqual(ref, [os.path.join("util", "dates.py")])
        prompt = load_spec(tid)["prompt"]
        for needle in ("util/dates.py", "dates.py", "util.dates", "week_start", "same_week", "weeks_between"):
            self.assertNotIn(needle.lower(), prompt.lower(), needle)
        for stem in ("dates", "util"):
            self.assertIsNone(re.search(r"\b%s\b" % stem, prompt, re.I), stem)

    def test_p2_scan_ignores_a_root_level_regression_test(self):
        def add(tmp):
            with open(os.path.join(tmp, "test_weeks.py"), "w") as f:
                f.write("from datetime import date\nassert date(2024, 3, 10).weekday() == 6\n")
        ok, out = run_task("p2-shared-helper-bug", ["workspace", "reference", "hidden"], mutate=add)
        self.assertTrue(ok, out)


if __name__ == "__main__":
    unittest.main()
