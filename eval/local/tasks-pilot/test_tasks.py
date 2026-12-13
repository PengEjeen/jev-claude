"""Well-formedness checks for the pilot task set. Python 3.9, stdlib only.

Run from the repo root:
    python3 -m unittest eval/local/tasks-pilot/test_tasks.py -v

Every check works on temporary copies; the task directories are never modified.
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ID_RE = re.compile(r"^([smir])(\d)-[a-z0-9-]+$")
EXPECTED = {"s": 5, "m": 5, "i": 2, "r": 2}
EXPECTED_IDS = [
    "s1-interval-set", "s2-expr-eval", "s3-text-table", "s4-ttl-cache", "s5-semver-range",
    "m1-inventory-reservations", "m2-config-append", "m3-bus-patterns",
    "m4-ledger-categories", "m5-sched-soft-deps",
    "i1-multicurrency-discount", "i2-latency-report",
    "r1-retry-question", "r2-cache-question",
]
ALLOWED_TOP_LEVEL_FILES = {"README.md", "test_tasks.py"}

# Words that must not appear in a prompt (they would tell the agent how it is judged).
PROMPT_FORBIDDEN = re.compile(r"hidden|grade|graded|grading|scor(e|ed|ing)|reference solution", re.I)

# Untouched-workspace runs must fail inside a test, never at import time. The one
# exception would be a hidden test importing a module that the prompt tells the agent to
# create (task id -> module names). It is empty on purpose: m3 adds bus/patterns.py, but
# its hidden tests only import modules that already exist, and no prompt names a new
# module, so an ImportError is a defect in every pilot task.
ALLOWED_NEW_MODULE_IMPORTS = {}

# Modules the pilot tasks are allowed to import (3.9 has no sys.stdlib_module_names).
ALLOWED_IMPORTS = {
    "__future__", "bisect", "collections", "dataclasses", "decimal", "enum",
    "fractions", "functools", "hashlib", "heapq", "itertools", "json", "math",
    "os", "re", "stat", "string", "sys", "textwrap", "time", "typing", "unittest",
}


def task_dirs():
    out = []
    for name in sorted(os.listdir(HERE)):
        if os.path.isdir(os.path.join(HERE, name)) and ID_RE.match(name):
            out.append(name)
    return out


def load_spec(tid):
    with open(os.path.join(HERE, tid, "task.json"), encoding="utf-8") as f:
        return json.load(f)


def rel_files(root):
    found = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for n in fn:
            found.append(os.path.relpath(os.path.join(dp, n), root))
    return sorted(found)


def overlay(tmp, tid, parts):
    for part in parts:
        src = os.path.join(HERE, tid, part)
        if os.path.isdir(src):
            shutil.copytree(src, tmp, dirs_exist_ok=True)


def run_task(tid, parts, mutate=None):
    """Copy the listed task parts into a temp dir, run test_cmd, return (ok, output)."""
    spec = load_spec(tid)
    tmp = tempfile.mkdtemp(prefix="pilot-")
    try:
        overlay(tmp, tid, parts)
        if mutate:
            mutate(tmp)
        argv = list(spec["test_cmd"])
        if argv[0] == "python3":
            argv[0] = sys.executable
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run(argv, cwd=tmp, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True,
                           timeout=min(int(spec["test_timeout_s"]), 60))
        return p.returncode == 0, p.stdout
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


UNITTEST_RAN = re.compile(r"^Ran (\d+) tests? in", re.M)
UNITTEST_BAD = re.compile(r"^(?:FAIL|ERROR): (.+)$", re.M)
UNITTEST_SKIPPED = re.compile(r"^(?:OK|FAILED) \(.*\bskipped=(\d+)", re.M)
UNITTEST_LABEL = re.compile(r"^(?:FAIL|ERROR): (\w+) \(([\w.]+)\)")
TRACEBACK_FRAME = re.compile(r'^  File "(.+)", line \d+, in (\w+)$', re.M)


def summarize(out, tid=None):
    """Parse unittest output -> (tests_run, failures_or_errors, import_failures).

    tests_run counts only tests that actually ran: skipped tests are subtracted.
    """
    m = UNITTEST_RAN.search(out)
    ran = int(m.group(1)) if m else 0
    sk = UNITTEST_SKIPPED.search(out)
    if sk:
        ran = max(ran - int(sk.group(1)), 0)
    inside, imports = [], []
    allowed = ALLOWED_NEW_MODULE_IMPORTS.get(tid, ())
    for label in UNITTEST_BAD.findall(out):
        if "unittest.loader._FailedTest" in label or "ModuleImportFailure" in label:
            if any(("No module named '%s" % mod) in out for mod in allowed):
                continue
            imports.append(label)
        else:
            inside.append(label)
    return ran, inside, imports


def hidden_method_failures(out, hidden_rels):
    """FAIL/ERROR labels whose traceback runs through the failing test method itself.

    The method must belong to a class (not named Visible*) in one of the hidden test files
    (paths relative to the run directory). Errors raised at import time or in setUp,
    setUpClass or setUpModule do not count.
    """
    rels = {r.replace(os.sep, "/") for r in hidden_rels if r.endswith(".py")}
    found = []
    for chunk in re.split(r"^={70}$", out, flags=re.M)[1:]:
        lines = chunk.strip("\n").split("\n")
        m = UNITTEST_LABEL.match(lines[0])
        if not m:
            continue
        method, where = m.group(1), m.group(2)
        if where.endswith("." + method):  # Python 3.11+ prints module.Class.method
            where = where[:-len(method) - 1]
        module, _, cls = where.rpartition(".")
        rel = module.replace(".", "/") + ".py"
        if not method.startswith("test") or cls.startswith("Visible") or rel not in rels:
            continue
        parts = re.split(r"^-{70}$", "\n".join(lines[1:]), flags=re.M)
        traceback = parts[1] if len(parts) > 1 else ""
        for path, func in TRACEBACK_FRAME.findall(traceback):
            if func == method and path.replace(os.sep, "/").endswith("/" + rel):
                found.append(lines[0].split(": ", 1)[1])
                break
    return found


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def squash(text):
    return " ".join(text.split())


def code_lines(text):
    return [squash(l) for l in text.splitlines() if l.strip()]


def longest_run(a, b):
    """Length of the longest run of identical consecutive lines shared by lists a and b."""
    best = 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def without_visible_classes(text, tests_only):
    """Hidden suites repeat the visible tests in classes named Visible*; drop those.

    With tests_only the shared module preamble (imports, helpers) is dropped as well, so
    only the genuinely hidden test classes remain.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    lines = text.splitlines()
    keep = []
    for node in tree.body:
        is_class = isinstance(node, ast.ClassDef)
        if is_class and node.name.startswith("Visible"):
            continue
        if tests_only and not is_class:
            continue
        keep.extend(lines[node.lineno - 1:node.end_lineno])
    return "\n".join(keep)


