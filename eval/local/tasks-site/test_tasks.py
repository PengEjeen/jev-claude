"""Well-formedness checks for the site task set. Python 3.9, stdlib only.

Run from the repo root:
    python3 -m unittest eval/local/tasks-site/test_tasks.py -v

The generic checks of the pilot set (tasks-pilot/test_tasks.py) are reused: that module is
loaded as a library, pointed at this directory and widened to the `w` task kind. Nothing in
tasks-pilot is modified. Every check works on temporary copies.
"""
import importlib.util
import json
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

TID = "w1-bookshop-site"
LIMIT_S = 60

pilot.HERE = HERE
pilot.ID_RE = re.compile(r"^([smirpw])(\d)-[a-z0-9-]+$")
pilot.EXPECTED_IDS = [TID]
pilot.ALLOWED_IMPORTS = set(pilot.ALLOWED_IMPORTS) | {
    "base64", "html", "http", "hmac", "importlib", "math", "secrets", "threading", "urllib"}

load_spec, rel_files, run_task = pilot.load_spec, pilot.rel_files, pilot.run_task
summarize, hidden_method_failures = pilot.summarize, pilot.hidden_method_failures

BASE = os.path.join(HERE, TID)


class SiteSetShape(unittest.TestCase):
    def test_one_task_with_the_expected_id(self):
        self.assertEqual(pilot.task_dirs(), [TID])
        self.assertEqual(len(pilot.of_kind("w")), 1)

    def test_no_stray_entries(self):
        for name in sorted(os.listdir(HERE)):
            path = os.path.join(HERE, name)
            with self.subTest(name):
                if name == "__pycache__":
                    self.assertEqual([n for n in os.listdir(path) if not n.startswith("test_tasks.")], [])
                elif os.path.isdir(path) and not os.path.islink(path):
                    self.assertEqual(name, TID)
                    self.assertEqual(sorted(os.listdir(path)),
                                     ["hidden", "reference", "task.json", "workspace"])
                else:
                    self.assertFalse(os.path.islink(path), name)
                    self.assertIn(name, {"README.md", "test_tasks.py"})

    def test_task_is_big_enough_to_split(self):
        ref = [f for f in rel_files(os.path.join(BASE, "reference")) if f.endswith(".py")]
        self.assertGreaterEqual(len(ref), 5, ref)
        self.assertEqual(load_spec(TID)["test_timeout_s"], LIMIT_S)

    def test_prompt_states_contracts_but_not_the_conventions(self):
        prompt = load_spec(TID)["prompt"]
        for contract in ("top-books", "book-list", "search-echo", "pagination", "cart-total", "order-total",
                         "admin-books", "WWW-Authenticate", "/api/checkout", "/api/admin/books"):
            self.assertIn(contract, prompt)
        for convention in ("json_error", "html_page", "money(", "html_error", "http_util", "\u20ac", "12.50",
                           "nav", "main id", "code\":", "\"code\""):
            self.assertNotIn(convention, prompt, convention)
        self.assertIn("conventions for errors, page layout and money", prompt)

    def test_workspace_carries_the_conventions_as_code(self):
        util = pilot.read(os.path.join(BASE, "workspace", "shop", "http_util.py"))
        for needle in ("def json_error", "def html_page", "def money", "def escape", 'id="content"', "Home"):
            self.assertIn(needle, util)
        self.assertNotRegex(util, r'"""|\'\'\'|#')


class SiteSpec(pilot.SpecAndLayout):
    pass


class SiteHygiene(pilot.Hygiene):
    pass


class SiteBehaviour(unittest.TestCase):
    def test_untouched_workspace_fails_inside_hidden_test_methods(self):
        ok, out = run_task(TID, ["workspace", "hidden"])
        self.assertFalse(ok, "hidden tests pass on the untouched workspace:\n" + out)
        ran, inside, imports = summarize(out, TID)
        self.assertGreater(ran, 0, out)
        self.assertEqual(imports, [], "import/discovery failure, not a test failure:\n" + out)
        self.assertGreaterEqual(len(inside), 1, out)
        hidden_rels = rel_files(os.path.join(BASE, "hidden"))
        self.assertGreaterEqual(len(hidden_method_failures(out, hidden_rels)), 1, out)

    def test_reference_passes_within_the_time_limit(self):
        start = time.time()
        ok, out = run_task(TID, ["workspace", "reference", "hidden"])
        self.assertLess(time.time() - start, LIMIT_S)
        self.assertTrue(ok, out)
        ran, inside, imports = summarize(out, TID)
        self.assertGreater(ran, 20, out)
        self.assertEqual(inside + imports, [], out)

    def test_visible_tests_pass_at_start_and_with_reference(self):
        with open(os.path.join(BASE, "workspace", "README.md"), encoding="utf-8") as f:
            self.assertIn("python3 -m shop.server", f.read())
        for parts in (["workspace"], ["workspace", "reference"]):
            ok, out = run_task(TID, parts)
            self.assertTrue(ok, out)
            self.assertGreater(summarize(out)[0], 0, out)

    def test_test_command_runs_from_the_workspace_root(self):
        cmd = json.loads(pilot.read(os.path.join(BASE, "task.json")))["test_cmd"]
        self.assertEqual(cmd[:3], ["python3", "-m", "unittest"])


if __name__ == "__main__":
    unittest.main()
