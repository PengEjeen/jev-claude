"""Tests for the local benchmark runner. A fake `claude` script stands in for the real binary."""
import contextlib
import hashlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

import run  # noqa: E402
import trial  # noqa: E402

FAKE_SOURCE = r'''#!{python}
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[1:]
if argv == ["--version"]:
    print("9.9.9 (Fake Claude)")
    sys.exit(0)
with open(os.path.join(here, "scenario.json")) as f:
    sc = json.load(f)
keys = ["JEV_DISABLED", "JEV_CODEX_DISABLED", "CLAUDE_CONFIG_DIR", "DISABLE_AUTOUPDATER", "CLAUDE_CODE_EFFORT_LEVEL", "ENABLE_CLAUDEAI_MCP_SERVERS"]
with open(os.path.join(here, "calls.jsonl"), "a") as f:
    f.write(json.dumps({{
        "argv": argv,
        "env": {{k: os.environ.get(k) for k in keys}},
        "cwd": os.getcwd(),
        "listing": sorted(os.listdir(os.getcwd())),
        "links": sorted(n for n in os.listdir(os.getcwd()) if os.path.islink(n)),
    }}) + "\n")
for rel in sc.get("mkdir", []):
    os.makedirs(rel, exist_ok=True)
if sc.get("deep"):
    top = os.getcwd()
    for _ in range(sc["deep"]):
        os.mkdir("d")
        os.chdir("d")
    os.chdir(top)
for rel, target in sc.get("symlink", {{}}).items():
    os.symlink(target, rel)
for rel, content in sc.get("write", {{}}).items():
    with open(rel, "w") as f:
        f.write(content)
def out(obj):
    print(json.dumps(obj), flush=True)
for line in sc.get("raw_before", []):
    print(line, flush=True)
init_line = {{"type": "system", "subtype": "init", "session_id": sc.get("session_id")}}
init_line.update(sc.get("init_extra", {{}}))
if not sc.get("no_init"):
    out(init_line)
if sc.get("raw_stdout_hex"):
    sys.stdout.buffer.write(bytes.fromhex(sc["raw_stdout_hex"]))
    sys.stdout.buffer.flush()
for blocks in sc.get("assistant", []):
    out({{"type": "assistant", "message": {{"content": blocks}}}})
if sc.get("sleep"):
    time.sleep(sc["sleep"])
if sc.get("result") is not None:
    res = {{"type": "result", "session_id": sc.get("session_id")}}
    res.update(sc["result"])
    out(res)
for obj in sc.get("after_result", []):
    out(obj)
if sc.get("stderr"):
    sys.stderr.write(sc["stderr"] + "\n")
if sc.get("raw_stderr_hex"):
    sys.stderr.buffer.write(bytes.fromhex(sc["raw_stderr_hex"]))
    sys.stderr.buffer.flush()
sys.exit(sc.get("exit", 0))
'''

GOOD_RESULT = {
    "subtype": "success", "is_error": False, "num_turns": 7, "duration_ms": 1234,
    "total_cost_usd": 0.5, "result": "done",
    "usage": {"input_tokens": 100, "output_tokens": 40,
              "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000},
}
trial_MISSING = object()
SOLUTION = {"solution.py": "def f():\n    return 1\n"}
WRONG = {"solution.py": "def f():\n    return 2\n"}


def tree_hash(root):
    h = hashlib.sha256()
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            h.update(os.path.relpath(p, root).encode())
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="localtest-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fakedir = os.path.join(self.tmp, "fake")
        os.makedirs(self.fakedir)
        self.fake = os.path.join(self.fakedir, "claude")
        with open(self.fake, "w") as f:
            f.write(FAKE_SOURCE.format(python=sys.executable))
        os.chmod(self.fake, 0o755)
        self.tasks = os.path.join(self.tmp, "tasks")
        self.make_task("t1")
        self.out = os.path.join(self.tmp, "out")
        self.scenario({"result": GOOD_RESULT, "session_id": "sess-1", "write": SOLUTION})

    def make_task(self, name, prompt="Fix f"):
        d = os.path.join(self.tasks, name)
        os.makedirs(os.path.join(d, "workspace"))
        os.makedirs(os.path.join(d, "hidden"))
        with open(os.path.join(d, "task.json"), "w") as f:
            json.dump({"prompt": prompt, "test_cmd": [sys.executable, "-m", "unittest", "-q"],
                       "test_timeout_s": 60}, f)
        with open(os.path.join(d, "workspace", "solution.py"), "w") as f:
            f.write("def f():\n    return 0\n")
        with open(os.path.join(d, "hidden", "test_hidden.py"), "w") as f:
            f.write("import unittest\nimport solution\n\n\nclass T(unittest.TestCase):\n"
                    "    def test_f(self):\n        self.assertEqual(solution.f(), 1)\n")

    def scenario(self, sc):
        with open(os.path.join(self.fakedir, "scenario.json"), "w") as f:
            json.dump(sc, f)

    def calls(self):
        p = os.path.join(self.fakedir, "calls.jsonl")
        if not os.path.exists(p):
            return []
        with open(p) as f:
            return [json.loads(x) for x in f if x.strip()]

    def cfg(self, arms=("jev-off", "jev-on-noboard", "jev-on")):
        args = []
        self.cfgs = {}
        for a in arms:
            d = os.path.join(self.tmp, "cfg-" + a)
            os.makedirs(d, exist_ok=True)
            self.cfgs[a] = d
            args += ["--config-dir", "%s=%s" % (a, d)]
        return args

    def go(self, *extra, model="claude-sonnet-5-5", out=None):
        argv = ["--tasks", self.tasks, "--out", out or self.out, "--model", model,
                "--claude-bin", self.fake] + list(extra)
        so, se = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(so), contextlib.redirect_stderr(se):
            code = run.main(argv)
        return code, so.getvalue(), se.getvalue()

    def read(self, *parts, out=None):
        with open(os.path.join(out or self.out, *parts)) as f:
            return json.load(f)


class TestOrder(unittest.TestCase):
    def test_rotation_never_starts_with_the_same_arm_for_every_task_and_run(self):
        arms = ["jev-off", "jev-on", "jev-on-noqa"]
        plan = trial.plan_order(["a", "b"], arms, 2)
        got = [(p["run"], p["task"], p["arm"]) for p in plan]
        self.assertEqual(got, [
            (0, "a", "jev-off"), (0, "a", "jev-on"), (0, "a", "jev-on-noqa"),
            (0, "b", "jev-on"), (0, "b", "jev-on-noqa"), (0, "b", "jev-off"),
            (1, "a", "jev-on"), (1, "a", "jev-on-noqa"), (1, "a", "jev-off"),
            (1, "b", "jev-on-noqa"), (1, "b", "jev-off"), (1, "b", "jev-on"),
        ])
        self.assertEqual([p["index"] for p in plan], list(range(12)))


class TestModel(Base):
    def test_a_bare_model_alias_is_rejected(self):
        for alias in ("opus", "sonnet", "haiku", "Opus"):
            with self.assertRaises(SystemExit) as cm:
                self.go("--dry-run", model=alias)
            self.assertNotEqual(cm.exception.code, 0)
        code, _, _ = self.go("--dry-run", model="claude-opus-4-5")
        self.assertEqual(code, 0)


class TestEnv(Base):
    def test_each_arm_gets_its_env(self):
        code, out, err = self.go("--runs", "1", "--arms", "jev-off,jev-on,jev-on-noqa",
                                 "--config-dir", "jev-on=" + os.path.join(self.tmp, "c-on"))
        self.assertEqual(code, 0)
        by_cfg = {}
        envs = [c["env"] for c in self.calls() if "-p" in c["argv"]]
        self.assertEqual(len(envs), 3)
        self.assertEqual([e["JEV_DISABLED"] for e in envs].count("1"), 1)
        self.assertEqual([e["JEV_CODEX_DISABLED"] for e in envs].count("1"), 1)
        off = [e for e in envs if e["JEV_DISABLED"] == "1"][0]
        noqa = [e for e in envs if e["JEV_CODEX_DISABLED"] == "1"][0]
        self.assertIsNone(off["JEV_CODEX_DISABLED"])
        self.assertIsNone(noqa["JEV_DISABLED"])
        configured = [e for e in envs if e["CLAUDE_CONFIG_DIR"]]
        self.assertEqual([e["CLAUDE_CONFIG_DIR"] for e in configured], [os.path.join(self.tmp, "c-on")])
        for e in envs:
            self.assertEqual(e["DISABLE_AUTOUPDATER"], "1")
            self.assertEqual(e["ENABLE_CLAUDEAI_MCP_SERVERS"], "false")
        self.assertIn("without an isolated config directory", err)
        self.assertIn("jev-off", err)

    def test_no_warning_when_every_arm_has_a_config_dir(self):
        code, out, err = self.go("--runs", "1", *self.cfg())
        self.assertEqual(code, 0)
        self.assertNotIn("isolated config directory", err)


class TestArgv(Base):
    def test_permission_mode_and_allowed_tools_are_passed_through_unchanged(self):
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        argv = [c for c in self.calls() if "-p" in c["argv"]][0]["argv"]
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(argv[argv.index("--allowedTools") + 1], trial.DEFAULT_ALLOWED_TOOLS)
        rules = trial.DEFAULT_ALLOWED_TOOLS.split(",")
        for r in ("Bash(cd:*)", "Bash(grep:*)", "Bash(cp:*)", "Bash(mkdir:*)", "Bash(git log:*)"):
            self.assertIn(r, rules)
        self.assertNotIn("Bash", rules)
        self.assertNotIn("Bash(*)", rules)
        self.assertNotIn("bypassPermissions", " ".join(argv))
        self.assertNotIn("--dangerously-skip-permissions", argv)
        self.assertEqual(argv[argv.index("-p") + 1], "Fix f")
        self.assertEqual(argv[argv.index("--model") + 1], "claude-sonnet-5-5")
        self.assertEqual(argv[argv.index("--max-turns") + 1], "60")
        self.assertIn("--verbose", argv)
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        shutil.rmtree(self.out)
        os.remove(os.path.join(self.fakedir, "calls.jsonl"))
        custom = "Bash(python3:*),Bash(git diff:*),Read"
        self.go("--runs", "1", "--arms", "jev-on", "--allowed-tools", custom,
                "--permission-mode", "plan", *self.cfg(("jev-on",)))
        argv = [c for c in self.calls() if "-p" in c["argv"]][0]["argv"]
        self.assertEqual(argv[argv.index("--allowedTools") + 1], custom)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "plan")


class TestHidden(Base):
    def test_the_agent_never_sees_hidden_tests_and_a_correct_solution_scores_1(self):
        code, _, _ = self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertEqual(code, 0)
        call = [c for c in self.calls() if "-p" in c["argv"]][0]
        self.assertIn("solution.py", call["listing"])
        self.assertNotIn("test_hidden.py", call["listing"])
        self.assertNotEqual(os.path.realpath(call["cwd"]),
                            os.path.realpath(os.path.join(self.tasks, "t1", "workspace")))
        self.assertFalse(os.path.exists(call["cwd"]), "temp dir should be removed")
        res = self.read("jev-on", "t1__r0", "result.json")
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.out, "jev-on", "t1__r0", "verifier", "test-output.txt")))

    def test_a_wrong_solution_scores_0(self):
        self.scenario({"result": GOOD_RESULT, "session_id": "s", "write": WRONG})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        res = self.read("jev-on", "t1__r0", "result.json")
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 0)
        self.assertIsNone(res["exception_info"])