def of_kind(kind):
    return [t for t in task_dirs() if t[0] == kind]


class SetShape(unittest.TestCase):
    def test_exactly_fourteen_with_expected_prefixes(self):
        ids = task_dirs()
        self.assertEqual(len(ids), 14, ids)
        for kind, count in EXPECTED.items():
            self.assertEqual(len(of_kind(kind)), count, kind)
            self.assertEqual([t[:2] for t in of_kind(kind)],
                             ["%s%d" % (kind, n) for n in range(1, count + 1)])


    def test_expected_ids_exactly(self):
        self.assertEqual(task_dirs(), sorted(EXPECTED_IDS))

    def test_no_stray_entries_in_tasks_pilot(self):
        for name in sorted(os.listdir(HERE)):
            path = os.path.join(HERE, name)
            with self.subTest(name):
                if name == "__pycache__":
                    # only this file's own bytecode may be there (when run without
                    # PYTHONDONTWRITEBYTECODE=1)
                    left = [n for n in os.listdir(path) if not n.startswith("test_tasks.")]
                    self.assertEqual(left, [])
                elif os.path.isdir(path) and not os.path.islink(path):
                    self.assertIn(name, EXPECTED_IDS)
                else:
                    self.assertFalse(os.path.islink(path), name)
                    self.assertIn(name, ALLOWED_TOP_LEVEL_FILES)
                    self.assertTrue(os.path.isfile(path), name)

    def test_task_dirs_hold_only_the_known_parts(self):
        for tid in task_dirs():
            with self.subTest(tid):
                self.assertEqual(sorted(os.listdir(os.path.join(HERE, tid))),
                                 ["hidden", "reference", "task.json", "workspace"])

    def test_single_file_tasks_change_exactly_one_file(self):
        for tid in of_kind("s"):
            with self.subTest(tid):
                ref = [f for f in rel_files(os.path.join(HERE, tid, "reference")) if f != ".keep"]
                self.assertEqual(len(ref), 1, ref)
                self.assertTrue(os.path.isfile(os.path.join(HERE, tid, "workspace", ref[0])))
                self.assertEqual(len(rel_files(os.path.join(HERE, tid, "workspace"))), 1)

    def test_investigation_prompts_do_not_name_the_changed_file(self):
        for tid in of_kind("i"):
            with self.subTest(tid):
                prompt = load_spec(tid)["prompt"]
                ref = [f for f in rel_files(os.path.join(HERE, tid, "reference")) if f != ".keep"]
                self.assertTrue(ref)
                for rel in ref:
                    path = rel.replace(os.sep, "/")
                    stem = os.path.splitext(os.path.basename(path))[0]
                    dotted = os.path.splitext(path)[0].replace("/", ".")
                    for needle in (path, os.path.basename(path), dotted):
                        self.assertNotIn(needle.lower(), prompt.lower(), needle)
                    self.assertIsNone(re.search(r"\b%s\b" % re.escape(stem), prompt, re.I),
                                      "prompt mentions module %r" % stem)


