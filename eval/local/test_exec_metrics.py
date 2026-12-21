import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import exec_metrics as em


def agent_ev(msg_id, tid, st, model="claude-opus-5-5"):
    return {"type": "assistant", "uuid": tid, "parent_tool_use_id": None, "message": {
        "id": msg_id, "model": model, "content": [{"type": "tool_use", "id": tid, "name": "Agent",
        "input": {"description": "d", "subagent_type": st, "prompt": "p"}}]}}


def sub_ev(parent, model):
    return {"type": "assistant", "uuid": "u" + parent, "parent_tool_use_id": parent,
            "message": {"id": "m" + parent, "model": model, "content": [{"type": "text", "text": "x"}]}}


RESULT = {"type": "result", "subtype": "success", "total_cost_usd": 1.0,
          "modelUsage": {"claude-opus-5-5": {"costUSD": 0.5}, "claude-sonnet-5-5": {"costUSD": 0.25}}}


def mk(root, arm, name, events=None, raw_tail="", reward=1):
    d = Path(root) / arm / name
    d.mkdir(parents=True)
    (d / "result.json").write_text(json.dumps({
        "agent_execution": {"started_at": "2026-12-21T00:00:00.000Z", "finished_at": "2026-12-21T00:01:30.000Z"},
        "agent_result": {"cost_usd": 1.5}, "verifier_result": {"rewards": {"reward": reward}}}))
    if events is not None:
        (d / "agent").mkdir()
        (d / "agent" / "stdout.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events) + raw_tail)
    return d


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.tmp.name
        mk(r, "stock", "t__r0", [RESULT])
        mk(r, "jev-on", "t__r0", [agent_ev("m1", "tA", "jev-reviewer"), sub_ev("tA", "claude-opus-5-5"),
           {"type": "assistant", "parent_tool_use_id": "tA", "message": {"id": "s", "model": "claude-opus-5-5",
            "content": [{"type": "tool_use", "id": "x", "name": "Skill", "input": {"skill": "a"}}]}}, RESULT])
        # the 3 blocks of one API message arrive as 3 events with the same message id
        mk(r, "jev-on", "t__r1", [agent_ev("m1", "t1", "jev-builder"), agent_ev("m1", "t2", "jev-builder"),
           agent_ev("m2", "t3", "jev-reviewer"), sub_ev("t1", "claude-sonnet-5-5"), RESULT], reward=0)
        mk(r, "jev-on", "t__r2", [agent_ev("m1", "t1", "jev-builder")], raw_tail="{broken\n")
        mk(r, "jev-on", "t__r3", None)
        self.rows = {(x["arm"], x["run"]): x for x in em.collect([r])}

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_agents(self):
        x = self.rows[("stock", "0")]
        self.assertEqual((x["agent_calls"], x["max_agent_calls_in_one_message"], x["reward"], x["wall_s"], x["cost_usd"]),
                         (0, 0, 1, 90.0, 1.5))
        self.assertEqual(x["subagent_models"], {})

    def test_single_reviewer(self):
        x = self.rows[("jev-on", "0")]
        self.assertEqual((x["agent_types"], x["max_agent_calls_in_one_message"], x["skill_calls"]),
                         ({"jev-reviewer": 1}, 1, 1))
        self.assertEqual(x["subagent_models"], {"jev-reviewer": {"claude-opus-5-5": 2}})
        self.assertEqual(x["cost_by_model"]["claude-sonnet-5-5"], 0.25)

    def test_parallel(self):
        x = self.rows[("jev-on", "1")]
        self.assertEqual((x["agent_calls"], x["max_agent_calls_in_one_message"]), (3, 2))
        self.assertEqual(x["subagent_models"], {"jev-builder": {"claude-sonnet-5-5": 1}})

    def test_malformed_and_nolog(self):
        self.assertEqual(self.rows[("jev-on", "2")]["malformed_lines"], 1)
        self.assertEqual(self.rows[("jev-on", "3")]["status"], "no-log")

    def test_aggregate(self):
        g = em.aggregate(list(self.rows.values()))["jev-on"]
        self.assertEqual((g["trials"], g["no_log"], g["solved"]), (3, 1, 2))
        self.assertAlmostEqual(g["parallel_share"], 0.33, places=2)

    def test_bad_inputs_do_not_stop_report(self):
        with tempfile.TemporaryDirectory() as r:
            mk(r, "a", "t__r0", [{"type": "assistant", "message": {"id": "m", "content": [
                {"type": "tool_use", "id": "x", "name": "Agent", "input": "oops"}]}}, RESULT])
            mk(r, "a", "t__r1", [{"type": "result", "modelUsage": {"m": 5}}])
            d = mk(r, "a", "t__r2", [RESULT])
            (d / "result.json").write_text("[1]")
            mk(r, "a", "t__r3", [RESULT])
            rows = em.collect([r])
            self.assertEqual([x["status"] for x in rows], ["ok"] * 4)
            self.assertEqual(rows[1]["cost_by_model"], {"m": None})
            self.assertIn("a | t | 0", em.render(rows, em.aggregate(rows)))

    def test_safe_trial_marks_bad(self):
        orig = em.trial_metrics
        em.trial_metrics = lambda *a: 1 / 0
        try:
            x = em.safe_trial("a", Path("t__r0"))
        finally:
            em.trial_metrics = orig
        self.assertEqual(x["status"], "bad")
        self.assertIn("ZeroDivisionError", em.render([x], {}))

    def test_wrong_dir(self):
        for p in (str(Path(self.tmp.name) / "jev-on"), "/nonexistent-xyz"):
            with self.assertRaises(SystemExit) as c:
                em.main([p])
            self.assertIn("no <arm>/<task>__rN trial dirs under", str(c.exception.code))

    def test_setup_counts(self):
        with tempfile.TemporaryDirectory() as r:
            init = {"type": "system", "subtype": "init", "tools": [1, 2, 3], "skills": [1], "plugins": [], "mcp_servers": []}
            mk(r, "a", "t__r0", [init, RESULT])
            mk(r, "a", "t__r1", [RESULT])
            rows = em.collect([r])
            self.assertEqual(rows[0]["setup"], {"tools": 3, "skills": 1, "plugins": 0, "mcp_servers": 0})
            self.assertEqual(rows[1]["setup"], {})
            self.assertIn("| 3 | 1 |", em.render(rows, em.aggregate(rows)))
            self.assertIn("| - | - |", em.render(rows, em.aggregate(rows)))

    def test_tokens(self):
        use = {"inputTokens": 36, "outputTokens": 28412, "cacheReadInputTokens": 1072130, "cacheCreationInputTokens": 183693, "costUSD": 1.99}
        res = {"type": "result", "modelUsage": {"claude-opus-5-5": use, "claude-sonnet-5-5": dict(use, inputTokens=4)}}
        with tempfile.TemporaryDirectory() as r:
            mk(r, "a", "t__r0", [res])
            mk(r, "a", "t__r1", [RESULT])
            rows = em.collect([r])
            self.assertEqual((rows[0]["new_tokens"], rows[0]["total_tokens"]), (2 * (28412 + 183693) + 40, 2 * (28412 + 183693) + 40 + 2 * 1072130))
            self.assertEqual(rows[0]["tokens_by_model"]["claude-sonnet-5-5"]["new_tokens"], 4 + 28412 + 183693)
            self.assertIsNone(rows[1]["new_tokens"])
            self.assertEqual(em.aggregate(rows)["a"]["mean_new_tokens"], rows[0]["new_tokens"])
            out = em.render(rows, em.aggregate(rows))
            self.assertIn("424.2k | 2568.5k", out)
            self.assertIn("| - | - |", out)

    def test_peak_concurrent(self):
        use = lambda i: agent_ev("m" + i, i, "jev-builder")
        res = lambda i: {"type": "user", "parent_tool_use_id": None, "message": {"content": [{"type": "tool_result", "tool_use_id": i}]}}
        sysev = lambda sub, i: {"type": "system", "subtype": sub, "tool_use_id": i}
        with tempfile.TemporaryDirectory() as r:
            # sequential sync calls: never overlap
            mk(r, "a", "t__r0", [use("a"), res("a"), use("b"), res("b"), RESULT])
            # async: launch-ack tool_results do not end a call; notification does
            mk(r, "a", "t__r1", [use("a"), sysev("task_started", "a"), res("a"), use("b"), sysev("task_started", "b"), res("b"),
                                 sysev("task_notification", "a"), use("c"), sysev("task_started", "c"), res("c"), RESULT])
            rows = em.collect([r])
            self.assertEqual([x["peak_concurrent_agents"] for x in rows], [1, 2])

    def test_real_split(self):
        p = Path("/tmp/w2-split")
        if not p.is_dir():
            self.skipTest("no /tmp/w2-split")
        x = em.collect([p])[0]
        self.assertEqual((x["agent_types"], x["max_agent_calls_in_one_message"]), ({"jev-builder": 6, "jev-reviewer": 1}, 6))
        self.assertGreaterEqual(x["peak_concurrent_agents"], 2)
        self.assertGreater(x["total_tokens"], x["new_tokens"])


U = lambda i, o, cr, cc: {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": cr, "cache_creation_input_tokens": cc}


def a_ev(ts, mid, blocks, usage, parent=None):
    e = {"type": "assistant", "parent_tool_use_id": parent, "message": {"id": mid, "model": "claude-opus-5-5", "content": blocks, "usage": usage}}
    return dict(e, timestamp=ts) if ts else e


def r_ev(ts, tid, text="ok", parent=None):
    e = {"type": "user", "parent_tool_use_id": parent, "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}
    return dict(e, timestamp=ts) if ts else e


def tu(tid, name, **inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


T0 = "2026-12-21T00:00:%sZ"


def detail_events(stamped=True):
    t = (lambda sec: T0 % sec) if stamped else (lambda sec: None)
    w = lambda sec: {"written_at": T0 % sec} if stamped else {}
    ev = [dict({"type": "system", "subtype": "hook_started", "hook_id": "h1", "hook_name": "SessionStart:startup", "hook_event": "SessionStart"}, **w("00.000")),
          dict({"type": "system", "subtype": "hook_response", "hook_id": "h1", "hook_name": "SessionStart:startup", "hook_event": "SessionStart",
                "output": "x" * 100, "stdout": "x" * 100}, **w("00.040")),
          a_ev(t("02.000"), "m1", [tu("tb", "Bash", command="ls")], U(2, 4, 1000, 9000)),
          r_ev(t("03.500"), "tb", "y" * 400),
          a_ev(t("04.000"), "m2", [tu("tA", "Agent", subagent_type="jev-reviewer")], U(2, 30, 10000, 3000)),
          dict({"type": "system", "subtype": "task_started", "tool_use_id": "tA"}, **w("04.100")),
          a_ev(t("05.000"), "s1", [{"type": "text", "text": "r"}], U(2, 50, 0, 20000), parent="tA"),
          dict({"type": "system", "subtype": "task_notification", "tool_use_id": "tA",
                "usage": {"total_tokens": 777, "tool_uses": 3, "duration_ms": 8000}}, **w("12.100")),
          r_ev(t("12.200"), "tA", "launched"),
          a_ev(t("13.000"), "m3", [{"type": "text", "text": "done"}], U(2, 100, 13000, 6000)),
          {"type": "result", "duration_ms": 14000, "duration_api_ms": 12000, "num_turns": 5, "ttft_ms": 900,
           "modelUsage": {"claude-opus-5-5": {"inputTokens": 6, "outputTokens": 184, "cacheCreationInputTokens": 38000, "cacheReadInputTokens": 24000}},
           **w("14.000")}]
    return ev


class D(unittest.TestCase):
    def run_detail(self, ev, raw_tail="", wall=None):
        with tempfile.TemporaryDirectory() as r:
            d = mk(r, "a", "t__r0", ev, raw_tail)
            return em.parse_detail(d / "agent" / "stdout.jsonl", wall)

    def test_timestamps_present(self):
        d = self.run_detail(detail_events(), wall=15.0)
        t, k = d["time"], d["tokens"]
        self.assertEqual((t["stream_span_s"], t["outside_stream_s"], t["first_lead_action_s"], t["api_ms"], t["ttft_ms"]), (14.0, 1.0, 2.0, 12000, 900))
        self.assertEqual((t["hook_total_ms"], t["hooks"][0]["chars"]), (40, 100))
        self.assertEqual((t["tool_by_name"]["Bash"]["total_s"], t["tool_by_name"]["Agent"]["total_s"]), (1.5, 8.0))
        self.assertEqual(t["lead_tools_union_s"], 1.5)
        self.assertEqual((k["lead_turns"], k["first_turn_ctx"], k["ctx_series"]), (3, 10002, [10002, 13002, 19002]))
        self.assertEqual((k["top_jumps"][0]["turn"], k["top_jumps"][0]["after"]), (2, ["Agent"]))
        self.assertEqual(k["top_jumps"][1]["after"], ["Bash"])
        self.assertEqual(k["hook_injected_total_chars"], 100)
        self.assertEqual(k["by_model"]["claude-opus-5-5"]["cache_read"], 24000)
        self.assertEqual(k["phases_new_tokens"], {"before_first_tool": 0, "to_first_agent": 9006 + 3032, "after": 6102})
        self.assertIn("API 80%", d["summary"][0])  # 12.0s of 15.0s wall

    def test_subagent(self):
        s = self.run_detail(detail_events())["subagents"][0]
        self.assertEqual((s["type"], s["duration_s"], s["start_s"], s["end_s"], s["tool_uses"], s["reported_tokens"]),
                         ("jev-reviewer", 8.0, 4.1, 12.1, 3, 777))
        self.assertEqual((s["model"], s["turns"], s["new_tokens"], s["final_ctx"]), ("claude-opus-5-5", 1, 20052, 20002))
        self.assertIn("critical path: longest 8.0s vs sum 8.0s", self.run_detail(detail_events())["summary"][-1])

    def test_timestamps_absent(self):
        d = self.run_detail(detail_events(stamped=False))
        t = d["time"]
        self.assertEqual((t["stream_span_s"], t["first_lead_action_s"], t["hook_total_ms"], t["tool_by_name"]["Bash"]["total_s"]), (None, None, None, None))
        self.assertEqual(d["tokens"]["first_turn_ctx"], 10002)  # usage needs no timestamps
        self.assertEqual(t["wall_s"], 14.0)  # falls back to result.duration_ms
        r = {"arm": "a", "task": "t", "run": "0", "detail": d}
        out = em.render_detail(r)
        self.assertIn("stream_span=" + em.NA, out)
        self.assertIn("total=" + em.NA, out)
        self.assertIn("lead tools " + em.NA, out)

    def test_stock_without_hooks_or_agents(self):
        d = self.run_detail([a_ev(T0 % "01.000", "m1", [{"type": "text", "text": "x"}], U(1, 2, 3, 4)), RESULT])
        self.assertEqual((d["subagents"], d["time"]["hooks"], d["tokens"]["hook_injected_total_chars"]), ([], [], None))
        self.assertIn("none in stream", em.render_detail({"arm": "a", "task": "t", "run": "0", "detail": d}))

    def test_malformed_and_bad_values(self):
        ev = detail_events() + [{"type": "assistant", "message": "oops"}, {"type": "user", "message": {"content": [1, {"type": "tool_result"}]}},
                                {"type": "assistant", "timestamp": "garbage", "message": {"id": "z", "usage": {"input_tokens": "x"}, "content": [None]}}]
        d = self.run_detail(ev, raw_tail="{broken\n[1]\n")
        self.assertEqual(d["tokens"]["first_turn_ctx"], 10002)

    def test_cli_detail_and_json(self):
        with tempfile.TemporaryDirectory() as r:
            mk(r, "a", "t__r0", detail_events())
            mk(r, "a", "t__r1", [RESULT])
            rows = em.collect([r], detail=True)
            self.assertEqual(rows[0]["detail"]["tokens"]["lead_turns"], 3)
            self.assertNotIn("detail", em.collect([r])[0])
            self.assertIn("BOTTLENECK", em.render_detail(rows[0]))
            self.assertIn("--- detail: a / t / r0", em.render_detail(rows[0]))
            orig = em.parse_detail
            em.parse_detail = lambda *a: 1 / 0
            try:
                bad = em.collect([r], detail=True)[0]
            finally:
                em.parse_detail = orig
            self.assertEqual(bad["status"], "ok")
            self.assertIn("ZeroDivisionError", em.render_detail(bad))


if __name__ == "__main__":
    unittest.main()