class TestResultShape(Base):
    def test_result_json_has_the_harbor_shape_and_token_arithmetic(self):
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        d = os.path.join("jev-on", "t1__r0")
        res = self.read(d, "result.json")
        self.assertEqual(res["task_name"], "t1")
        self.assertEqual(res["trial_name"], "t1__r0")
        for k in ("started_at", "finished_at"):
            self.assertIsInstance(res[k], str)
            self.assertIsInstance(res["agent_execution"][k], str)
        ar = res["agent_result"]
        self.assertEqual(ar["n_input_tokens"], 100 + 1000 + 5000)
        self.assertEqual(ar["n_cache_tokens"], 5000)
        self.assertEqual(ar["n_output_tokens"], 40)
        self.assertEqual(ar["cost_usd"], 0.5)
        self.assertEqual(res["verifier_result"], {"rewards": {"reward": 1}})
        self.assertIsNone(res["exception_info"])
        self.assertEqual(self.read(d, "agent", "trajectory.json"), {"final_metrics": {"total_steps": 7}})
        for f in ("agent/stdout.jsonl", "agent/stderr.txt", "jev.json"):
            self.assertTrue(os.path.exists(os.path.join(self.out, d, f)), f)
        jev = self.read(d, "jev.json")
        self.assertEqual(jev["arm"], "jev-on")
        self.assertEqual(jev["model"], "claude-sonnet-5-5")
        self.assertEqual(jev["claude_version"], "9.9.9 (Fake Claude)")
        self.assertEqual(jev["order_index"], 0)
        self.assertEqual(jev["usage"], {"input_tokens": 100, "output_tokens": 40,
                                        "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000})

    def test_the_scorer_can_number_runs_in_directory_order(self):
        self.go("--runs", "2", "--arms", "jev-on", *self.cfg(("jev-on",)))
        names = sorted(os.listdir(os.path.join(self.out, "jev-on")))
        self.assertEqual(names, ["t1__r0", "t1__r1"])


class TestParallelTeam(Base):
    def test_shared_task_prompt_and_separate_execution_instructions(self):
        code, _, _ = self.go("--parallel-team", "--runs", "1", "--arms", "stock,jev-on", *self.cfg(("stock", "jev-on")))
        self.assertEqual(code, 0)
        solo, team = [call["argv"] for call in self.calls()]
        self.assertEqual(solo[1], team[1])
        self.assertEqual(solo[1], "Fix f")
        self.assertIn("--disallowedTools", solo)
        self.assertIn("Agent", solo[solo.index("--disallowedTools") + 1])
        self.assertIn("Workflow", solo[solo.index("--disallowedTools") + 1])
        self.assertIn("Workflow", trial.DEFAULT_ALLOWED_TOOLS.split(","))
        for rule in ("Bash(npm ci:*)", "Bash(npx vitest:*)", "Bash(npx tsc:*)", "Bash(npm run build:*)"):  # README-instructed local checks, same for every arm
            self.assertIn(rule, trial.DEFAULT_ALLOWED_TOOLS.split(","))
        self.assertNotIn("--append-system-prompt", team)
        # The solo arm gets the same review step the JEV lead gets from its policy, done by itself.
        solo_prompt = solo[solo.index("--append-system-prompt") + 1]
        self.assertIn("review your own diff", solo_prompt)
        self.assertIn("fix every real problem", solo_prompt)
        self.assertNotIn("--disallowedTools", team)
        self.assertTrue(self.read("stock", "t1__r0", "jev.json")["parallel_team"]["execution_format_met"])
        team_result = self.read("jev-on", "t1__r0", "jev.json")["parallel_team"]
        self.assertFalse(team_result["execution_format_met"])
        self.assertEqual(team_result["peak_parallel_builders"], 0)
        self.assertGreaterEqual(team_result["end_to_end_s"], 0)

    def test_three_arm_argv_and_env(self):
        def argv(arm):
            return trial.build_argv("claude", "P", "claude-opus-5-5", 5, "acceptEdits", "Read", arm=arm, parallel_team=True)
        self.assertEqual(trial.PARALLEL_ARMS, ["stock", "stock-native", "jev-on"])
        self.assertIn("--disallowedTools", argv("stock"))
        native = argv("stock-native")
        self.assertNotIn("--disallowedTools", native)
        self.assertNotIn("--setting-sources", native)
        self.assertIn("--setting-sources", argv("stock"))
        text = native[native.index("--append-system-prompt") + 1]
        self.assertIn("review your own diff", text)
        self.assertIn("run the tests again", text)
        self.assertNotIn("single agent", text)
        self.assertNotIn("delegate", text)
        self.assertNotIn("--append-system-prompt", argv("jev-on"))
        self.assertNotIn("--disallowedTools", argv("jev-on"))
        self.assertEqual(trial.arm_env("stock-native", True), {"JEV_DISABLED": "1"})
        self.assertEqual(trial.arm_env("jev-on", True), {"JEV_CODEX_DISABLED": "1"})
        self.assertEqual(trial.arm_env("stock", True), {"JEV_DISABLED": "1"})

    def test_default_parallel_arms_and_dry_run_list_three(self):
        a = run.parse_args(["--tasks", "t", "--out", "o", "--model", "claude-sonnet-5-5", "--parallel-team"])
        self.assertEqual(a.arms, ["stock", "stock-native", "jev-on"])
        a = run.parse_args(["--tasks", "t", "--out", "o", "--model", "claude-sonnet-5-5", "--parallel-team", "--arms", "stock-native,jev-on"])
        self.assertEqual(a.arms, ["stock-native", "jev-on"])
        _, out, _ = self.go("--parallel-team", "--runs", "1", "--dry-run")
        for arm in trial.PARALLEL_ARMS:
            self.assertIn("arm=" + arm, out)
        self.assertEqual(self.calls(), [])

    def test_stock_native_records_agent_calls_and_free_format(self):
        self.go("--parallel-team", "--runs", "1", "--arms", "stock-native", *self.cfg(("stock-native",)))
        meta = self.read("stock-native", "t1__r0", "jev.json")["parallel_team"]
        self.assertTrue(meta["execution_format_met"])
        self.assertEqual(meta["agent_calls"], 0)

    def test_stock_native_format_met_with_an_agent_call_but_not_stock(self):
        agent = [[{"type": "tool_use", "name": "Agent", "input": {"subagent_type": "x"}}]]
        self.scenario({"result": GOOD_RESULT, "assistant": agent, "session_id": "s", "write": SOLUTION})
        self.go("--parallel-team", "--runs", "1", "--arms", "stock,stock-native", *self.cfg(("stock", "stock-native")))
        native = self.read("stock-native", "t1__r0", "jev.json")["parallel_team"]
        self.assertEqual(native["agent_calls"], 1)
        self.assertTrue(native["execution_format_met"])
        self.assertFalse(self.read("stock", "t1__r0", "jev.json")["parallel_team"]["execution_format_met"])

    def test_stock_native_warning_names_the_script(self):
        w = run.no_config_warning("stock-native")
        self.assertIn("NOT a native baseline", w)
        self.assertIn("make_native_config.py", w)
        self.assertIn("excluded by --setting-sources", run.no_config_warning("stock"))
        self.assertIn("installed rules", run.no_config_warning("jev-on"))

    def test_effort_is_recorded_and_resume_reruns_on_a_different_one(self):
        cfg = self.cfg(("jev-on",))
        n = lambda: len([c for c in self.calls() if "-p" in c["argv"]])
        self.go("--runs", "1", "--arms", "jev-on", "--effort", "high", *cfg)
        self.assertEqual(self.read("jev-on", "t1__r0", "jev.json")["effort"], "high")
        self.go("--runs", "1", "--arms", "jev-on", "--effort", "high", "--resume", *cfg)
        self.assertEqual(n(), 1)
        self.go("--runs", "1", "--arms", "jev-on", "--effort", "low", "--resume", *cfg)
        self.assertEqual(n(), 2)
        self.assertEqual(self.read("jev-on", "t1__r0", "jev.json")["effort"], "low")
        _, out, _ = self.go("--runs", "1", "--arms", "jev-on", "--effort", "low", "--dry-run")
        self.assertIn("CLAUDE_CODE_EFFORT_LEVEL", out)

    def test_effort_flag_sets_child_env(self):
        self.go("--runs", "1", "--arms", "jev-on", "--effort", "high", *self.cfg(("jev-on",)))
        self.assertEqual([c for c in self.calls() if "-p" in c["argv"]][0]["env"].get("CLAUDE_CODE_EFFORT_LEVEL"), "high")
        os.remove(os.path.join(self.fakedir, "calls.jsonl"))
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertIsNone([c for c in self.calls() if "-p" in c["argv"]][0]["env"].get("CLAUDE_CODE_EFFORT_LEVEL"))
        for bad in ("", "ultra", "high\x00"):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                run.parse_args(["--tasks", "t", "--out", "o", "--model", "claude-sonnet-5-5", "--effort", bad])

    def test_parallel_team_disables_codex_qa_for_jev_on_only(self):
        def codex_flags():
            self.go("--parallel-team", "--runs", "1", *self.cfg(("stock", "jev-on")))
            return {("jev-on" if "--append-system-prompt" not in c["argv"] else "stock"): c["env"]["JEV_CODEX_DISABLED"]
                    for c in self.calls() if "-p" in c["argv"]}
        self.assertEqual(codex_flags(), {"jev-on": "1", "stock": None})
        _, out, _ = self.go("--parallel-team", "--runs", "1", "--dry-run", *self.cfg(("stock", "jev-on")))
        self.assertIn("JEV_CODEX_DISABLED", out.split("arm=jev-on")[1].split("env (extra names)")[1])
        os.remove(os.path.join(self.fakedir, "calls.jsonl"))
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertIsNone([c for c in self.calls() if "-p" in c["argv"]][0]["env"]["JEV_CODEX_DISABLED"])

    def test_integration_metric_comes_from_the_verifier(self):
        with open(os.path.join(self.tasks, "t1", "hidden", "test_hidden.py"), "a") as f:
            f.write('\nprint("JEV_INTEGRATION_TESTS=2/3")\n')
        _, output, _ = self.go("--parallel-team", "--runs", "1", *self.cfg(("stock", "jev-on")))
        for arm in ("stock", "jev-on"):
            meta = self.read(arm, "t1__r0", "jev.json")["parallel_team"]
            self.assertEqual(meta["integration_tests"], {"passed": 2, "total": 3})
        self.assertIn("integration=2/3", output)

    def test_parallelism_requires_overlapping_builder_lifetimes(self):
        def call(i, agent="jev-builder"):
            return {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Agent", "id": "tool" + str(i),
                 "input": {"subagent_type": agent, "run_in_background": True}}
            ]}}

        def event(i, start):
            return {"type": "system", "subtype": "task_started" if start else "task_notification",
                    "task_type": "local_agent", "task_id": str(i), "tool_use_id": "tool" + str(i),
                    "status": "running" if start else "completed"}

        calls = [call(i) for i in range(3)] + [call(9, "jev-reviewer")]
        sequential = [event(i, start) for i in range(3) for start in (True, False)]
        overlapping = [event(i, True) for i in (0, 1, 9, 2)] + [event(i, False) for i in (0, 1, 2, 9)]
        for events, started, expected in ((sequential, 3, 1), (overlapping, 3, 3),
                                          (overlapping[:-3], 3, 1), ([], 0, 0)):
            with self.subTest(expected=expected):
                stream = "\n".join(map(json.dumps, calls + events))
                parsed = trial.parse_stream(stream)
                self.assertEqual(parsed["builders_started"], started)
                self.assertEqual(parsed["peak_parallel_builders"], expected)


class TestErrors(Base):
    def run_case(self, sc, *extra):
        out = self.last_out = tempfile.mkdtemp(dir=self.tmp)
        self.scenario(sc)
        self.go("--runs", "1", "--arms", "jev-on", *(list(extra) + self.cfg(("jev-on",))), out=out)
        return (self.read("jev-on", "t1__r0", "result.json", out=out),
                self.read("jev-on", "t1__r0", "jev.json", out=out))

    def assert_errored(self, res, jev):
        self.assertIsNone(res["verifier_result"])
        self.assertIsNotNone(res["exception_info"])
        for k in ("exception_type", "exception_message", "exception_traceback", "occurred_at"):
            self.assertIn(k, res["exception_info"])
        self.assertTrue(jev["errored"])
        self.assertTrue(jev["errored_reason"])

    def test_error_during_execution_is_errored(self):
        res, jev = self.run_case({"result": dict(GOOD_RESULT, subtype="error_during_execution", is_error=True),
                                  "session_id": "s", "write": SOLUTION})
        self.assert_errored(res, jev)
        self.assertIsNotNone(res["agent_result"])

    def test_a_timeout_is_still_scored(self):
        res, jev = self.run_case({"result": GOOD_RESULT, "sleep": 30, "session_id": "s"}, "--timeout-s", "1")
        self.assertIn("timeout", jev["errored_reason"])
        self.assertIsNotNone(res["exception_info"])
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 0)

    def test_a_missing_result_is_errored(self):
        for code in (0, 1):
            res, jev = self.run_case({"result": None, "exit": code, "session_id": "s", "write": SOLUTION})
            self.assert_errored(res, jev)
            self.assertIsNone(res["agent_result"])

    def test_a_rate_limit_line_is_errored(self):
        res, jev = self.run_case({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                  "stderr": "API Error: 429 Rate limit exceeded"})
        self.assert_errored(res, jev)
        res, jev = self.run_case({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                  "raw_before": ["Claude AI usage limit reached"]})
        self.assert_errored(res, jev)
        res, jev = self.run_case({"result": dict(GOOD_RESULT, is_error=True, result="authentication_error 401"),
                                  "session_id": "s", "write": SOLUTION})
        self.assert_errored(res, jev)

    def test_numbers_and_agent_text_do_not_look_like_rate_limits(self):
        res, jev = self.run_case({"result": dict(GOOD_RESULT, duration_ms=429, total_cost_usd=0.401,
                                                usage={"cache_read_input_tokens": 401}),
                                  "assistant": [[{"type": "text", "text": "handle the rate limit 429"}]],
                                  "session_id": "s", "write": SOLUTION})
        self.assertFalse(jev["errored"])
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 1)


    def test_subagent_task_lines_are_not_scanned(self):
        started = json.dumps({"type": "system", "subtype": "task_started",
                              "description": "Review the admin code that answers 401 on a rate limit"})
        res, jev = self.run_case({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                  "raw_before": [started]})
        self.assertFalse(jev["errored"])
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 1)

    def test_the_init_line_is_not_scanned(self):
        # Real pilot: an MCP tool named show_usage_limits in the init tool list matched usage_limit.
        init = json.dumps({"type": "system", "subtype": "init", "model": "claude-opus-5-5",
                           "tools": ["Bash", "mcp__x__show_usage_limits", "mcp__y__authentication"]})
        res, jev = self.run_case({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                  "raw_before": [init]})
        self.assertFalse(jev["errored"])
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 1)

    def test_an_allowed_rate_limit_event_is_not_an_error(self):
        allowed = json.dumps({"type": "rate_limit_event", "rate_limit_info": {
            "status": "allowed", "rateLimitType": "five_hour", "overageDisabledReason": "out_of_credits"}})
        res, jev = self.run_case({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                  "raw_before": [allowed]})
        self.assertFalse(jev["errored"])
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 1)
        rejected = json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}})
        res, jev = self.run_case({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                  "raw_before": [rejected]})
        self.assert_errored(res, jev)