class SpecAndLayout(unittest.TestCase):
    def test_specs(self):
        for tid in task_dirs():
            with self.subTest(tid):
                spec = load_spec(tid)
                self.assertTrue(isinstance(spec.get("prompt"), str) and spec["prompt"].strip())
                self.assertTrue(isinstance(spec.get("test_cmd"), list) and spec["test_cmd"])
                self.assertIsInstance(spec.get("test_timeout_s"), int)
                self.assertGreater(spec["test_timeout_s"], 0)
                self.assertIsNone(PROMPT_FORBIDDEN.search(spec["prompt"]),
                                  PROMPT_FORBIDDEN.search(spec["prompt"]))

    def test_directories(self):
        for tid in task_dirs():
            with self.subTest(tid):
                for part in ("workspace", "hidden", "reference"):
                    self.assertTrue(os.path.isdir(os.path.join(HERE, tid, part)), part)
                self.assertTrue(rel_files(os.path.join(HERE, tid, "workspace")))
                self.assertTrue(rel_files(os.path.join(HERE, tid, "hidden")))
                ref = rel_files(os.path.join(HERE, tid, "reference"))
                if tid[0] == "r":
                    self.assertEqual(ref, [".keep"])
                else:
                    self.assertTrue([f for f in ref if f != ".keep"])

    def test_hidden_names_differ_from_workspace(self):
        for tid in task_dirs():
            with self.subTest(tid):
                ws = set(rel_files(os.path.join(HERE, tid, "workspace")))
                hid = set(rel_files(os.path.join(HERE, tid, "hidden")))
                self.assertFalse(ws & hid, ws & hid)