class TestToolCounts(Base):
    def test_tool_calls_are_counted(self):
        blocks = [
            [{"type": "tool_use", "name": "Agent", "input": {"subagent_type": "jev-builder", "prompt": "x"}}],
            [{"type": "text", "text": "hi"},
             {"type": "tool_use", "name": "Task", "input": {"subagent_type": "jev-architect"}}],
            [{"type": "tool_use", "name": "Skill", "input": {"skill": "superpowers:test-driven-development"}}],
            [{"type": "tool_use", "name": "Bash", "input": {"command": "x/codex-task.sh verify <<EOF"}}],
            [{"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}],
        ]
        self.scenario({"result": GOOD_RESULT, "assistant": blocks, "session_id": "s", "write": SOLUTION})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        jev = self.read("jev-on", "t1__r0", "jev.json")
        self.assertEqual(jev["agent_calls"], 2)
        self.assertEqual(jev["agent_types"], ["jev-builder", "jev-architect"])
        self.assertEqual(jev["skill_calls"], 1)
        self.assertEqual(jev["skills"], ["superpowers:test-driven-development"])
        self.assertEqual(jev["codex_calls"], 1)


class TestPermissionDenied(unittest.TestCase):
    def test_denials_are_counted_total_and_async(self):
        def ev(reason):
            return json.dumps({"type": "system", "subtype": "permission_denied", "tool_name": "Bash",
                               "decision_reason_type": reason})
        text = "\n".join([ev("asyncAgent"), ev("other"), ev("asyncAgent"), ev(None),
                          json.dumps({"type": "system", "subtype": "init"})])
        out = trial.parse_stream(text)
        self.assertEqual((out["permission_denied"], out["permission_denied_async"]), (4, 2))
        out = trial.parse_stream("")
        self.assertEqual((out["permission_denied"], out["permission_denied_async"]), (0, 0))


class TestTelemetry(Base):
    def events(self, arm, text):
        d = os.path.join(self.cfgs[arm], "jev-router")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "events.jsonl"), "w") as f:
            f.write(text)

    def row(self, **kw):
        base = {"event": "route", "sessionId": "sess-1", "stage": "prompt", "source": "jev", "model": "m",
                "agent": "jev-builder", "skill": "tdd", "mutability": "WRITE", "latencyMs": 12, "failure": None}
        base.update(kw)
        return json.dumps(base)

    def test_route_telemetry_is_matched_by_session_id(self):
        cfg = self.cfg(("jev-on",))
        text = "\n".join([
            self.row(sessionId="other", source="cache"),
            self.row(stage="tool", source="x"),
            self.row(source="jev", latencyMs=99),
            self.row(source="cache", latencyMs=1),
            json.dumps({"event": "other", "sessionId": "sess-1"}),
        ]) + "\n"
        os.makedirs(self.cfgs["jev-on"], exist_ok=True)
        self.events("jev-on", text)
        self.go("--runs", "1", "--arms", "jev-on", *cfg)
        jev = self.read("jev-on", "t1__r0", "jev.json")
        self.assertTrue(jev["hook_fired"])
        self.assertEqual(jev["route_source"], "jev")
        self.assertEqual(jev["route_model"], "m")
        self.assertEqual(jev["route_agent"], "jev-builder")
        self.assertEqual(jev["route_skill"], "tdd")
        self.assertEqual(jev["mutability"], "WRITE")
        self.assertEqual(jev["route_latency_ms"], 99)
        self.assertIsNone(jev["failure"])

    def test_a_missing_or_corrupt_events_log_leaves_the_fields_null(self):
        cfg = self.cfg(("jev-on",))
        keys = ["hook_fired", "route_source", "route_model", "route_agent", "route_skill",
                "mutability", "route_latency_ms", "failure"]
        self.go("--runs", "1", "--arms", "jev-on", *cfg)
        jev = self.read("jev-on", "t1__r0", "jev.json")
        self.assertEqual([jev[k] for k in keys], [None] * len(keys))
        shutil.rmtree(self.out)
        self.events("jev-on", "not json\n{broken\n\x00\xff\n[1,2]\n" + self.row(sessionId="zzz") + "\n")
        code, _, _ = self.go("--runs", "1", "--arms", "jev-on", *cfg)
        self.assertEqual(code, 0)
        jev = self.read("jev-on", "t1__r0", "jev.json")
        self.assertEqual([jev[k] for k in keys], [None] * len(keys))
        res = self.read("jev-on", "t1__r0", "result.json")
        self.assertEqual(res["verifier_result"]["rewards"]["reward"], 1)


class TestModes(Base):
    def test_resume_skips_finished_trials(self):
        cfg = self.cfg(("jev-on",))
        self.go("--runs", "2", "--arms", "jev-on", *cfg)
        n = len([c for c in self.calls() if "-p" in c["argv"]])
        self.assertEqual(n, 2)
        # corrupt one result: it must be rerun
        with open(os.path.join(self.out, "jev-on", "t1__r1", "result.json"), "w") as f:
            f.write("{oops")
        code, out, _ = self.go("--runs", "2", "--arms", "jev-on", "--resume", *cfg)
        self.assertEqual(code, 0)
        self.assertEqual(len([c for c in self.calls() if "-p" in c["argv"]]), 3)
        self.assertIn("trials=2", out)
        self.go("--runs", "2", "--arms", "jev-on", "--resume", *cfg)
        self.assertEqual(len([c for c in self.calls() if "-p" in c["argv"]]), 3)
        self.go("--runs", "2", "--arms", "jev-on", *cfg)
        self.assertEqual(len([c for c in self.calls() if "-p" in c["argv"]]), 5)

    def test_dry_run_runs_nothing(self):
        code, out, _ = self.go("--runs", "1", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(self.out))
        self.assertIn("--output-format", out)
        self.assertIn("JEV_DISABLED", out)
        self.assertIn("JEV_BOARD_DISABLED", out)
        self.assertNotIn("JEV_DISABLED=1", out)
        for arm in ("jev-off", "jev-on", "jev-on-noboard"):
            self.assertIn(arm, out)

    def test_summary_and_scoring_command_are_printed(self):
        code, out, _ = self.go("--runs", "1", "--arms", "jev-off,jev-on", *self.cfg(("jev-off", "jev-on")))
        self.assertIn("jev-on: trials=1 solved=1 errored=0", out)
        self.assertIn("jev-off: trials=1 solved=1 errored=0", out)
        self.assertIn("npm run eval:agent -- --arm jev-on=%s --arm jev-off=%s --k 1" % (
            os.path.join(self.out, "jev-on"), os.path.join(self.out, "jev-off")), out)

    def test_only_filters_tasks(self):
        self.make_task("other")
        self.go("--runs", "1", "--arms", "jev-on", "--only", "oth*", *self.cfg(("jev-on",)))
        self.assertEqual(os.listdir(os.path.join(self.out, "jev-on")), ["other__r0"])

    def test_the_task_directory_is_never_modified(self):
        before = tree_hash(self.tasks)
        self.go("--runs", "2", *self.cfg())
        self.assertEqual(tree_hash(self.tasks), before)


class QaRound1(Base):
    def fail_msg(self, *extra, **kw):
        with self.assertRaises(SystemExit) as cm:
            self.go(*extra, **kw)
        return str(cm.exception.code)

    def one_call_env(self, *extra):
        self.go("--runs", "1", "--arms", "jev-on", *(list(extra) + self.cfg(("jev-on",))))
        return [c for c in self.calls() if "-p" in c["argv"]][0]

    # F1 (a)
    def test_f1a_out_inside_equal_to_or_containing_tasks_is_rejected_before_anything_changes(self):
        marker = os.path.join(self.tasks, "t1", "workspace", "solution.py")
        before = tree_hash(self.tasks)
        for out in (os.path.join(self.tasks, "o"), self.tasks, self.tmp):
            for extra in ((), ("--dry-run",)):
                existed = os.path.exists(out)
                with self.assertRaises(SystemExit, msg=out):
                    self.go("--runs", "1", *extra, out=out)
                self.assertEqual(os.path.exists(out), existed, out)
                self.assertFalse(os.path.exists(os.path.join(self.tasks, "o")))
        self.assertTrue(os.path.exists(marker))
        self.assertEqual(tree_hash(self.tasks), before)
        self.assertEqual(self.calls(), [])

    # F1 (b)
    def test_f1b_symlink_escaping_the_workspace_is_rejected_and_naming_the_task(self):
        secret = os.path.join(self.tmp, "secret")
        os.makedirs(secret)
        with open(os.path.join(secret, "key.txt"), "w") as f:
            f.write("s")
        for target in (secret, os.path.join(secret, "key.txt")):
            link = os.path.join(self.tasks, "t1", "workspace", "esc")
            os.symlink(target, link)
            for extra in ((), ("--dry-run",)):
                msg = self.fail_msg("--runs", "1", *extra)
                self.assertIn("t1", msg)
                self.assertIn("symlink", msg)
            os.remove(link)
        self.assertEqual(self.calls(), [])

    def test_f1b_internal_symlinks_are_copied_as_symlinks(self):
        os.symlink("solution.py", os.path.join(self.tasks, "t1", "workspace", "alias"))
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        call = [c for c in self.calls() if "-p" in c["argv"]][0]
        self.assertEqual(call["links"], ["alias"])

    # F1 (c)
    def write_spec(self, **spec):
        base = {"prompt": "Fix f", "test_cmd": [sys.executable, "-m", "unittest", "-q"]}
        base.update(spec)
        base = {k: v for k, v in base.items() if v is not trial_MISSING}
        with open(os.path.join(self.tasks, "t1", "task.json"), "w") as f:
            json.dump(base, f)

    def test_f1c_invalid_tasks_are_errors_naming_task_and_field_before_any_trial(self):
        M = trial_MISSING
        cases = [
            ("test_cmd", {"test_cmd": ""}), ("test_cmd", {"test_cmd": []}),
            ("test_cmd", {"test_cmd": ["python3", 1]}), ("test_cmd", {"test_cmd": "python3 -m unittest"}),
            ("test_cmd", {"test_cmd": M}),
            ("test_timeout_s", {"test_timeout_s": 0}), ("test_timeout_s", {"test_timeout_s": -5}),
            ("test_timeout_s", {"test_timeout_s": "60"}), ("test_timeout_s", {"test_timeout_s": True}),
            ("prompt", {"prompt": ""}), ("prompt", {"prompt": M}), ("prompt", {"prompt": 5}),
            ("prompt", {"prompt": "x", "prompt_file": "p.md"}),
            ("prompt_file", {"prompt": M, "prompt_file": "missing.md"}),
            ("prompt_file", {"prompt": M, "prompt_file": "empty.md"}),
        ]
        with open(os.path.join(self.tasks, "t1", "empty.md"), "w") as f:
            f.write("  \n")
        for field, spec in cases:
            self.write_spec(**spec)
            for extra in ((), ("--dry-run",)):
                msg = self.fail_msg("--runs", "1", *extra)
                self.assertIn("t1", msg, spec)
                self.assertIn(field, msg, spec)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(self.out))

    def test_f1c_workspace_and_hidden_must_be_directories(self):
        for sub in ("workspace", "hidden"):
            d = os.path.join(self.tasks, "t1", sub)
            saved = d + ".bak"
            os.rename(d, saved)
            for make in (lambda: None, lambda: open(d, "w").close()):
                make()
                msg = self.fail_msg("--runs", "1", "--dry-run")
                self.assertIn("t1", msg)
                self.assertIn(sub, msg)
                if os.path.exists(d):
                    os.remove(d)
            os.rename(saved, d)

    def test_f1c_timeout_defaults_to_120_and_prompt_file_works(self):
        self.write_spec(prompt=trial_MISSING, prompt_file="p.md")
        with open(os.path.join(self.tasks, "t1", "p.md"), "w") as f:
            f.write("From file")
        tasks = run.load_tasks(self.tasks, [])
        self.assertEqual(tasks["t1"]["test_timeout_s"], 120)
        self.assertEqual(tasks["t1"]["prompt"], "From file")

    # F2
    def test_f2_exported_jev_disabled_does_not_leak_into_any_arm(self):
        with mock.patch.dict(os.environ, {"JEV_DISABLED": "1", "JEV_CODEX_DISABLED": "1"}):
            code, _, err = self.go("--runs", "1", *self.cfg())
        self.assertEqual(code, 0)
        envs = [c["env"] for c in self.calls() if "-p" in c["argv"]]
        self.assertEqual(len(envs), 3)
        self.assertEqual(sorted([(e["JEV_DISABLED"], e["JEV_CODEX_DISABLED"]) for e in envs], key=str),
                         sorted([("1", None), (None, None), (None, None)], key=str))
        lines = [l for l in err.splitlines() if "ignored" in l]
        self.assertEqual(len(lines), 1, err)
        self.assertIn("JEV_DISABLED", lines[0])
        self.assertIn("JEV_CODEX_DISABLED", lines[0])

    def test_f2_ignored_line_names_only_the_present_variable_and_never_the_value(self):
        with mock.patch.dict(os.environ, {"JEV_DISABLED": "secretvalue"}):
            os.environ.pop("JEV_CODEX_DISABLED", None)
            _, _, err = self.go("--runs", "1", "--dry-run")
        lines = [l for l in err.splitlines() if "ignored" in l]
        self.assertEqual(len(lines), 1, err)
        self.assertIn("JEV_DISABLED", lines[0])
        self.assertNotIn("JEV_CODEX_DISABLED", lines[0])
        self.assertNotIn("secretvalue", err)
        with mock.patch.dict(os.environ):
            os.environ.pop("JEV_DISABLED", None)
            os.environ.pop("JEV_CODEX_DISABLED", None)
            _, _, err = self.go("--runs", "1", "--dry-run")
        self.assertNotIn("ignored", err)

    def test_f2_missing_config_dir_warning_is_also_printed_in_dry_run(self):
        code, _, err = self.go("--runs", "1", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("without an isolated config directory", err)

    # F3
    def test_f3_resume_reruns_unless_result_is_an_object_with_a_task_name_string(self):
        cfg = self.cfg(("jev-on",))
        self.go("--runs", "1", "--arms", "jev-on", *cfg)
        path = os.path.join(self.out, "jev-on", "t1__r0", "result.json")
        n = len([c for c in self.calls() if "-p" in c["argv"]])
        for bad in ("[]", "{}", '{"task_name": 5}', '{"task_name": null}', '"t1"', "7", ""):
            with open(path, "w") as f:
                f.write(bad)
            self.go("--runs", "1", "--arms", "jev-on", "--resume", *cfg)
            n += 1
            self.assertEqual(len([c for c in self.calls() if "-p" in c["argv"]]), n, bad)
            self.assertEqual(self.read("jev-on", "t1__r0", "result.json")["task_name"], "t1")
        self.go("--runs", "1", "--arms", "jev-on", "--resume", *cfg)
        self.assertEqual(len([c for c in self.calls() if "-p" in c["argv"]]), n)

    def test_parallel_team_accepts_one_of_its_arms(self):
        a = run.parse_args(["--tasks", "t", "--out", "o", "--model", "claude-sonnet-5-5", "--parallel-team", "--arms", "jev-on"])
        self.assertEqual(a.arms, ["jev-on"])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            run.parse_args(["--tasks", "t", "--out", "o", "--model", "claude-sonnet-5-5", "--parallel-team", "--arms", "jev-off"])

    def test_f3_claude_bin_with_a_separator_is_made_absolute_once_a_bare_name_is_not(self):
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.tmp)
        a = run.parse_args(["--tasks", "t", "--out", "o", "--model", "claude-sonnet-5-5",
                            "--claude-bin", "fake/claude"])
        self.assertEqual(a.claude_bin, os.path.abspath("fake/claude"))
        self.assertTrue(os.path.isabs(a.claude_bin))
        a = run.parse_args(["--tasks", "t", "--out", "o", "--model", "claude-sonnet-5-5"])
        self.assertEqual(a.claude_bin, "claude")
        code, _, _ = self.go("--runs", "1", "--arms", "jev-on", "--claude-bin", "fake/claude",
                             *self.cfg(("jev-on",)), out="rel-out")
        self.assertEqual(code, 0)
        self.assertEqual(len([c for c in self.calls() if "-p" in c["argv"]]), 1)
        self.assertFalse(self.read("jev-on", "t1__r0", "jev.json", out="rel-out")["errored"])

    # F4
    def test_f4_a_skill_block_without_a_name_still_counts_as_a_call(self):
        blocks = [
            [{"type": "tool_use", "name": "Skill", "input": {"skill": "a:b"}}],
            [{"type": "tool_use", "name": "Skill", "input": {}}],
            [{"type": "tool_use", "name": "Skill"}],
        ]
        self.scenario({"result": GOOD_RESULT, "assistant": blocks, "session_id": "s", "write": SOLUTION})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        jev = self.read("jev-on", "t1__r0", "jev.json")
        self.assertEqual(jev["skill_calls"], 3)
        self.assertEqual(jev["skills"], ["a:b"])

    # F5
    def classify(self, *lines, stderr=""):
        res = json.dumps(dict(type="result", subtype="success", is_error=False, result="done"))
        parsed = trial.parse_stream("\n".join(list(lines) + [res]) + "\n")
        return trial.classify_errored(parsed, False, 0, stderr)

    def test_f5_error_text_in_non_message_json_strings_is_errored(self):
        errored = [
            {"type": "system", "message": "Rate limit exceeded"},
            {"type": "system", "data": {"nested": ["x", "Overloaded"]}},
            {"type": "rate_limit_event", "info": {"detail": "usage limit reached"}},
        ]
        for obj in errored:
            self.assertTrue(self.classify(json.dumps(obj)), obj)
        res = json.dumps({"type": "result", "subtype": "success", "is_error": True,
                          "errors": ["authentication failed"], "result": "done"})
        parsed = trial.parse_stream(res + "\n")
        self.assertTrue(trial.classify_errored(parsed, False, 0, ""))

    def test_f5_numbers_key_names_and_agent_messages_are_not_errors(self):
        fine = [
            {"type": "system", "subtype": "api_retry", "retry_after_ms": 429},
            {"type": "system", "rate_limit_info": {"status": "ok", "overloaded_count": 0}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "add a rate limit"}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "authentication 401"}]}},
        ]
        for obj in fine:
            self.assertIsNone(self.classify(json.dumps(obj)), obj)
        # the agent's own final summary text on a successful run is not infrastructure output
        res = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                          "result": "I added rate limit handling"})
        self.assertIsNone(trial.classify_errored(trial.parse_stream(res + "\n"), False, 0, ""))

    def test_f5_stderr_and_non_json_stdout_are_still_scanned(self):
        self.assertTrue(self.classify(stderr="API Error: 429 Rate limit exceeded"))
        self.assertTrue(self.classify("Claude AI usage limit reached"))

    # F6
    def test_f6_error_max_turns_and_budget_trials_are_still_tested_and_graded_by_hidden_tests(self):
        for sub in ("error_max_turns", "error_max_budget_usd"):
            for write, reward in ((SOLUTION, 1), (WRONG, 0)):
                out = tempfile.mkdtemp(dir=self.tmp)
                self.scenario({"result": dict(GOOD_RESULT, subtype=sub, is_error=True),
                               "session_id": "s", "write": write})
                self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)), out=out)
                res = self.read("jev-on", "t1__r0", "result.json", out=out)
                jev = self.read("jev-on", "t1__r0", "jev.json", out=out)
                self.assertEqual(res["verifier_result"]["rewards"]["reward"], reward, sub)
                self.assertIsNone(res["exception_info"], sub)
                self.assertFalse(jev["errored"])
                self.assertEqual(jev["subtype"], sub)

    # F7
    def test_f7a_trajectory_is_always_written(self):
        for sc, want in (({"result": None, "exit": 1}, None),
                         ({"result": {k: v for k, v in GOOD_RESULT.items() if k != "num_turns"}}, None),
                         ({"result": GOOD_RESULT}, 7)):
            out = tempfile.mkdtemp(dir=self.tmp)
            self.scenario(dict(sc, session_id="s", write=SOLUTION))
            self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)), out=out)
            self.assertEqual(self.read("jev-on", "t1__r0", "agent", "trajectory.json", out=out),
                             {"final_metrics": {"total_steps": want}})

    def test_f7b_raw_usage_is_kept_unchanged(self):
        raw = dict(GOOD_RESULT["usage"], service_tier="standard",
                   server_tool_use={"web_search_requests": 2}, extra=[1, 2])
        self.scenario({"result": dict(GOOD_RESULT, usage=raw), "session_id": "s", "write": SOLUTION})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        jev = self.read("jev-on", "t1__r0", "jev.json")
        self.assertEqual(jev["usage_raw"], raw)
        self.assertEqual(jev["usage"]["input_tokens"], 100)
        out = tempfile.mkdtemp(dir=self.tmp)
        self.scenario({"result": None, "exit": 1, "session_id": "s"})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)), out=out)
        self.assertIsNone(self.read("jev-on", "t1__r0", "jev.json", out=out)["usage_raw"])

    def route(self, rows):
        d = os.path.join(self.cfgs["jev-on"], "jev-router")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "events.jsonl"), "w") as f:
            for r in rows:
                f.write(json.dumps(dict({"event": "route", "sessionId": "sess-1", "stage": "prompt"}, **r)) + "\n")
        shutil.rmtree(self.out, True)
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        return self.read("jev-on", "t1__r0", "jev.json")

    def test_f7c_hook_fired_needs_a_prompt_stage_row_and_tool_rows_are_counted(self):
        self.cfg(("jev-on",))
        jev = self.route([{"stage": "tool"}, {"stage": "tool"}])
        self.assertIsNone(jev["hook_fired"])
        self.assertEqual(jev["tool_route_rows"], 2)
        jev = self.route([{"stage": "tool"}, {"source": "jev"}, {"stage": "tool"},
                          {"stage": "tool", "sessionId": "other"}])
        self.assertTrue(jev["hook_fired"])
        self.assertEqual(jev["tool_route_rows"], 2)
        self.assertEqual(jev["route_source"], "jev")
        jev = self.route([{"source": "jev"}])
        self.assertTrue(jev["hook_fired"])
        self.assertEqual(jev["tool_route_rows"], 0)
        jev = self.route([{"sessionId": "other"}])
        self.assertIsNone(jev["hook_fired"])
        self.assertIsNone(jev["tool_route_rows"])

    def test_f7d_agent_logs_are_the_exact_bytes_the_process_produced(self):
        out_raw = b"plain \xff line\r\nsecond\r\n"
        err_raw = b"warn \xfe\r\nlast"
        self.scenario({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                       "raw_stdout_hex": out_raw.hex(), "raw_stderr_hex": err_raw.hex()})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        d = os.path.join(self.out, "jev-on", "t1__r0", "agent")
        with open(os.path.join(d, "stdout.jsonl"), "rb") as f:
            self.assertIn(out_raw, f.read())
        with open(os.path.join(d, "stderr.txt"), "rb") as f:
            self.assertEqual(f.read(), err_raw)

    # F8
    def test_f8_example_prompts_state_ascii_and_the_hidden_tests_pin_non_ascii(self):
        root = os.path.join(HERE, "tasks-example")
        for tid, hidden in (("slugify", "test_slugify.py"), ("word-freq", "test_wordfreq.py")):
            with open(os.path.join(root, tid, "task.json"), encoding="utf-8") as f:
                self.assertIn("ASCII letters and digits", json.load(f)["prompt"], tid)
            with open(os.path.join(root, tid, "hidden", hidden), encoding="utf-8") as f:
                self.assertIn("Café", f.read(), tid)

    # F9
    def test_f9_scoring_command_uses_absolute_shell_quoted_paths(self):
        import shlex
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.tmp)
        for rel in ("rel-out", "dir with space/out"):
            code, out, _ = self.go("--runs", "1", "--arms", "jev-off,jev-on", *self.cfg(("jev-off", "jev-on")),
                                   out=rel)
            line = [l for l in out.splitlines() if "npm run eval:agent" in l][0]
            parts = shlex.split(line.strip())
            arms = [p for p in parts if p.startswith(("jev-on=", "jev-off="))]
            self.assertEqual(len(arms), 2, line)
            for p in arms:
                path = p.split("=", 1)[1]
                self.assertTrue(os.path.isabs(path), line)
                self.assertTrue(os.path.isdir(path), line)
            self.assertEqual(parts[:3], ["cd", ROUTER_DIR, "&&"])
            self.assertEqual(parts[-2:], ["--k", "1"])


ROUTER_DIR = os.path.join(os.path.dirname(os.path.dirname(HERE)), "jev-harness-router")


def strict_load(path):
    def bad(c):
        raise ValueError("non-finite constant " + c)
    with open(path, encoding="utf-8") as f:
        return json.loads(f.read(), parse_constant=bad)


class QaRound2(Base):
    def fail_msg(self, *extra, **kw):
        with self.assertRaises(SystemExit) as cm:
            self.go(*extra, **kw)
        self.assertNotEqual(cm.exception.code, 0)
        return str(cm.exception.code)

    def raw_spec(self, text):
        with open(os.path.join(self.tasks, "t1", "task.json"), "w") as f:
            f.write(text)

    def spec(self, **kw):
        base = {"prompt": "Fix f", "test_cmd": [sys.executable, "-m", "unittest", "-q"]}
        base.update(kw)
        base = {k: v for k, v in base.items() if v is not trial_MISSING}
        self.raw_spec(json.dumps(base))

    def both_modes_fail(self, *names):
        for extra in ((), ("--dry-run",)):
            msg = self.fail_msg("--runs", "1", "--arms", "jev-on", *extra)
            for n in names:
                self.assertIn(n, msg)
        self.assertEqual(self.calls(), [])

    def agent_calls(self):
        return [c for c in self.calls() if "-p" in c["argv"]]

    def one(self, sc, *extra, out=None):
        out = out or tempfile.mkdtemp(dir=self.tmp)
        self.scenario(sc)
        code, so, se = self.go("--runs", "1", "--arms", "jev-on", *(list(extra) + self.cfg(("jev-on",))), out=out)
        self.assertEqual(code, 0, se)
        d = os.path.join(out, "jev-on", "t1__r0")
        return strict_load(os.path.join(d, "result.json")), strict_load(os.path.join(d, "jev.json")), d

    # G1 (a)
    def test_g1a_workspace_hidden_and_reference_must_be_real_directories_not_symlinks(self):
        base = os.path.join(self.tasks, "t1")
        for sub in ("workspace", "hidden", "reference"):
            path, real = os.path.join(base, sub), os.path.join(self.tmp, "real-" + sub)
            if sub == "reference":
                os.makedirs(real)
            else:
                os.rename(path, real)
            os.symlink(real, path)
            self.both_modes_fail("t1", sub)
            os.remove(path)
            if sub != "reference":
                os.rename(real, path)
        os.makedirs(os.path.join(base, "reference"))
        self.assertEqual(self.go("--runs", "1", "--dry-run")[0], 0)

    # G1 (b)
    def test_g1b_absolute_workspace_symlinks_are_rejected_even_to_an_inside_target(self):
        ws = os.path.join(self.tasks, "t1", "workspace")
        os.symlink(os.path.join(ws, "solution.py"), os.path.join(ws, "abs"))
        self.both_modes_fail("t1", "workspace", "symlink")
        os.remove(os.path.join(ws, "abs"))
        os.makedirs(os.path.join(ws, "sub"))
        os.symlink("../solution.py", os.path.join(ws, "sub", "rel"))
        self.assertEqual(self.go("--runs", "1", "--dry-run")[0], 0)

    # G1 (c)
    def test_g1c_prompt_file_must_be_a_regular_file_directly_in_the_task_directory(self):
        base = os.path.join(self.tasks, "t1")
        os.makedirs(os.path.join(base, "reference"))
        os.makedirs(os.path.join(base, "sub"))
        os.makedirs(os.path.join(base, "pdir"))
        for rel in ("hidden/p.md", "reference/p.md", "sub/p.md", "p.md"):
            with open(os.path.join(base, rel), "w") as f:
                f.write("prompt text")
        with open(os.path.join(self.tasks, "outside.md"), "w") as f:
            f.write("prompt text")
        os.symlink("p.md", os.path.join(base, "link.md"))
        for pf in ("hidden/p.md", "reference/p.md", "sub/p.md", "../outside.md", "link.md", "pdir",
                   "p\x00.md", os.path.join(base, "p.md")):
            self.spec(prompt=trial_MISSING, prompt_file=pf)
            self.both_modes_fail("t1", "prompt_file")
        self.spec(prompt=trial_MISSING, prompt_file="p.md")
        self.assertEqual(self.go("--runs", "1", "--dry-run")[0], 0)

    # G1 (d)
    def test_g1d_a_selected_directory_without_a_task_json_file_is_an_error_naming_it(self):
        os.makedirs(os.path.join(self.tasks, "broken"))
        self.both_modes_fail("broken", "task.json")
        self.assertEqual(self.go("--runs", "1", "--dry-run", "--only", "t1")[0], 0)
        os.makedirs(os.path.join(self.tasks, "broken", "task.json"))
        self.both_modes_fail("broken", "task.json")
        shutil.rmtree(os.path.join(self.tasks, "broken"))
        # loose files and caches next to the tasks are not tasks
        with open(os.path.join(self.tasks, "README.md"), "w") as f:
            f.write("x")
        os.makedirs(os.path.join(self.tasks, "__pycache__"))
        self.assertEqual(self.go("--runs", "1", "--dry-run")[0], 0)

    def test_g1d_a_missing_tasks_directory_is_an_error_not_a_crash(self):
        with self.assertRaises(SystemExit) as cm:
            run.main(["--tasks", os.path.join(self.tmp, "nope"), "--out", self.out,
                      "--model", "claude-sonnet-5-5", "--dry-run"])
        self.assertIn("--tasks", str(cm.exception.code))

    # G1 (e)
    def test_g1e_test_timeout_must_be_finite_and_positive(self):
        for lit in ("NaN", "Infinity", "-Infinity", "1e400"):
            self.raw_spec('{"prompt": "Fix f", "test_cmd": ["python3"], "test_timeout_s": %s}' % lit)
            self.both_modes_fail("t1", "test_timeout_s")

    def test_g1e_cli_timeout_and_max_turns_must_be_finite_and_positive(self):
        for flag, value in (("--timeout-s", "nan"), ("--timeout-s", "inf"), ("--timeout-s", "0"),
                            ("--timeout-s", "-1"), ("--max-turns", "0"), ("--max-turns", "-3")):
            with self.assertRaises(SystemExit, msg=value) as cm, \
                    contextlib.redirect_stderr(io.StringIO()):
                self.go("--runs", "1", "--dry-run", flag, value)
            self.assertNotEqual(cm.exception.code, 0, (flag, value))

    # G1 (f)
    def test_g1f_nul_in_prompt_or_test_cmd_is_rejected(self):
        self.spec(prompt="a\x00b")
        self.both_modes_fail("t1", "prompt")
        self.spec(test_cmd=[sys.executable, "-c\x00"])
        self.both_modes_fail("t1", "test_cmd")
        with open(os.path.join(self.tasks, "t1", "p.md"), "w") as f:
            f.write("a\x00b")
        self.spec(prompt=trial_MISSING, prompt_file="p.md")
        self.both_modes_fail("t1", "prompt_file")

    def test_g1f_nul_in_string_options_is_rejected(self):
        for extra in (("--allowed-tools", "Read\x00"), ("--permission-mode", "plan\x00"),
                      ("--claude-bin", "cl\x00aude")):
            with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
                self.go("--runs", "1", "--dry-run", *extra)
            self.assertNotEqual(cm.exception.code, 0, extra)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.go("--runs", "1", "--dry-run", model="claude-sonnet-5-5\x00x")

    # G2
    def test_g2_out_at_the_filesystem_root_is_rejected(self):
        msg = self.fail_msg("--runs", "1", "--dry-run", out="/")
        self.assertIn("--out", msg)

    def test_g2_an_arm_directory_symlinked_into_the_tasks_tree_stops_the_run(self):
        before = tree_hash(self.tasks)
        os.makedirs(self.out)
        os.symlink(os.path.join(self.tasks, "t1"), os.path.join(self.out, "jev-on"))
        msg = self.fail_msg("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertIn("jev-on", msg)
        self.assertEqual(tree_hash(self.tasks), before)
        self.assertFalse(os.path.exists(os.path.join(self.tasks, "t1", "t1__r0")))
        os.remove(os.path.join(self.out, "jev-on"))
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        os.symlink(elsewhere, os.path.join(self.out, "jev-on"))
        self.fail_msg("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertEqual(os.listdir(elsewhere), [])

    def test_g2_a_trial_directory_that_is_a_symlink_is_replaced_not_followed(self):
        keep = os.path.join(self.tmp, "keep")
        os.makedirs(keep)
        with open(os.path.join(keep, "k.txt"), "w") as f:
            f.write("k")
        os.makedirs(os.path.join(self.out, "jev-on"))
        os.symlink(keep, os.path.join(self.out, "jev-on", "t1__r0"))
        code, _, _ = self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertEqual(code, 0)
        self.assertEqual(os.listdir(keep), ["k.txt"])
        self.assertFalse(os.path.islink(os.path.join(self.out, "jev-on", "t1__r0")))
        self.assertEqual(self.read("jev-on", "t1__r0", "result.json")["verifier_result"]["rewards"]["reward"], 1)

    # G3
    def hidden_with_data_dir(self):
        hidden = os.path.join(self.tasks, "t1", "hidden")
        os.makedirs(os.path.join(hidden, "data"))
        with open(os.path.join(hidden, "data", "expected.txt"), "w") as f:
            f.write("1")
        with open(os.path.join(hidden, "test_hidden.py"), "w") as f:
            f.write("import unittest\nimport solution\n\n\nclass T(unittest.TestCase):\n"
                    "    def test_f(self):\n        with open('data/expected.txt') as fh:\n"
                    "            self.assertEqual(solution.f(), int(fh.read()))\n")

    def assert_rewarded(self, res, jev):
        self.assertIsNone(res["exception_info"], res)
        self.assertEqual(res["verifier_result"], {"rewards": {"reward": 1}})
        self.assertFalse(jev["errored"])

    def test_g3_a_file_or_directory_of_the_wrong_kind_is_replaced_by_the_overlay(self):
        self.hidden_with_data_dir()
        res, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s",
                                "write": dict(SOLUTION, data="agent file")})
        self.assert_rewarded(res, jev)
        res, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                "mkdir": ["test_hidden.py/inner"]})
        self.assert_rewarded(res, jev)

    def test_g3_symlinks_left_by_the_agent_are_never_followed_by_the_overlay(self):
        self.hidden_with_data_dir()
        outside = os.path.join(self.tmp, "outside.txt")
        with open(outside, "w") as f:
            f.write("keep")
        outdir = os.path.join(self.tmp, "outdir")
        os.makedirs(outdir)
        res, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                "symlink": {"test_hidden.py": outside, "data": outdir}})
        with open(outside) as f:
            self.assertEqual(f.read(), "keep")
        self.assertEqual(os.listdir(outdir), [])
        self.assert_rewarded(res, jev)

    def test_g3_an_exception_in_the_overlay_records_an_errored_trial_and_the_run_continues(self):
        self.scenario({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION})
        with mock.patch.object(run, "overlay_hidden", side_effect=RuntimeError("boom"), create=True):
            code, out, _ = self.go("--runs", "2", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertEqual(code, 0)
        calls = self.agent_calls()
        self.assertEqual(len(calls), 2)
        for r, call in enumerate(calls):
            d = os.path.join(self.out, "jev-on", "t1__r%d" % r)
            res = strict_load(os.path.join(d, "result.json"))
            jev = strict_load(os.path.join(d, "jev.json"))
            self.assertIsNone(res["verifier_result"])
            self.assertEqual(res["exception_info"]["exception_message"], "verifier_setup_failed")
            self.assertIn("boom", res["exception_info"]["exception_traceback"])
            self.assertEqual(jev["errored_reason"], "verifier_setup_failed")
            self.assertTrue(jev["errored"])
            with open(os.path.join(d, "agent", "stdout.jsonl"), "rb") as f:
                self.assertIn(b'"type": "result"', f.read())
            self.assertTrue(os.path.isfile(os.path.join(d, "agent", "stderr.txt")))
            self.assertTrue(os.path.isfile(os.path.join(d, "agent", "trajectory.json")))
            with open(os.path.join(d, "verifier", "test-output.txt")) as f:
                self.assertIn("boom", f.read())
            self.assertFalse(os.path.exists(call["cwd"]))
        self.assertIn("errored=2", out)

    def test_g3_a_test_command_that_cannot_start_is_a_verifier_setup_failure(self):
        self.spec(test_cmd=[os.path.join(self.tmp, "no-such-binary")], test_timeout_s=60)
        res, jev, d = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION})
        self.assertIsNone(res["verifier_result"])
        self.assertEqual(jev["errored_reason"], "verifier_setup_failed")
        with open(os.path.join(d, "verifier", "test-output.txt")) as f:
            self.assertIn("no-such-binary", f.read())

    def test_g3_a_daemon_left_holding_the_test_pipes_does_not_hang_the_run(self):
        import time
        pidfile = os.path.join(self.tmp, "daemon.pid")
        with open(os.path.join(self.tasks, "t1", "hidden", "test_daemon.py"), "w") as f:
            f.write("import subprocess, sys, unittest\n"
                    "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],"
                    " start_new_session=True)\n"
                    "open(%r, 'w').write(str(p.pid))\n"
                    "class D(unittest.TestCase):\n    def test_ok(self):\n        pass\n" % pidfile)

        def kill():
            try:
                with open(pidfile) as fh:
                    os.kill(int(fh.read()), 9)
            except (OSError, ValueError):
                pass
        self.addCleanup(kill)
        self.spec(test_timeout_s=3)
        t0 = time.monotonic()
        res, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION})
        self.assertLess(time.monotonic() - t0, 25)
        self.assertIsNotNone(res["verifier_result"])

    # G4
    def test_g4_hidden_tests_get_the_switch_stripped_base_env_without_arm_variables(self):
        with open(os.path.join(self.tasks, "t1", "hidden", "test_env.py"), "w") as f:
            f.write("import json, os, unittest\nclass E(unittest.TestCase):\n    def test_env(self):\n"
                    "        print('ENV=' + json.dumps({k: os.environ.get(k) for k in "
                    "['JEV_DISABLED', 'JEV_CODEX_DISABLED', 'CLAUDE_CONFIG_DIR', 'KEEP_ME']}))\n")
        with mock.patch.dict(os.environ, {"JEV_DISABLED": "1", "JEV_CODEX_DISABLED": "1",
                                          "CLAUDE_CONFIG_DIR": "/parent/cfg", "KEEP_ME": "yes"}):
            code, _, _ = self.go("--runs", "1", "--arms", "jev-off,jev-on-noqa",
                                 *self.cfg(("jev-off", "jev-on-noqa")))
        self.assertEqual(code, 0)
        for arm in ("jev-off", "jev-on-noqa"):
            with open(os.path.join(self.out, arm, "t1__r0", "verifier", "test-output.txt")) as f:
                line = [l for l in f.read().splitlines() if l.startswith("ENV=")][0]
            self.assertEqual(json.loads(line[4:]), {"JEV_DISABLED": None, "JEV_CODEX_DISABLED": None,
                                                    "CLAUDE_CONFIG_DIR": "/parent/cfg", "KEEP_ME": "yes"})
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            readme = " ".join(f.read().split())
        self.assertIn("The hidden tests run with the same switch-stripped base environment as the agent "
                      "minus the arm variables: `JEV_DISABLED` and `JEV_CODEX_DISABLED` absent, "
                      "`CLAUDE_CONFIG_DIR` not set by the runner.", readme)

    # G5
    def test_g5_valid_result_rejects_non_finite_literals(self):
        path = os.path.join(self.tmp, "r.json")
        for lit in ("NaN", "Infinity", "-Infinity"):
            with open(path, "w") as f:
                f.write('{"task_name": "t1", "x": %s}' % lit)
            self.assertIsNone(run.valid_result(path), lit)
        with open(path, "w") as f:
            f.write('{"task_name": "t1"}')
        self.assertEqual(run.valid_result(path), {"task_name": "t1"})

    def test_g5_summary_reads_skipped_results_defensively(self):
        cfg = self.cfg(("jev-on",))
        self.go("--runs", "1", "--arms", "jev-on", *cfg)
        path = os.path.join(self.out, "jev-on", "t1__r0", "result.json")
        cases = [
            ({"verifier_result": "x"}, (0, 0)),
            ({"verifier_result": {"rewards": [1]}}, (0, 0)),
            ({"verifier_result": {"rewards": "1"}}, (0, 0)),
            ({"verifier_result": {"rewards": {"reward": True}}}, (0, 0)),
            ({"verifier_result": {"rewards": {"reward": "1"}}}, (0, 0)),
            ({"verifier_result": None, "exception_info": {}}, (0, 1)),
            ({"verifier_result": [], "exception_info": {"x": 1}}, (0, 1)),
            ({"verifier_result": {"rewards": {"reward": 1}}, "exception_info": "x"}, (1, 0)),
            ({"verifier_result": {"rewards": {"reward": 1}}, "exception_info": {"x": 1}}, (1, 0)),
            ({"verifier_result": {"rewards": {"reward": 1.0}}}, (1, 0)),
        ]
        for body, (solved, errored) in cases:
            with open(path, "w") as f:
                json.dump(dict(body, task_name="t1"), f)
            code, out, _ = self.go("--runs", "1", "--arms", "jev-on", "--resume", *cfg)
            self.assertEqual(code, 0, body)
            self.assertIn("jev-on: trials=1 solved=%d errored=%d" % (solved, errored), out, body)
        self.assertEqual(len(self.agent_calls()), 1)

    # G5, same class: non-finite constants from the stream or the router log never reach artifacts
    def test_g5_non_finite_numbers_in_the_stream_or_router_log_keep_artifacts_strict_json(self):
        self.cfg(("jev-on",))
        d = os.path.join(self.cfgs["jev-on"], "jev-router")
        os.makedirs(d)
        with open(os.path.join(d, "events.jsonl"), "w") as f:
            f.write('{"event": "route", "sessionId": "s", "stage": "prompt", "latencyMs": NaN}\n')
        self.one({"result": dict(GOOD_RESULT, total_cost_usd=float("nan")), "session_id": "s",
                  "write": SOLUTION})  # strict_load inside one() raises on NaN/Infinity

    # G6
    def test_g6a_stdout_is_split_on_newline_only(self):
        for sep in (" ", " ", "\x85"):
            line = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                               "result": "a%sb" % sep, "session_id": "s"}, ensure_ascii=False)
            parsed = trial.parse_stream(line + "\n")
            self.assertIsNotNone(parsed["result"], repr(sep))
            self.assertIsNone(trial.classify_errored(parsed, False, 0, ""), repr(sep))

    def test_g6b_top_level_strings_and_arrays_are_scanned(self):
        res = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "done"})
        for line in ('"Rate limit exceeded"', '["x", {"detail": "Overloaded"}]'):
            parsed = trial.parse_stream(line + "\n" + res + "\n")
            self.assertTrue(trial.classify_errored(parsed, False, 0, ""), line)
        parsed = trial.parse_stream("429\n" + res + "\n")
        self.assertIsNone(trial.classify_errored(parsed, False, 0, ""))

    def test_g6c_only_a_success_result_line_has_its_summary_skipped(self):
        def cls(**kw):
            obj = dict({"type": "result", "subtype": "success", "is_error": False,
                        "result": "Rate limit hit"}, **kw)
            return trial.classify_errored(trial.parse_stream(json.dumps(obj) + "\n"), False, 0, "")
        self.assertIsNone(cls())
        self.assertTrue(cls(subtype="error_max_turns"))
        self.assertTrue(cls(subtype=None))
        self.assertTrue(cls(is_error=True))

    # G7
    def test_g7_a_claude_binary_that_cannot_start_leaves_empty_raw_logs(self):
        missing = os.path.join(self.tmp, "nope", "claude")
        res, jev, d = self.one({"result": GOOD_RESULT}, "--claude-bin", missing)
        for name in ("stdout.jsonl", "stderr.txt"):
            self.assertEqual(os.path.getsize(os.path.join(d, "agent", name)), 0, name)
        msg = res["exception_info"]["exception_message"]
        self.assertIn(missing, msg)
        self.assertEqual(jev["errored_reason"], msg)
        self.assertIsNone(res["verifier_result"])

    # G8
    def test_g8_examples_classify_original_characters(self):
        root = os.path.join(HERE, "tasks-example")
        for tid, hidden in (("slugify", "test_slugify.py"), ("word-freq", "test_wordfreq.py")):
            with open(os.path.join(root, tid, "task.json"), encoding="utf-8") as f:
                prompt = json.load(f)["prompt"]
            self.assertIn("original characters", prompt, tid)
            self.assertIn("K İ", prompt, tid)
            with open(os.path.join(root, tid, "hidden", hidden), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("K \\u0130", text, tid)
            self.assertIn("\\u212a", text, tid)

    # G9
    def score_lines(self, arms):
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.tmp)
        out = tempfile.mkdtemp(dir=self.tmp)
        code, so, _ = self.go("--runs", "1", "--arms", ",".join(arms), *self.cfg(arms), out=out)
        self.assertEqual(code, 0)
        return so, [l for l in so.splitlines() if "npm run eval:agent" in l]

    def pairs(self, lines):
        import shlex
        got = []
        for line in lines:
            parts = shlex.split(line.strip())
            self.assertEqual(parts[:3], ["cd", ROUTER_DIR, "&&"], line)
            got.append(tuple(p.split("=", 1)[0] for i, p in enumerate(parts) if i and parts[i - 1] == "--arm"))
        return got

    def test_g9_one_scoring_command_per_pair_with_jev_off_second_and_an_absolute_cd(self):
        self.assertTrue(os.path.isabs(ROUTER_DIR))
        _, lines = self.score_lines(("jev-off", "jev-on", "jev-on-noqa"))
        self.assertEqual(self.pairs(lines), [("jev-on", "jev-off"), ("jev-on-noqa", "jev-off"),
                                             ("jev-on", "jev-on-noqa")])
        _, lines = self.score_lines(("jev-on-noqa", "jev-off"))
        self.assertEqual(self.pairs(lines), [("jev-on-noqa", "jev-off")])
        _, lines = self.score_lines(("jev-on-noqa", "jev-on"))
        self.assertEqual(self.pairs(lines), [("jev-on", "jev-on-noqa")])
        _, lines = self.score_lines(("jev-off", "jev-on-noboard", "jev-on"))
        self.assertEqual(self.pairs(lines), [("jev-on", "jev-off"), ("jev-on-noboard", "jev-off"),
                                             ("jev-on", "jev-on-noboard")])
        so, lines = self.score_lines(("jev-on",))
        self.assertEqual(lines, [])
        self.assertIn("score with: needs two arms", so)