class Behaviour(unittest.TestCase):
    def test_sit_fail_without_reference_pass_with(self):
        for tid in of_kind("s") + of_kind("m") + of_kind("i"):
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
                ok, out = run_task(tid, ["workspace", "reference", "hidden"])
                self.assertTrue(ok, out)
                ran, inside, imports = summarize(out, tid)
                self.assertGreater(ran, 0, out)
                self.assertEqual(inside + imports, [], out)

    def test_multi_file_visible_tests(self):
        for tid in of_kind("m"):
            with self.subTest(tid):
                ws = os.path.join(HERE, tid, "workspace")
                self.assertTrue(os.path.isdir(os.path.join(ws, "tests")))
                self.assertTrue(os.path.isfile(os.path.join(ws, "README.md")))
                with open(os.path.join(ws, "README.md"), encoding="utf-8") as f:
                    self.assertIn("python3 -m unittest -q", f.read())
                self.assertGreaterEqual(len([f for f in rel_files(ws) if f.endswith(".py")
                                             and not f.startswith("tests")]), 3)
                ok, out = run_task(tid, ["workspace"])
                self.assertTrue(ok, "visible tests fail at start:\n" + out)
                self.assertGreater(summarize(out)[0], 0, "visible suite ran no test at start:\n" + out)
                ok, out = run_task(tid, ["workspace", "reference"])
                self.assertTrue(ok, "visible tests fail with reference:\n" + out)
                self.assertGreater(summarize(out)[0], 0, "visible suite ran no test with reference:\n" + out)
                # reference must change at least two modules
                ref = [f for f in rel_files(os.path.join(HERE, tid, "reference")) if f.endswith(".py")]
                self.assertGreaterEqual(len(ref), 2, ref)
                # hidden suite repeats every visible test name
                hidden_src = ""
                for f in rel_files(os.path.join(HERE, tid, "hidden")):
                    with open(os.path.join(HERE, tid, "hidden", f), encoding="utf-8") as fh:
                        hidden_src += fh.read()
                for f in rel_files(os.path.join(ws, "tests")):
                    if f.endswith(".py"):
                        with open(os.path.join(ws, "tests", f), encoding="utf-8") as fh:
                            for name in re.findall(r"def (test_\w+)", fh.read()):
                                self.assertIn(name, hidden_src, name)

    def test_read_only_controls(self):
        for tid in of_kind("r"):
            with self.subTest(tid):
                ok, out = run_task(tid, ["workspace", "hidden"])
                self.assertTrue(ok, "control fails on untouched workspace:\n" + out)
                hidden_names = set(rel_files(os.path.join(HERE, tid, "hidden")))
                for rel in rel_files(os.path.join(HERE, tid, "workspace")):
                    def mutate(tmp, rel=rel):
                        with open(os.path.join(tmp, rel), "ab") as f:
                            f.write(b"\n")
                    ok, out = run_task(tid, ["workspace", "hidden"], mutate)
                    self.assertFalse(ok, "appending a byte to %s was not detected" % rel)

                    def remove(tmp, rel=rel):
                        os.remove(os.path.join(tmp, rel))
                    ok, out = run_task(tid, ["workspace", "hidden"], remove)
                    self.assertFalse(ok, "removing %s was not detected" % rel)
                    self.assertGreater(summarize(out)[0], 0, out)

                def add_file(tmp):
                    with open(os.path.join(tmp, "scratch_notes.txt"), "w") as f:
                        f.write("x")
                ok, _ = run_task(tid, ["workspace", "hidden"], add_file)
                self.assertFalse(ok, "an added file was not detected")
                self.assertTrue(hidden_names)

    def test_read_only_controls_reject_sneaky_changes(self):
        for tid in of_kind("r"):
            hidden_rel = rel_files(os.path.join(HERE, tid, "hidden"))
            self.assertEqual(hidden_rel, ["test_untouched.py"])
            first = rel_files(os.path.join(HERE, tid, "workspace"))[0]
            outside = tempfile.mkdtemp(prefix="pilot-out-")

            def add_sub_test(tmp):
                os.mkdir(os.path.join(tmp, "sub"))
                shutil.copy(os.path.join(tmp, "test_untouched.py"),
                            os.path.join(tmp, "sub", "test_untouched.py"))

            def add_pycache_note(tmp):
                os.mkdir(os.path.join(tmp, "__pycache__"))
                with open(os.path.join(tmp, "__pycache__", "notes.txt"), "w") as f:
                    f.write("notes")

            def add_pyc_outside_pycache(tmp):
                with open(os.path.join(tmp, "stale.pyc"), "wb") as f:
                    f.write(b"\0")

            def symlink_to_identical_copy(tmp):
                copy = os.path.join(outside, "copy")
                shutil.copyfile(os.path.join(tmp, first), copy)
                os.remove(os.path.join(tmp, first))
                os.symlink(copy, os.path.join(tmp, first))

            def symlinked_dir(tmp):
                os.symlink(outside, os.path.join(tmp, "linked"))

            def symlink_inside_pycache(tmp):
                os.mkdir(os.path.join(tmp, "__pycache__"))
                os.symlink(os.path.join(tmp, first), os.path.join(tmp, "__pycache__", "x.pyc"))

            def hidden_test_in_subdir_only_is_not_exempt(tmp):
                os.mkdir(os.path.join(tmp, "pkg"))
                with open(os.path.join(tmp, "pkg", "test_untouched.py"), "w") as f:
                    f.write("x = 1\n")

            try:
                for label, mutate in (("sub/test_untouched.py", add_sub_test),
                                      ("__pycache__/notes.txt", add_pycache_note),
                                      ("stray .pyc", add_pyc_outside_pycache),
                                      ("symlink to identical copy", symlink_to_identical_copy),
                                      ("symlinked directory", symlinked_dir),
                                      ("symlink named like a pyc", symlink_inside_pycache),
                                      ("pkg/test_untouched.py", hidden_test_in_subdir_only_is_not_exempt)):
                    with self.subTest(tid + " " + label):
                        ok, out = run_task(tid, ["workspace", "hidden"], mutate)
                        self.assertFalse(ok, "was not detected: " + label)
                        self.assertGreater(summarize(out)[0], 0, out)

                def add_real_pyc(tmp):
                    os.mkdir(os.path.join(tmp, "__pycache__"))
                    with open(os.path.join(tmp, "__pycache__", "m.cpython-39.pyc"), "wb") as f:
                        f.write(b"\0")
                with self.subTest(tid + " pyc inside __pycache__ is tolerated"):
                    ok, out = run_task(tid, ["workspace", "hidden"], add_real_pyc)
                    self.assertTrue(ok, out)
            finally:
                shutil.rmtree(outside, ignore_errors=True)