class QaRound3(Base):
    def agent_calls(self):
        return [c for c in self.calls() if "-p" in c["argv"]]

    def rm_agent_dirs(self):
        # `rm -rf` copes with trees too deep for the path limit; only temp dirs the fake ran in.
        for c in self.agent_calls():
            if os.path.basename(c["cwd"]).startswith("jev-local-") and os.path.lexists(c["cwd"]):
                subprocess.run(["rm", "-rf", "--", c["cwd"]], check=False)

    def one(self, sc, *extra, out=None):
        out = out or tempfile.mkdtemp(dir=self.tmp)
        self.scenario(sc)
        code, so, se = self.go("--runs", "1", "--arms", "jev-on", *(list(extra) + self.cfg(("jev-on",))), out=out)
        self.assertEqual(code, 0, se)
        d = os.path.join(out, "jev-on", "t1__r0")
        return strict_load(os.path.join(d, "result.json")), strict_load(os.path.join(d, "jev.json")), d

    def raw_result(self, **fields):
        """A result line written verbatim (so literals such as 1e400 reach the parser)."""
        body = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 3,
                "session_id": "s", "result": "done"}
        body.update({k: v for k, v in fields.items() if not isinstance(v, str) or not v.startswith("RAW:")})
        text = json.dumps(body)[:-1]
        for k, v in fields.items():
            if isinstance(v, str) and v.startswith("RAW:"):
                text += ', "%s": %s' % (k, v[4:])
        return text + "}"

    # H1
    def test_h1_a_very_deep_agent_tree_is_removed_after_the_artifacts_and_the_run_continues(self):
        self.addCleanup(self.rm_agent_dirs)
        self.scenario({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION, "deep": 3000})
        code, _, err = self.go("--runs", "2", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertEqual(code, 0, err)
        calls = self.agent_calls()
        self.assertEqual(len(calls), 2)
        for r, call in enumerate(calls):
            d = os.path.join(self.out, "jev-on", "t1__r%d" % r)
            strict_load(os.path.join(d, "result.json"))
            jev = strict_load(os.path.join(d, "jev.json"))
            self.assertIsNone(jev["cleanup_error"])
            self.assertFalse(os.path.lexists(call["cwd"]))

    def test_h1_a_failing_cleanup_is_recorded_and_never_aborts_the_run(self):
        self.addCleanup(self.rm_agent_dirs)
        self.scenario({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION})
        seen = []

        def boom(path):
            # every artifact file must already exist when cleanup is attempted
            d = os.path.join(self.out, "jev-on", "t1__r%d" % len(seen))
            seen.append([os.path.isfile(os.path.join(d, *p)) for p in (
                ("result.json",), ("jev.json",), ("agent", "trajectory.json"), ("agent", "stdout.jsonl"),
                ("agent", "stderr.txt"), ("verifier", "test-output.txt"))])
            raise RecursionError("too deep")
        with mock.patch.object(run, "remove_tree", side_effect=boom, create=True):
            code, _, err = self.go("--runs", "2", "--arms", "jev-on", *self.cfg(("jev-on",)))
        self.assertEqual(code, 0, err)
        self.assertEqual(seen, [[True] * 6, [True] * 6])
        calls = self.agent_calls()
        self.assertEqual(len(calls), 2)
        for r, call in enumerate(calls):
            d = os.path.join(self.out, "jev-on", "t1__r%d" % r)
            self.assertEqual(strict_load(os.path.join(d, "result.json"))["verifier_result"],
                             {"rewards": {"reward": 1}})
            self.assertIn("too deep", strict_load(os.path.join(d, "jev.json"))["cleanup_error"])
            self.assertEqual(len([l for l in err.splitlines() if call["cwd"] in l]), 1, err)

    # H2
    def test_h2_agent_links_resolving_outside_the_workspace_are_removed_before_the_hidden_tests(self):
        outside = os.path.join(self.tmp, "outside.txt")
        with open(outside, "w") as f:
            f.write("keep")
        with open(os.path.join(self.tasks, "t1", "hidden", "test_scratch.py"), "w") as f:
            f.write("import os, unittest\nclass S(unittest.TestCase):\n    def test_s(self):\n"
                    "        self.assertTrue(os.path.islink('inner.py'))\n"
                    "        self.assertTrue(os.path.islink('sub/up.py'))\n"
                    "        with open('scratch.txt', 'w') as fh:\n            fh.write('pwned')\n")
        res, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION,
                                "mkdir": ["sub"],
                                "symlink": {"scratch.txt": outside, "inner.py": "solution.py",
                                            "sub/up.py": "../solution.py", "dangling": "/nonexistent/x",
                                            "sub/out": "../../../../../../../../../../.."}})
        with open(outside) as f:
            self.assertEqual(f.read(), "keep")
        self.assertEqual(sorted(jev["removed_links"]), ["dangling", "scratch.txt", os.path.join("sub", "out")])
        self.assertEqual(res["verifier_result"], {"rewards": {"reward": 1}}, res)

    # H3
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads mode-0 directories")
    def test_h3_an_unreadable_hidden_subtree_is_a_verifier_setup_failure(self):
        sub = os.path.join(self.tasks, "t1", "hidden", "data")
        os.makedirs(sub)
        with open(os.path.join(sub, "expected.txt"), "w") as f:
            f.write("1")
        os.chmod(sub, 0)
        self.addCleanup(os.chmod, sub, 0o755)
        res, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION})
        self.assertEqual(jev["errored_reason"], "verifier_setup_failed")
        self.assertIsNone(res["verifier_result"])

    # H4
    def test_h4_a_huge_cost_is_written_as_null(self):
        res, _, _ = self.one({"result": None, "session_id": "s", "write": SOLUTION,
                              "raw_before": [self.raw_result(total_cost_usd="RAW:1e400", num_turns="RAW:1e400")]})
        self.assertIsNone(res["agent_result"]["cost_usd"])
        for cost in ("RAW:-0.5", "RAW:true"):
            res, _, _ = self.one({"result": None, "session_id": "s", "write": SOLUTION,
                                  "raw_before": [self.raw_result(total_cost_usd=cost)]})
            self.assertIsNone(res["agent_result"]["cost_usd"], cost)

    def test_h4_float_counters_that_overflow_when_summed_are_null(self):
        usage = ('RAW:{"input_tokens": 1e308, "cache_creation_input_tokens": 1e308, '
                 '"cache_read_input_tokens": 5, "output_tokens": 1e400}')
        res, jev, _ = self.one({"result": None, "session_id": "s", "write": SOLUTION,
                                "raw_before": [self.raw_result(usage=usage)]})
        self.assertIsNone(res["agent_result"]["n_input_tokens"])
        self.assertIsNone(res["agent_result"]["n_output_tokens"])
        self.assertEqual(res["agent_result"]["n_cache_tokens"], 5)
        self.assertIsNone(jev["usage"]["input_tokens"])
        self.assertIsNone(jev["usage_raw"]["output_tokens"])

    def test_h4_a_float_counter_mixed_with_a_huge_int_never_raises(self):
        huge = 10 ** 400
        usage = ('RAW:{"input_tokens": 1.5, "cache_creation_input_tokens": true, '
                 '"cache_read_input_tokens": %d, "output_tokens": -3}' % huge)
        res, jev, _ = self.one({"result": None, "session_id": "s", "write": SOLUTION,
                                "raw_before": [self.raw_result(usage=usage)]})
        # 10**400 is above the 10**15 counter bound, so it is invalid like the others.
        self.assertIsNone(res["agent_result"]["n_input_tokens"])
        self.assertIsNone(res["agent_result"]["n_cache_tokens"])
        self.assertIsNone(res["agent_result"]["n_output_tokens"])
        self.assertEqual(jev["usage"], {"input_tokens": None, "output_tokens": None,
                                        "cache_creation_input_tokens": None, "cache_read_input_tokens": None})
        # 10**400 has more than 40 digits: it is parsed as the marker, so usage_raw is dropped.
        self.assertIsNone(jev["usage_raw"])
        self.assertEqual(jev["metadata_dropped"], ["usage_raw"])

    def test_h4_a_huge_route_latency_is_written_as_null(self):
        self.cfg(("jev-on",))
        d = os.path.join(self.cfgs["jev-on"], "jev-router")
        os.makedirs(d)
        with open(os.path.join(d, "events.jsonl"), "w") as f:
            f.write('{"event": "route", "sessionId": "s", "stage": "prompt", "source": "jev", "latencyMs": 1e400}\n')
        _, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION})
        self.assertTrue(jev["hook_fired"])
        self.assertIsNone(jev["route_latency_ms"])

    # H5
    def test_h5_prompt_rows_are_not_counted_as_tool_rows(self):
        self.cfg(("jev-on",))
        d = os.path.join(self.cfgs["jev-on"], "jev-router")
        os.makedirs(d)
        with open(os.path.join(d, "events.jsonl"), "w") as f:
            for stage in ("prompt", "prompt"):
                f.write(json.dumps({"event": "route", "sessionId": "s", "stage": stage, "source": "jev"}) + "\n")
        _, jev, _ = self.one({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION})
        self.assertEqual(jev["tool_route_rows"], 0)
        self.assertEqual(jev["prompt_route_rows"], 2)
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            readme = " ".join(f.read().split())
        self.assertIn("`prompt_route_rows`", readme)

    # H6
    def test_h6_only_a_string_bash_command_naming_codex_task_sh_is_a_codex_call(self):
        def count(command):
            line = json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": command}}]}})
            return trial.parse_stream(line + "\n")["codex_calls"]
        self.assertEqual(count("bash codex-task.sh verify"), 1)
        self.assertEqual(count(["codex-task.sh"]), 0)
        self.assertEqual(count({"x": "codex-task.sh"}), 0)
        self.assertEqual(count(None), 0)

    # H7
    def test_h7_two_arms_resolving_to_the_same_output_directory_stop_the_run(self):
        os.makedirs(os.path.join(self.out, "jev-off"))
        os.symlink("jev-off", os.path.join(self.out, "jev-on"))
        with self.assertRaises(SystemExit) as cm:
            self.go("--runs", "1", "--arms", "jev-off,jev-on", *self.cfg(("jev-off", "jev-on")))
        msg = str(cm.exception.code)
        self.assertIn("jev-off", msg)
        self.assertIn("jev-on", msg)
        self.assertEqual(self.agent_calls(), [])


def two_model_usage():
    return {
        "claude-sonnet-5-5": {"inputTokens": 10, "outputTokens": 20, "cacheReadInputTokens": 300,
                              "cacheCreationInputTokens": 40, "costUSD": 0.1},
        "claude-haiku-4-5": {"inputTokens": 1, "outputTokens": 2, "cacheReadInputTokens": 3,
                             "cacheCreationInputTokens": 4, "costUSD": 0.01},
    }


class TestModelUsage(Base):
    def trial_jev(self, result_extra, assistant=None, **sc):
        self.scenario(dict({"result": dict(GOOD_RESULT, **result_extra), "session_id": "s",
                            "write": SOLUTION, "assistant": assistant or []}, **sc))
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        d = os.path.join("jev-on", "t1__r0")
        return self.read(d, "result.json"), self.read(d, "jev.json")

    def test_model_usage_with_two_models_is_summed_and_beats_usage(self):
        mu = two_model_usage()
        res, jev = self.trial_jev({"modelUsage": mu})
        ar = res["agent_result"]
        self.assertEqual(ar["n_input_tokens"], (10 + 40 + 300) + (1 + 4 + 3))
        self.assertEqual(ar["n_cache_tokens"], 303)
        self.assertEqual(ar["n_output_tokens"], 22)
        self.assertEqual(jev["usage_source"], "modelUsage")
        self.assertEqual(jev["model_usage_raw"], mu)
        self.assertEqual(jev["models_used"], ["claude-haiku-4-5", "claude-sonnet-5-5"])
        self.assertEqual(jev["usage_raw"], GOOD_RESULT["usage"])
        self.assertFalse(jev["subagent_tokens_missing"])

    def test_malformed_model_usage_falls_back_to_usage(self):
        good = two_model_usage()["claude-sonnet-5-5"]
        cases = {
            "missing": {"m": {k: v for k, v in good.items() if k != "outputTokens"}},
            "negative": {"m": dict(good, inputTokens=-1)},
            "bool": {"m": dict(good, outputTokens=True)},
            "nan text": {"m": dict(good, cacheReadInputTokens="NaN")},
            "float": {"m": dict(good, inputTokens=1.5)},
            "non-object entry": {"m": 5},
            "one bad of two": {"a": good, "b": dict(good, inputTokens=None)},
            "empty": {},
            "not a dict": [good],
        }
        for name, mu in cases.items():
            res, jev = self.trial_jev({"modelUsage": mu})
            self.assertEqual(jev["usage_source"], "usage", name)
            self.assertEqual(res["agent_result"]["n_input_tokens"], 6100, name)
            self.assertEqual(res["agent_result"]["n_output_tokens"], 40, name)
            self.assertEqual(jev["model_usage_raw"], mu if isinstance(mu, dict) else None, name)
            self.assertEqual(jev["models_used"], sorted(mu) if isinstance(mu, dict) else [], name)

    def test_no_model_usage_and_no_usage_gives_null_source(self):
        res, jev = self.trial_jev({"usage": None})
        self.assertEqual(jev["usage_source"], "usage")
        out = tempfile.mkdtemp(dir=self.tmp)
        self.scenario({"result": None, "exit": 1, "session_id": "s"})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)), out=out)
        j = self.read("jev-on", "t1__r0", "jev.json", out=out)
        self.assertIsNone(j["usage_source"])
        self.assertIsNone(j["model_usage_raw"])
        self.assertEqual(j["models_used"], [])
        self.assertFalse(j["subagent_tokens_missing"])

    def test_subagent_tokens_missing_only_for_usage_source_with_agent_call(self):
        agent = [[{"type": "tool_use", "name": "Agent", "input": {"subagent_type": "x"}}]]
        task = [[{"type": "tool_use", "name": "Task", "input": {}}]]
        read = [[{"type": "tool_use", "name": "Read", "input": {}}]]
        _, jev = self.trial_jev({}, agent)
        self.assertTrue(jev["subagent_tokens_missing"])
        _, jev = self.trial_jev({}, task)
        self.assertTrue(jev["subagent_tokens_missing"])
        _, jev = self.trial_jev({}, read)
        self.assertFalse(jev["subagent_tokens_missing"])
        _, jev = self.trial_jev({"modelUsage": two_model_usage()}, agent)
        self.assertFalse(jev["subagent_tokens_missing"])

    def test_last_result_line_wins_when_another_line_follows(self):
        first = dict(GOOD_RESULT, modelUsage=two_model_usage())
        later = {"type": "result", "session_id": "s", "subtype": "success", "is_error": False,
                 "total_cost_usd": 0.9, "usage": {"input_tokens": 1, "output_tokens": 2,
                 "cache_creation_input_tokens": 3, "cache_read_input_tokens": 4}}
        self.scenario({"result": first, "session_id": "s", "write": SOLUTION,
                       "after_result": [later, {"type": "system", "subtype": "note"}]})
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        d = os.path.join("jev-on", "t1__r0")
        ar = self.read(d, "result.json")["agent_result"]
        self.assertEqual(ar["n_input_tokens"], 8)
        self.assertEqual(ar["cost_usd"], 0.9)
        self.assertEqual(self.read(d, "jev.json")["usage_source"], "usage")