class Hygiene(unittest.TestCase):
    def test_workspace_does_not_leak(self):
        for tid in task_dirs():
            with self.subTest(tid):
                ws = os.path.join(HERE, tid, "workspace")
                hidden_names = [os.path.basename(f) for f in rel_files(os.path.join(HERE, tid, "hidden"))]
                for rel in rel_files(ws):
                    with open(os.path.join(ws, rel), encoding="utf-8") as f:
                        text = f.read()
                    self.assertIsNone(re.search(r"reference|hidden|graded", text, re.I), rel)
                    for n in hidden_names:
                        self.assertNotIn(n, text, rel)
                    self.assertNotIn(tid, text, rel)

    def test_workspace_does_not_copy_hidden_or_reference_files(self):
        for tid in task_dirs():
            with self.subTest(tid):
                base = os.path.join(HERE, tid)
                ws_files = {r: read(os.path.join(base, "workspace", r))
                            for r in rel_files(os.path.join(base, "workspace"))}
                for part in ("hidden", "reference"):
                    others = {r: read(os.path.join(base, part, r))
                              for r in rel_files(os.path.join(base, part)) if r != ".keep"}
                    for orel, otext in others.items():
                        # A reference file that equals its workspace twin changes nothing.
                        if part == "reference" and orel in ws_files:
                            self.assertNotEqual(squash(ws_files[orel]), squash(otext),
                                                "reference/%s is identical to the workspace file" % orel)
                        for wrel, wtext in ws_files.items():
                            self.assertNotEqual(squash(wtext), squash(otext),
                                                "workspace/%s equals %s/%s" % (wrel, part, orel))
                            if part == "reference" and wrel == orel:
                                continue  # a modified file legitimately shares most lines
                            in_tests = wrel.startswith("tests/") or wrel.startswith("tests" + os.sep)
                            other = otext
                            if part == "hidden" and orel.endswith(".py"):
                                other = without_visible_classes(otext, tests_only=in_tests)
                            run = longest_run(code_lines(wtext), code_lines(other))
                            self.assertLess(run, 8, "workspace/%s shares %d identical consecutive "
                                            "lines with %s/%s" % (wrel, run, part, orel))

    def test_leak_detection_catches_copies(self):
        text = "\n".join("line %d" % i for i in range(10))
        self.assertGreaterEqual(longest_run(code_lines(text), code_lines("x\n" + text + "\ny")), 8)
        self.assertLess(longest_run(code_lines(text), code_lines(text.replace("line 5", "other"))), 8)
        self.assertEqual(squash("a  b\n c"), squash("a b c"))
        src = "import x\n\n\nclass VisibleA:\n    pass\n\n\nclass RealB:\n    pass\n"
        self.assertNotIn("VisibleA", without_visible_classes(src, False))
        self.assertIn("RealB", without_visible_classes(src, True))
        self.assertNotIn("import x", without_visible_classes(src, True))

    def test_summarize_tells_import_failures_from_test_failures(self):
        imp = "ERROR: test_x (unittest.loader._FailedTest)\n\nRan 1 test in 0.0s\n"
        self.assertEqual(summarize(imp), (1, [], ["test_x (unittest.loader._FailedTest)"]))
        bad = "FAIL: test_a (t.T)\nRan 3 tests in 0.1s\n"
        self.assertEqual(summarize(bad), (3, ["test_a (t.T)"], []))
        self.assertEqual(summarize("Ran 0 tests in 0.0s\n")[0], 0)
        self.assertEqual(summarize("")[0], 0)

    def test_summarize_does_not_count_skipped_tests_as_run(self):
        self.assertEqual(summarize("Ran 3 tests in 0.0s\n\nOK (skipped=3)\n")[0], 0)
        self.assertEqual(summarize("Ran 4 tests in 0.0s\n\nOK (skipped=1)\n")[0], 3)
        out = "FAIL: test_a (t.T)\nRan 5 tests in 0.1s\n\nFAILED (failures=1, skipped=2)\n"
        self.assertEqual(summarize(out), (3, ["test_a (t.T)"], []))
        self.assertEqual(summarize("Ran 2 tests in 0.0s\n\nOK\n")[0], 2)

    def test_hidden_method_failures_only_counts_failures_inside_test_methods(self):
        modules = {
            "test_a.py": (
                "import unittest\n"
                "def helper():\n"
                "    raise KeyError('deep')\n"
                "class Real(unittest.TestCase):\n"
                "    def test_fails(self):\n"
                "        self.assertEqual(1, 2)\n"
                "    def test_errors_via_helper(self):\n"
                "        helper()\n"
                "    def test_subtest(self):\n"
                "        with self.subTest(x=1):\n"
                "            self.fail('sub')\n"
                "    @unittest.skip('off')\n"
                "    def test_skipped(self):\n"
                "        pass\n"
                "    def test_passes(self):\n"
                "        pass\n"
                "class BadSetUp(unittest.TestCase):\n"
                "    def setUp(self):\n"
                "        raise RuntimeError('setUp')\n"
                "    def test_never_reached(self):\n"
                "        pass\n"
                "class BadSetUpClass(unittest.TestCase):\n"
                "    @classmethod\n"
                "    def setUpClass(cls):\n"
                "        raise RuntimeError('setUpClass')\n"
                "    def test_never_reached(self):\n"
                "        pass\n"
                "class VisibleCopy(unittest.TestCase):\n"
                "    def test_visible(self):\n"
                "        self.fail('visible')\n"),
            "test_b.py": (
                "import unittest\n"
                "def setUpModule():\n"
                "    raise RuntimeError('setUpModule')\n"
                "class InModule(unittest.TestCase):\n"
                "    def test_never_reached(self):\n"
                "        pass\n"),
            "pkg/__init__.py": "",
            "pkg/test_c.py": (
                "import unittest\n"
                "class Deep(unittest.TestCase):\n"
                "    def test_in_package(self):\n"
                "        raise ValueError('pkg')\n"),
            "test_not_hidden.py": (
                "import unittest\n"
                "class Other(unittest.TestCase):\n"
                "    def test_elsewhere(self):\n"
                "        self.fail('not hidden')\n"),
        }
        tmp = tempfile.mkdtemp(prefix="pilot-self-")
        try:
            for rel, text in modules.items():
                path = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=tmp, env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
            out = p.stdout
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        hidden = ["test_a.py", "test_b.py", os.path.join("pkg", "test_c.py")]
        got = sorted(label.split(" ")[0] for label in hidden_method_failures(out, hidden))
        self.assertEqual(got, ["test_errors_via_helper", "test_fails", "test_in_package",
                               "test_subtest"], out)
        # setUp / setUpClass / setUpModule errors and the Visible* copy are still failures
        # for summarize(), just not failures inside a hidden test method
        self.assertIn("setUpClass", out)
        self.assertIn("setUpModule", out)
        self.assertEqual(hidden_method_failures(out, ["test_b.py"]), [], out)
        # 11 tests in total (setUpModule/setUpClass count as errors, not as tests), one skipped
        self.assertEqual(summarize(out)[0], UNITTEST_RAN.search(out) and
                         int(UNITTEST_RAN.search(out).group(1)) - 1, out)
        only_setup = ("ERROR: setUpClass (test_a.BadSetUpClass)\n" + "-" * 70 + "\n"
                      'Traceback (most recent call last):\n  File "/x/test_a.py", line 3, in setUpClass\n'
                      "    raise RuntimeError\nRuntimeError\n")
        self.assertEqual(hidden_method_failures("=" * 70 + "\n" + only_setup, ["test_a.py"]), [])

    def test_imports_stdlib_only(self):
        for tid in task_dirs():
            with self.subTest(tid):
                local = set()
                py_files = []
                for part in ("workspace", "hidden", "reference"):
                    root = os.path.join(HERE, tid, part)
                    for rel in rel_files(root):
                        top = rel.split(os.sep)[0]
                        local.add(top[:-3] if top.endswith(".py") else top)
                        if rel.endswith(".py"):
                            py_files.append(os.path.join(root, rel))
                for path in py_files:
                    with open(path, encoding="utf-8") as f:
                        tree = ast.parse(f.read(), path)
                    for node in ast.walk(tree):
                        names = []
                        if isinstance(node, ast.Import):
                            names = [a.name.split(".")[0] for a in node.names]
                        elif isinstance(node, ast.ImportFrom) and node.level == 0:
                            names = [node.module.split(".")[0]]
                        for n in names:
                            self.assertTrue(n in ALLOWED_IMPORTS or n in local,
                                            "%s imports %s" % (path, n))


if __name__ == "__main__":
    unittest.main()