class TestInitRecord(Base):
    def init_of(self, **sc):
        self.scenario(dict({"result": GOOD_RESULT, "session_id": "s", "write": SOLUTION}, **sc))
        self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)))
        return self.read("jev-on", "t1__r0", "jev.json")["init"]

    def test_init_copies_only_the_listed_keys(self):
        extra = {"model": "m", "permissionMode": "acceptEdits", "claude_code_version": "2.1.346",
                 "agents": ["a"], "skills": ["s"], "plugins": [{"name": "p"}],
                 "mcp_servers": [{"name": "x", "status": "connected"}],
                 "tools": ["Read", "Edit", "Bash"], "cwd": "/secret", "apiKeySource": "none"}
        init = self.init_of(init_extra=extra)
        self.assertEqual(init, {"model": "m", "permissionMode": "acceptEdits",
                                "claude_code_version": "2.1.346", "agents": ["a"], "skills": ["s"],
                                "plugins": [{"name": "p"}],
                                "mcp_servers": [{"name": "x", "status": "connected"}],
                                "tools_count": 3})

    def test_init_omits_absent_keys_and_non_list_tools(self):
        self.assertEqual(self.init_of(init_extra={"tools": "Read"}), {})

    def test_absent_init_line_gives_null(self):
        self.assertIsNone(self.init_of(no_init=True))

    def test_first_init_line_wins(self):
        init = self.init_of(init_extra={"model": "first"},
                            after_result=[{"type": "system", "subtype": "init", "model": "second"}])
        self.assertEqual(init, {"model": "first"})


class TestNewFlags(Base):
    def argv_of(self, *extra, arm="jev-on"):
        self.go("--runs", "1", "--arms", arm, *self.cfg((arm,)), *extra)
        return [c for c in self.calls() if "-p" in c["argv"]][0]["argv"]

    def test_flags_absent_unless_given(self):
        argv = self.argv_of()
        for f in ("--max-budget-usd", "--strict-mcp-config", "--no-session-persistence"):
            self.assertNotIn(f, argv)

    def test_each_flag_alone_and_together(self):
        argv = self.argv_of("--max-budget-usd", "2.5")
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "2.5")
        self.assertNotIn("--strict-mcp-config", argv)
        self.assertNotIn("--no-session-persistence", argv)
        os.remove(os.path.join(self.fakedir, "calls.jsonl"))
        shutil.rmtree(self.out)
        argv = self.argv_of("--strict-mcp-config")
        self.assertIn("--strict-mcp-config", argv)
        self.assertNotIn("--max-budget-usd", argv)
        os.remove(os.path.join(self.fakedir, "calls.jsonl"))
        shutil.rmtree(self.out)
        argv = self.argv_of("--no-session-persistence")
        self.assertIn("--no-session-persistence", argv)
        self.assertNotIn("--strict-mcp-config", argv)

    def test_flags_appear_in_dry_run_output(self):
        code, out, _ = self.go("--dry-run", "--runs", "1", "--arms", "jev-on", "--max-budget-usd", "2",
                               "--strict-mcp-config", "--no-session-persistence")
        self.assertEqual(code, 0)
        for f in ("--max-budget-usd 2", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(f, out)
        _, plain, _ = self.go("--dry-run", "--runs", "1", "--arms", "jev-on")
        self.assertNotIn("--max-budget-usd", plain)

    def budget_exit(self, *args):
        out = tempfile.mkdtemp(dir=self.tmp)
        os.rmdir(out)
        with self.assertRaises(SystemExit) as cm:
            self.go("--runs", "1", "--arms", "jev-on", *args, out=out)
        self.assertEqual(self.calls(), [], args)
        self.assertFalse(os.path.exists(out), args)
        return cm.exception.code

    def test_bad_budget_exits_1(self):
        for bad in ("0", "-1", "nan", "inf", "abc", ""):
            self.assertEqual(self.budget_exit("--max-budget-usd", bad), 1, bad)
        for bad in ("-1", "-inf", "0", "nan"):
            self.assertEqual(self.budget_exit("--max-budget-usd=" + bad), 1, bad)

    def test_budget_values_argparse_rejects_exit_non_zero_and_run_nothing(self):
        for args in (("--max-budget-usd",), ("--max-budget-usd", "-inf")):
            code = self.budget_exit(*args)
            self.assertNotIn(code, (0, None), args)

    def test_every_budget_occurrence_is_validated_and_the_last_one_wins(self):
        self.assertEqual(self.budget_exit("--max-budget-usd", "abc", "--max-budget-usd", "2"), 1)
        self.assertEqual(self.budget_exit("--max-budget-usd", "2", "--max-budget-usd", "0"), 1)
        code, out, _ = self.go("--dry-run", "--runs", "1", "--arms", "jev-on",
                               "--max-budget-usd", "5", "--max-budget-usd", "2")
        self.assertEqual(code, 0)
        self.assertIn("--max-budget-usd 2.0", out)
        self.assertNotIn("--max-budget-usd 5", out)

    def test_abbreviated_options_are_rejected(self):
        for args in (("--max", "10"), ("--run", "2")):
            out = tempfile.mkdtemp(dir=self.tmp)
            os.rmdir(out)
            with self.assertRaises(SystemExit) as cm:
                self.go("--arms", "jev-on", *args, out=out)
            self.assertNotIn(cm.exception.code, (0, None), args)
            self.assertEqual(self.calls(), [], args)
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            readme = " ".join(f.read().split())
        self.assertIn("option names must be written in full", readme)

    def test_jev_json_records_the_command_with_new_flags(self):
        self.go("--runs", "1", "--arms", "stock", *self.cfg(("stock",)), "--max-budget-usd", "3",
                "--strict-mcp-config")
        jev = self.read("stock", "t1__r0", "jev.json")
        cmd = jev["command"]
        self.assertIn("--max-budget-usd", cmd)
        self.assertEqual(cmd[cmd.index("--max-budget-usd") + 1], "3.0")
        self.assertIn("--strict-mcp-config", cmd)
        self.assertNotIn("--no-session-persistence", cmd)
        self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "project,local")
        self.assertEqual(cmd[0], self.fake)
        self.assertNotIn("Fix f", cmd)
        self.assertIn("<prompt>", cmd)


class TestStockArm(Base):
    def test_stock_env_and_arguments(self):
        self.go("--runs", "1", "--arms", "stock", *self.cfg(("stock",)))
        c = [c for c in self.calls() if "-p" in c["argv"]][0]
        self.assertEqual(c["env"]["JEV_DISABLED"], "1")
        self.assertIsNone(c["env"]["JEV_CODEX_DISABLED"])
        a = c["argv"]
        self.assertEqual(a[a.index("--setting-sources") + 1], "project,local")

    def test_noboard_arm_is_default_and_sets_only_the_board_switch(self):
        self.assertEqual(trial.DEFAULT_ARMS, ["jev-off", "jev-on-noboard", "jev-on"])
        self.assertEqual(trial.ARM_ENV["jev-on-noboard"], {"JEV_BOARD_DISABLED": "1"})
        self.assertIn("jev-on-noqa", trial.ARM_ENV)
        env = trial.build_env({"JEV_BOARD_DISABLED": "1"}, "jev-on", None)
        self.assertNotIn("JEV_BOARD_DISABLED", env)
        self.assertEqual(trial.build_env({}, "jev-on-noboard", None)["JEV_BOARD_DISABLED"], "1")

    def test_other_arms_have_no_setting_sources(self):
        self.go("--runs", "1", "--arms", "jev-off,jev-on,jev-on-noqa", *self.cfg())
        for c in self.calls():
            if "-p" in c["argv"]:
                self.assertNotIn("--setting-sources", c["argv"])

    def test_stock_is_not_a_default_arm_but_is_accepted_and_rotated(self):
        self.assertNotIn("stock", trial.DEFAULT_ARMS)
        _, out, _ = self.go("--dry-run", "--runs", "1")
        self.assertNotIn("stock", out)
        self.assertNotIn("--setting-sources", out)
        self.assertEqual(trial.rotation(["jev-off", "stock"], 1, 0), ["stock", "jev-off"])
        _, out, _ = self.go("--dry-run", "--runs", "1", "--arms", "jev-off,stock")
        self.assertIn("arm=stock", out)
        self.assertIn("--setting-sources project,local", out)
        with self.assertRaises(SystemExit):
            self.go("--dry-run", "--arms", "bogus")

    def test_missing_config_dir_warning_names_the_arm_it_is_printed_for(self):
        _, _, err = self.go("--dry-run", "--runs", "1", "--arms", "stock,jev-on")
        lines = [l for l in err.splitlines() if "no --config-dir" in l]
        self.assertEqual(len(lines), 2, err)
        stock = [l for l in lines if "arm stock " in l][0]
        on = [l for l in lines if "arm jev-on " in l][0]
        self.assertNotIn("jev-off", stock)
        self.assertNotIn("jev-off", on)
        self.assertIn("user-level settings are excluded by --setting-sources", stock)
        self.assertIn("login and plugins directory are shared", stock)
        self.assertIn("jev-on still loads the installed rules", on)


def nested(depth, leaf="0"):
    """JSON text of `depth` nested arrays around `leaf`."""
    return "[" * depth + leaf + "]" * depth


BIG = "9" * 4300
# One digit past Python 3.10+'s default int conversion limit (4300 digits).
HUGE = "9" * 4301


class TestMetadataBounds(Base):
    def run_raw(self, *lines, no_init=True):
        out = tempfile.mkdtemp(dir=self.tmp)
        self.scenario({"result": None, "session_id": "s", "write": SOLUTION, "no_init": no_init,
                       "raw_before": list(lines)})
        code, _, err = self.go("--runs", "1", "--arms", "jev-on", *self.cfg(("jev-on",)), out=out)
        self.assertEqual(code, 0, err)
        d = os.path.join(out, "jev-on", "t1__r0")
        return strict_load(os.path.join(d, "result.json")), strict_load(os.path.join(d, "jev.json"))

    def init_line(self, **raw):
        text = '{"type": "system", "subtype": "init", "session_id": "s", "model": "m"'
        for k, v in raw.items():
            text += ', "%s": %s' % (k, v)
        return text + "}"

    def result_line(self, **raw):
        return QaRound3.raw_result(None, **{k: "RAW:" + v for k, v in raw.items()})

    def good_mu(self, **entry_raw):
        good = two_model_usage()["claude-sonnet-5-5"]
        body = json.dumps(good)[:-1]
        for k, v in entry_raw.items():
            body += ', "%s": %s' % (k, v)
        return '{"m": %s}' % (body + "}")

    def test_metadata_dropped_is_empty_normally(self):
        _, jev = self.run_raw(self.init_line(agents='["a"]'),
                              self.result_line(usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertEqual(jev["metadata_dropped"], [])
        self.assertEqual(jev["init"], {"model": "m", "agents": ["a"]})

    def test_deeply_nested_init_agents_is_dropped_for_that_key_only(self):
        res, jev = self.run_raw(self.init_line(agents=nested(600), skills='["s"]'),
                                self.result_line(usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertEqual(jev["init"], {"model": "m", "agents": None, "skills": ["s"]})
        self.assertEqual(jev["metadata_dropped"], ["init.agents"])
        self.assertEqual(res["agent_result"]["n_input_tokens"], 6100)

    def test_depth_20_is_kept_and_depth_21_is_dropped(self):
        _, jev = self.run_raw(self.init_line(agents=nested(20), plugins=nested(21)),
                              self.result_line())
        self.assertEqual(jev["init"]["agents"], json.loads(nested(20)))
        self.assertIsNone(jev["init"]["plugins"])
        self.assertEqual(jev["metadata_dropped"], ["init.plugins"])

    def test_deeply_nested_model_usage_entry_is_dropped_but_tokens_still_count(self):
        res, jev = self.run_raw(self.result_line(modelUsage=self.good_mu(extra=nested(600)),
                                                 usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertIsNone(jev["model_usage_raw"])
        self.assertEqual(jev["metadata_dropped"], ["model_usage_raw"])
        self.assertEqual(jev["usage_source"], "modelUsage")
        self.assertEqual(res["agent_result"]["n_input_tokens"], 10 + 40 + 300)
        self.assertEqual(jev["models_used"], ["m"])

    def test_a_nested_value_in_a_token_field_makes_model_usage_invalid(self):
        mu = '{"m": {"inputTokens": %s, "outputTokens": 1, "cacheReadInputTokens": 1, ' \
             '"cacheCreationInputTokens": 1}}' % nested(600)
        res, jev = self.run_raw(self.result_line(modelUsage=mu, usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertEqual(jev["usage_source"], "usage")
        self.assertEqual(res["agent_result"]["n_input_tokens"], 6100)
        self.assertEqual(jev["metadata_dropped"], ["model_usage_raw"])

    def test_deeply_nested_usage_raw_is_dropped(self):
        _, jev = self.run_raw(self.result_line(usage='{"input_tokens": 1, "x": %s}' % nested(600)))
        self.assertIsNone(jev["usage_raw"])
        self.assertEqual(jev["metadata_dropped"], ["usage_raw"])
        self.assertEqual(jev["usage"]["input_tokens"], 1)

    def test_a_4300_digit_token_makes_model_usage_invalid_and_is_never_written(self):
        mu = '{"m": {"inputTokens": %s, "outputTokens": 0, "cacheReadInputTokens": 0, ' \
             '"cacheCreationInputTokens": 1}}' % BIG
        res, jev = self.run_raw(self.result_line(modelUsage=mu, usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertEqual(jev["usage_source"], "usage")
        self.assertEqual(res["agent_result"]["n_input_tokens"], 6100)
        self.assertIsNone(jev["model_usage_raw"])
        self.assertEqual(jev["metadata_dropped"], ["model_usage_raw"])

    def test_token_bound_is_10_to_the_15(self):
        lim = 10 ** 15
        for value, ok in ((lim, True), (lim + 1, False)):
            mu = '{"m": {"inputTokens": %d, "outputTokens": 0, "cacheReadInputTokens": 0, ' \
                 '"cacheCreationInputTokens": 0}}' % value
            res, jev = self.run_raw(self.result_line(modelUsage=mu, usage=json.dumps(GOOD_RESULT["usage"])))
            self.assertEqual(jev["usage_source"], "modelUsage" if ok else "usage", value)
            self.assertEqual(res["agent_result"]["n_input_tokens"], lim if ok else 6100, value)
            usage = dict(GOOD_RESULT["usage"], input_tokens=value)
            res, jev = self.run_raw(self.result_line(usage=json.dumps(usage)))
            self.assertEqual(jev["usage"]["input_tokens"], value if ok else None, value)
            self.assertEqual(res["agent_result"]["n_input_tokens"], lim + 6000 if ok else None, value)

    def test_a_huge_usage_raw_number_or_cost_is_never_written(self):
        usage = dict(GOOD_RESULT["usage"])
        text = json.dumps(usage)[:-1] + ', "cache_read_input_tokens": %s}' % BIG
        res, jev = self.run_raw(self.result_line(usage=text, total_cost_usd=BIG, num_turns=BIG))
        self.assertIsNone(jev["usage_raw"])
        self.assertIn("usage_raw", jev["metadata_dropped"])
        self.assertIsNone(jev["usage"]["cache_read_input_tokens"])
        self.assertIsNone(res["agent_result"]["cost_usd"])
        self.assertIsNone(res["agent_result"]["n_cache_tokens"])

    def test_bounded_json_survives_errors_while_checking_or_serialising(self):
        self.assertEqual(trial.bounded_json(json.loads(nested(5))), (json.loads(nested(5)), True))
        self.assertEqual(trial.bounded_json(json.loads(nested(21))), (None, False))
        with mock.patch.object(trial, "finite_json", side_effect=RecursionError("x")):
            self.assertEqual(trial.bounded_json([1]), (None, False))
        with mock.patch.object(trial, "_json_text", side_effect=ValueError("x")):
            self.assertEqual(trial.bounded_json([1]), (None, False))
        with mock.patch.object(trial, "_json_text", side_effect=OverflowError("x")):
            self.assertEqual(trial.bounded_json([1]), (None, False))

    def test_context_per_turn_for_lead_and_subagents(self):
        def msg(mid, tokens, parent=None):
            return json.dumps({"type": "assistant", "parent_tool_use_id": parent, "message": {
                "id": mid, "content": [], "usage": {"input_tokens": tokens[0],
                "cache_read_input_tokens": tokens[1], "cache_creation_input_tokens": tokens[2]}}})
        lines = [msg("a", (10, 100, 0)), msg("a", (10, 100, 0)),  # one turn split over two lines
                 msg("b", (5, 200, 50)), msg("s1", (1, 30, 0), "t1"), msg("s2", (1, 60, 0), "t1"),
                 msg("s3", (1, 40, 0), "t2"), "not json"]
        ctx = trial.parse_stream("\n".join(lines) + "\n")["context"]
        self.assertEqual(ctx, {"lead_turns": 2, "lead_start": 110, "lead_peak": 255, "lead_total": 365,
                               "subagent_peaks": [41, 61]})
        self.assertEqual(trial.parse_stream("")["context"],
                         {"lead_turns": 0, "lead_start": None, "lead_peak": None, "lead_total": 0,
                          "subagent_peaks": []})

    def test_error_scanning_never_recurses_on_deep_values(self):
        deep = "rate limit"
        for _ in range(5000):
            deep = [deep, {"k": "x"}]
        self.assertEqual(trial._scannable({"type": "system", "x": deep}).count("rate limit"), 1)
        self.assertEqual(trial._scannable({"type": "system", "a": ["1", {"b": "2"}], "c": "3"}),
                         ["system", "1", "2", "3"])

    def test_success_result_skips_echoed_permission_denials(self):
        ok = {"type": "result", "subtype": "success", "is_error": False, "result": "done",
              "permission_denials": [{"tool_input": {"content": "assert r.status_code == 401"}}]}
        self.assertIsNone(trial.matches_error_pattern(" ".join(trial._scannable(ok))))
        bad = dict(ok, is_error=True)
        self.assertEqual(trial.matches_error_pattern(" ".join(trial._scannable(bad))), "401")

    def test_readme_documents_metadata_dropped_and_the_token_bound(self):
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            readme = " ".join(f.read().split())
        self.assertIn("`metadata_dropped`", readme)
        self.assertIn("10**15", readme)
        self.assertIn("more than 40 digits", readme)

    # Integers longer than Python 3.10+'s 4300-digit conversion limit must not discard the line.
    def test_a_4301_digit_model_usage_token_falls_back_to_usage(self):
        mu = '{"m": {"inputTokens": %s, "outputTokens": 0, "cacheReadInputTokens": 0, ' \
             '"cacheCreationInputTokens": 1}}' % HUGE
        res, jev = self.run_raw(self.result_line(modelUsage=mu, usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertIsNotNone(res["agent_result"], "the result line was discarded")
        self.assertEqual(res["agent_result"]["n_input_tokens"], 6100)
        self.assertEqual(res["agent_result"]["n_cache_tokens"], 5000)
        self.assertEqual(res["agent_result"]["n_output_tokens"], 40)
        self.assertEqual(jev["usage_source"], "usage")
        self.assertIsNone(jev["model_usage_raw"])
        self.assertEqual(jev["usage_raw"], GOOD_RESULT["usage"])
        self.assertEqual(jev["metadata_dropped"], ["model_usage_raw"])

    def test_a_4301_digit_integer_in_the_first_init_keeps_that_init_and_drops_the_field(self):
        first = '{"type": "system", "subtype": "init", "session_id": "s", "model": "first", ' \
                '"agents": {"a": %s}}' % HUGE
        second = '{"type": "system", "subtype": "init", "session_id": "s", "model": "second"}'
        _, jev = self.run_raw(first, second, self.result_line(usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertEqual(jev["init"], {"model": "first", "agents": None})
        self.assertEqual(jev["metadata_dropped"], ["init.agents"])

    def test_integers_over_40_digits_become_the_marker_and_40_digits_stay_int(self):
        for sign in ("", "-"):
            kept = trial.strict_loads(sign + "9" * 40)
            self.assertEqual(kept, int(sign + "9" * 40))
            self.assertIs(type(kept), int)
            for text in (sign + "9" * 41, sign + HUGE, '{"k": [%s]}' % (sign + HUGE)):
                v = trial.strict_loads(text)
                v = v["k"][0] if isinstance(v, dict) else v
                self.assertIs(v, trial.INT_TOO_LARGE, text[:50])
                self.assertNotIsInstance(v, (int, float))
                self.assertEqual(json.loads(json.dumps(v)), "<integer too large>")
        # A genuine string equal to the marker text is just a string.
        self.assertIsNot(trial.strict_loads('"<integer too large>"'), trial.INT_TOO_LARGE)
        self.assertEqual(trial.bounded_json(["<integer too large>"]), (["<integer too large>"], True))
        self.assertEqual(trial.bounded_json([trial.INT_TOO_LARGE]), (None, False))

    def test_a_negative_oversized_integer_is_an_invalid_counter_and_drops_usage_raw(self):
        usage = dict(GOOD_RESULT["usage"])
        text = json.dumps(usage)[:-1] + ', "output_tokens": -%s}' % HUGE
        res, jev = self.run_raw(self.result_line(usage=text))
        self.assertIsNotNone(res["agent_result"], "the result line was discarded")
        self.assertEqual(res["agent_result"]["n_input_tokens"], 6100)
        self.assertIsNone(res["agent_result"]["n_output_tokens"])
        self.assertIsNone(jev["usage"]["output_tokens"])
        self.assertIsNone(jev["usage_raw"])
        self.assertEqual(jev["metadata_dropped"], ["usage_raw"])

    def test_an_oversized_integer_in_tool_use_input_keeps_the_call_counts(self):
        content = [{"type": "tool_use", "name": "Agent", "input": {"subagent_type": "x", "n": "@"}},
                   {"type": "tool_use", "name": "Skill", "input": {"skill": "s", "n": "@"}}]
        line = json.dumps({"type": "assistant", "session_id": "s",
                           "message": {"content": content}}).replace('"@"', HUGE)
        _, jev = self.run_raw(line, self.result_line(usage=json.dumps(GOOD_RESULT["usage"])))
        self.assertEqual((jev["agent_calls"], jev["agent_types"]), (1, ["x"]))
        self.assertEqual((jev["skill_calls"], jev["skills"]), (1, ["s"]))

    def test_huge_or_long_float_literals_parse_and_never_reach_artifacts_as_non_finite(self):
        long_finite = "1." + "9" * 5000
        for lit in ("1e99999", "-1e99999", "9" * 5000 + ".0", "1" + "0" * 5000 + "e0"):
            v = trial.strict_loads(lit)
            self.assertIsInstance(v, float, lit[:20])
            self.assertFalse(math.isfinite(v), lit[:20])
        self.assertEqual(trial.strict_loads(long_finite), 2.0)
        self.assertEqual(trial.strict_loads("1e-99999"), 0.0)
        usage = ('{"input_tokens": 100, "cache_creation_input_tokens": 1000, '
                 '"cache_read_input_tokens": %s, "output_tokens": 1e99999}' % long_finite)
        res, jev = self.run_raw(self.result_line(usage=usage, total_cost_usd="9" * 5000 + ".0"))
        self.assertIsNone(res["agent_result"]["cost_usd"])
        self.assertIsNone(res["agent_result"]["n_output_tokens"])
        self.assertIsNone(res["agent_result"]["n_input_tokens"])  # 2.0 is a float, not a counter
        self.assertEqual(jev["usage_raw"]["cache_read_input_tokens"], 2.0)
        self.assertIsNone(jev["usage_raw"]["output_tokens"])
        self.assertEqual(jev["metadata_dropped"], [])


class TestExamples(unittest.TestCase):
    def test_the_example_tasks_are_well_formed(self):
        root = os.path.join(HERE, "tasks-example")
        ids = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
        self.assertGreaterEqual(len(ids), 2)
        for tid in ids:
            base = os.path.join(root, tid)
            with open(os.path.join(base, "task.json")) as f:
                spec = json.load(f)
            self.assertTrue(spec.get("prompt") or os.path.exists(os.path.join(base, spec.get("prompt_file", "-"))))
            for sub in ("workspace", "hidden", "reference"):
                self.assertTrue(os.path.isdir(os.path.join(base, sub)), tid + "/" + sub)
            work = tempfile.mkdtemp(prefix="example-")
            try:
                shutil.copytree(os.path.join(base, "workspace"), work, dirs_exist_ok=True)
                shutil.copytree(os.path.join(base, "hidden"), work, dirs_exist_ok=True)
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
                p = subprocess.run(spec["test_cmd"], cwd=work, env=env, capture_output=True, timeout=60)
                self.assertNotEqual(p.returncode, 0, tid + " hidden tests must fail on the untouched workspace")
                shutil.copytree(os.path.join(base, "reference"), work, dirs_exist_ok=True)
                p = subprocess.run(spec["test_cmd"], cwd=work, env=env, capture_output=True, timeout=60)
                self.assertEqual(p.returncode, 0, tid + " reference must pass: " + p.stderr.decode())
            finally:
                shutil.rmtree(work, True)


if __name__ == "__main__":
    unittest.main()
