#!/usr/bin/env python3
"""Per-trial execution metrics from the runner's logs (read-only, stdlib only).

Usage: exec_metrics.py <out_dir> [<out_dir> ...] [--json] [--detail] [--events <events.jsonl>]
Layout: <out>/<arm>/<task>__r<N>/{jev.json,result.json,agent/stdout.jsonl}
Only counts and booleans from structured stream events; no free-text judging.
"""
import json
import os
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

AGENT_TOOLS = ("Agent", "Task")


def _load(path):
    try:
        d = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _secs(a, b):
    try:
        f = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
        return round((f(b) - f(a)).total_seconds(), 1)
    except (TypeError, ValueError, AttributeError):
        return None


def parse_stream(path):
    """Counts from stdout.jsonl. Assistant content blocks of one API message are
    split over several events, so 'one message' = one message.id."""
    per_msg = Counter()  # message id -> Agent/Task blocks
    types = Counter()
    workflow = skill = bad = 0
    sub_of = {}  # Agent tool_use id -> subagent_type
    sub_models = {}  # subagent_type -> Counter(model)
    sub_model_by_id = {}  # Agent tool_use id -> first model seen in that subagent
    usage = {}
    setup = {}
    open_ids, async_ids, peak = set(), set(), 0  # agent calls running at once
    for line in Path(path).read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if not isinstance(e, dict):
            bad += 1
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            setup = {k: len(e[k]) for k in ("tools", "skills", "plugins", "mcp_servers") if isinstance(e.get(k), list)}
        if e.get("type") == "system" and e.get("subtype") == "task_started":
            async_ids.add(e.get("tool_use_id"))  # its tool_result is only the launch ack
        if e.get("type") == "system" and e.get("subtype") == "task_notification":
            open_ids.discard(e.get("tool_use_id"))
        if e.get("type") == "user" and isinstance(e.get("message"), dict) and isinstance(e["message"].get("content"), list):
            for b in e["message"]["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") not in async_ids:
                    open_ids.discard(b.get("tool_use_id"))
        if e.get("type") == "result" and isinstance(e.get("modelUsage"), dict):
            usage = e["modelUsage"]
        if e.get("type") != "assistant" or not isinstance(e.get("message"), dict):
            continue
        m = e["message"]
        parent = e.get("parent_tool_use_id")
        if parent in sub_of and m.get("model"):
            sub_models.setdefault(sub_of[parent], Counter())[m["model"]] += 1
            sub_model_by_id.setdefault(parent, m["model"])
        for b in m.get("content") or []:
            if not (isinstance(b, dict) and b.get("type") == "tool_use"):
                continue
            n, inp = b.get("name"), b.get("input")
            if not isinstance(inp, dict):
                inp = {}
            if n in AGENT_TOOLS:
                st = inp.get("subagent_type") or "(unset)"
                types[st] += 1
                per_msg[m.get("id") or e.get("uuid")] += 1
                sub_of[b.get("id")] = st
                open_ids.add(b.get("id"))
                peak = max(peak, len(open_ids))
            elif n == "Workflow":
                workflow += 1
            elif n == "Skill":
                skill += 1
    tok = {}
    for k, v in usage.items():
        f = [v.get(n) if isinstance(v, dict) else None for n in ("inputTokens", "outputTokens", "cacheCreationInputTokens", "cacheReadInputTokens")]
        if all(isinstance(x, (int, float)) for x in f):  # same convention as eval-report.ts: new = no cache reads
            tok[k] = {"new_tokens": sum(f[:3]), "total_tokens": sum(f)}
        else:
            tok[k] = None
    good = [t for t in tok.values() if t]
    return {
        "new_tokens": sum(t["new_tokens"] for t in good) if good else None,
        "total_tokens": sum(t["total_tokens"] for t in good) if good else None,
        "tokens_by_model": tok,
        "peak_concurrent_agents": peak,
        "agent_calls": sum(types.values()),
        "agent_types": dict(types),
        "max_agent_calls_in_one_message": max(per_msg.values(), default=0),
        "workflow_calls": workflow,
        "skill_calls": skill,
        "subagent_models": {k: dict(v) for k, v in sub_models.items()},
        "sub_model_by_id": sub_model_by_id,
        "models_used": sorted(usage),
        "cost_by_model": {k: v.get("costUSD") if isinstance(v, dict) else None for k, v in usage.items()},
        "malformed_lines": bad,
        "setup": setup,
    }


NA = "n/a (no timestamps in stream)"


def _dt(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None


def _d(a, b):
    """seconds between two datetimes, None if either is missing"""
    return None if a is None or b is None else (b - a).total_seconds()


def _union(iv):
    iv, tot, end = sorted(iv), 0.0, None
    for a, b in iv:
        if end is None or a > end:
            tot += b - a
        elif b > end:
            tot += b - end
        end = b if end is None else max(end, b)
    return tot


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _ctx(u):
    return _num(u.get("input_tokens")) + _num(u.get("cache_read_input_tokens")) + _num(u.get("cache_creation_input_tokens"))


def _new(u):
    return _num(u.get("input_tokens")) + _num(u.get("cache_creation_input_tokens")) + _num(u.get("output_tokens"))


def parse_detail(path, wall_s=None):
    """Where time and tokens go, from timestamps/usage already in the stream. None = not derivable."""
    hooks, msgs, uses, results, tasks, ress = {}, {}, {}, [], {}, []
    lead, pending, tmin, tmax, first_lead_ts = [], [], None, None, None
    for line in Path(path).read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        ts = _dt(e.get("timestamp") or e.get("written_at"))
        if ts:
            tmin, tmax = min(tmin or ts, ts), max(tmax or ts, ts)
        t, st, parent = e.get("type"), e.get("subtype"), e.get("parent_tool_use_id")
        if t == "system" and st in ("hook_started", "hook_response"):
            h = hooks.setdefault(e.get("hook_id") or e.get("uuid"), {"name": e.get("hook_name"), "event": e.get("hook_event")})
            h["start" if st == "hook_started" else "end"] = ts
            if st == "hook_response":
                h["chars"] = len(e.get("output") or e.get("stdout") or "")
        elif t == "system" and st in ("task_started", "task_notification"):
            k = tasks.setdefault(e.get("tool_use_id"), {})
            if st == "task_started":
                k["start"] = ts
            else:
                k["end"] = ts
                k["usage"] = e.get("usage") if isinstance(e.get("usage"), dict) else {}
        elif t == "result":
            ress.append(e)
        elif t == "user" and isinstance(e.get("message"), dict) and isinstance(e["message"].get("content"), list):
            for b in e["message"]["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    r = {"id": b.get("tool_use_id"), "ts": ts, "size": len(json.dumps(b.get("content"))), "parent": parent}
                    results.append(r)
                    if parent is None:
                        pending.append(r)
        elif t == "assistant" and isinstance(e.get("message"), dict):
            m = e["message"]
            key = (parent, m.get("id") or e.get("uuid"))
            rec = msgs.get(key)
            if rec is None:
                rec = msgs[key] = {"parent": parent, "model": m.get("model"), "u": {}, "tools": []}
                if parent is None:
                    first_lead_ts = first_lead_ts or ts
                    rec["after"] = [uses.get(r["id"], ("?",))[0] for r in pending]
                    rec["after_chars"] = sum(r["size"] for r in pending)
                    pending = []
                    lead.append(rec)
            if isinstance(m.get("usage"), dict):  # one API message is split over events; keep the largest value per field
                for k, v in m["usage"].items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        rec["u"][k] = max(rec["u"].get(k, 0), v)
            for b in m.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    uses[b.get("id")] = (b.get("name"), ts, parent, inp.get("subagent_type"))
                    rec["tools"].append(b.get("name"))
    # --- time
    hl = []
    for h in hooks.values():
        s_, e_ = h.get("start"), h.get("end")
        ms = None if s_ is None or e_ is None else round(_d(s_, e_) * 1000)
        hl.append({"hook": h["name"], "event": h["event"], "ms": ms, "chars": h.get("chars")})
    hms = [h["ms"] for h in hl if h["ms"] is not None]
    last = ress[-1] if ress else {}
    api_ms = max((r["duration_api_ms"] for r in ress if isinstance(r.get("duration_api_ms"), (int, float))), default=None)
    span = _d(tmin, tmax)
    tool = {}
    iv = []
    for i, (n, t0, par, _) in uses.items():
        x = tool.setdefault(n, {"calls": 0, "timed": 0, "total_s": 0.0, "max_s": 0.0})
        x["calls"] += 1
        d = None
        if n in AGENT_TOOLS and isinstance(tasks.get(i, {}).get("usage"), dict) and isinstance(tasks[i]["usage"].get("duration_ms"), (int, float)):
            d = tasks[i]["usage"]["duration_ms"] / 1000
        elif i not in tasks:
            r = next((r for r in results if r["id"] == i), None)
            d = _d(t0, r["ts"]) if r else None
        if d is not None:
            x["timed"] += 1
            x["total_s"] += d
            x["max_s"] = max(x["max_s"], d)
            if par is None and n not in AGENT_TOOLS:
                iv.append((t0.timestamp(), t0.timestamp() + d))
    for x in tool.values():
        x["total_s"] = round(x["total_s"], 1) if x["timed"] else None
        x["max_s"] = round(x["max_s"], 1) if x["timed"] else None
    wall = wall_s if wall_s is not None else (last.get("duration_ms") / 1000 if isinstance(last.get("duration_ms"), (int, float)) else None)
    tools_s = round(_union(iv), 1) if iv else (None if tmin is None or not uses else 0.0)
    time = {
        "wall_s": wall,
        "stream_span_s": None if span is None else round(span, 1),
        "outside_stream_s": None if wall is None or span is None else round(wall - span, 1),  # runner start/stop before first and after last event
        "first_lead_action_s": None if first_lead_ts is None or tmin is None else round(_d(tmin, first_lead_ts), 1),
        "ttft_ms": last.get("ttft_ms"),
        "hooks": hl,
        "hook_total_ms": sum(hms) if hms else None,
        "api_ms": api_ms,
        "num_turns": last.get("num_turns"),
        "lead_tools_union_s": tools_s,
        "tool_by_name": tool,
    }
    # --- subagents
    subs = []
    for i, (n, t0, par, st) in uses.items():
        if n not in AGENT_TOOLS:
            continue
        tk = tasks.get(i, {})
        u = tk.get("usage") or {}
        mm = [m for (p, _), m in msgs.items() if p == i]
        d = u.get("duration_ms") / 1000 if isinstance(u.get("duration_ms"), (int, float)) else None
        if d is None and i not in tasks:
            r = next((r for r in results if r["id"] == i), None)
            d = _d(t0, r["ts"]) if r else None
        subs.append({
            "id": i, "type": st, "duration_s": None if d is None else round(d, 1),
            "start_s": None if tk.get("start") is None or tmin is None else round(_d(tmin, tk["start"]), 1),
            "end_s": None if tk.get("end") is None or tmin is None else round(_d(tmin, tk["end"]), 1),
            "model": next((m["model"] for m in mm if m["model"]), None),
            "tool_uses": u.get("tool_uses"), "reported_tokens": u.get("total_tokens"),
            "turns": len(mm), "new_tokens": sum(_new(m["u"]) for m in mm), "final_ctx": _ctx(mm[-1]["u"]) if mm else None})
    # --- tokens
    turns, prev = [], None
    for k, m in enumerate(lead):
        c = _ctx(m["u"])
        turns.append({"turn": k, "ctx": c, "out": _num(m["u"].get("output_tokens")), "new": _new(m["u"]),
                      "delta": None if prev is None else c - prev, "after": m["after"], "after_chars": m["after_chars"], "tools": m["tools"]})
        prev = c
    jumps = sorted((t for t in turns if t["delta"] is not None), key=lambda t: -t["delta"])[:3]
    ft = next((t["turn"] for t in turns if t["tools"]), None)
    fa = next((t["turn"] for t in turns if any(n in AGENT_TOOLS for n in t["tools"])), None)
    cuts = [x for x in (ft, fa) if x is not None]
    phases = None
    if turns:
        c1 = ft if ft is not None else len(turns)
        c2 = fa + 1 if fa is not None else len(turns)
        phases = {"before_first_tool": sum(t["new"] for t in turns[:c1]), "to_first_agent": sum(t["new"] for t in turns[c1:c2]) if fa is not None else None,
                  "after": sum(t["new"] for t in turns[c2:]) if fa is not None else sum(t["new"] for t in turns[c1:])}
    mu = last.get("modelUsage") if isinstance(last.get("modelUsage"), dict) else {}
    by_model = {k: {n: _num(v.get(f)) for n, f in (("input", "inputTokens"), ("output", "outputTokens"), ("cache_creation", "cacheCreationInputTokens"), ("cache_read", "cacheReadInputTokens"))}
                for k, v in mu.items() if isinstance(v, dict)}
    inj = [{"hook": h["hook"], "chars": h["chars"]} for h in hl if h["event"] in ("SessionStart", "UserPromptSubmit") and h["chars"] is not None]
    tokens = {
        "by_model": by_model,
        "lead_turns": len(turns),
        "first_turn_ctx": turns[0]["ctx"] if turns else None,
        "last_turn_ctx": turns[-1]["ctx"] if turns else None,
        "growth_per_turn": round((turns[-1]["ctx"] - turns[0]["ctx"]) / (len(turns) - 1)) if len(turns) > 1 else None,
        "ctx_series": [t["ctx"] for t in turns],
        "out_series": [t["out"] for t in turns],
        "top_jumps": [{"turn": t["turn"], "delta": t["delta"], "after": t["after"], "result_chars": t["after_chars"]} for t in jumps],
        "phases_new_tokens": phases,
        "hook_injected_chars": inj,
        "hook_injected_total_chars": sum(i["chars"] for i in inj) if inj else None,
    }
    d = {"time": time, "tokens": tokens, "subagents": subs}
    d["summary"] = _summary(d)
    return d


def _pct(a, b):
    return None if a is None or not b else round(100 * a / b)


def _summary(d):
    t, k, subs = d["time"], d["tokens"], d["subagents"]
    wall, out = t["wall_s"], []
    api = None if t["api_ms"] is None else t["api_ms"] / 1000
    hk = None if t["hook_total_ms"] is None else t["hook_total_ms"] / 1000
    tl = t["lead_tools_union_s"]
    if wall:
        parts = {"API": _pct(api, wall), "hooks": _pct(hk or 0, wall), "lead tools": _pct(tl, wall)}
        rest = None if None in parts.values() or sum(parts.values()) > 100 else 100 - sum(parts.values())
        s = "wall share: " + ", ".join(f"{n} {v}%" if v is not None else f"{n} {NA}" for n, v in parts.items()) + (f", other {rest}%" if rest is not None else "")
        out.append(s + (" (API > wall: includes parallel subagent API time)" if api and api > wall else ""))
    else:
        out.append(f"wall share: n/a (no wall time)")
    p = k["phases_new_tokens"]
    if p:
        tot = sum(v for v in p.values() if v) or 1
        out.append("lead new tokens by phase: " + ", ".join(f"{n} {v} ({round(100 * v / tot)}%)" for n, v in p.items() if v is not None))
    if k["top_jumps"]:
        out.append("top context jumps (tokens added to next turn): " + "; ".join(f"turn {j['turn']} +{j['delta']} after {','.join(j['after']) or '-'}" for j in k["top_jumps"]))
    lt = max(((n, x["max_s"]) for n, x in t["tool_by_name"].items() if x["max_s"] is not None), key=lambda z: z[1], default=None)
    out.append(f"longest tool call: {lt[0]} {lt[1]}s" if lt else f"longest tool call: {NA}")
    ds = [s["duration_s"] for s in subs if s["duration_s"] is not None]
    if ds:
        out.append(f"subagent critical path: longest {max(ds)}s vs sum {round(sum(ds), 1)}s over {len(ds)} calls")
    return out


def _v(x, f="{}"):
    return NA if x is None else f.format(x)


def render_router(r):
    rv = r.get("router")
    out = [f"ROUTING recommended vs actual: strategy(selected)={_selected(r)} candidate={_strategy(r)} exec_style(actual)={r.get('exec_style')} failure_cause={r.get('failure_cause')}"]
    if not isinstance(rv, dict):
        return out + [f"  {rv or NO_EVENTS}"]
    share = r["detail"]["tokens"].get("injected_first_turn_share", "unknown") if isinstance(r.get("detail"), dict) and "tokens" in r["detail"] else "unknown"
    out.append(f"  injected context chars={rv['injected_chars_total']} per_turn={rv['injected_per_turn']} first_turn_share~={share} (chars/4 over first-turn ctx)")
    for c in rv["calls"]:
        out.append(f"  call {c['agent']}: recommended={c['recommended_model']} actual={c['actual_model']} applied={str(c['applied']).lower()} "
                   f"effort={c['effort']} direction={c['direction'] or 'unknown'} status={c['status'] or 'unknown'} "
                   f"dur_ms={_u(c['duration_ms'])} tokens={_u(c['total_tokens'])}")
    p = rv.get("plan")
    if p:
        out.append(f"  plan {p['plan_id']}: {_plan_cell(r)} checkpoint={p['checkpoint']}")
        for t in p["tasks"]:
            out.append(f"  plan task {t['id']}: planned_model={t['planned_model']} actual_model={t['actual_model']} applied={str(t['applied']).lower()}")
    return out


def _u(x):
    return "unknown" if x is None else x


def render_detail(r):
    out = [f"--- detail: {r['arm']} / {r['task']} / r{r['run']} ---"]
    if "detail" not in r:
        return "\n".join(out + [f"({r.get('status')}: no detail)"])
    d = r["detail"]
    if "error" in d:
        return "\n".join(out + [f"detail failed: {d['error']}"])
    t, k = d["time"], d["tokens"]
    out.append(f"TIME wall={_v(t['wall_s'], '{}s')} stream_span={_v(t['stream_span_s'], '{}s')} outside_stream={_v(t['outside_stream_s'], '{}s')} "
               f"first_lead_action={_v(t['first_lead_action_s'], '{}s')} ttft={_v(t['ttft_ms'], '{}ms')} api={_v(t['api_ms'], '{}ms')} turns={_v(t['num_turns'])}")
    out.append(f"  hooks (total {_v(t['hook_total_ms'], '{}ms') if t['hooks'] else 'none in stream'}): " + ("; ".join(f"{h['hook']} {_v(h['ms'], '{}ms')}" for h in t["hooks"]) or "-"))
    for n, x in sorted(t["tool_by_name"].items(), key=lambda z: -z[1]["calls"]):
        out.append(f"  tool {n}: calls={x['calls']} timed={x['timed']} total={_v(x['total_s'], '{}s')} max={_v(x['max_s'], '{}s')}")
    for s in d["subagents"]:
        out.append(f"  agent {s['type']}: dur={_v(s['duration_s'], '{}s')} start={_v(s['start_s'], '{}s')} end={_v(s['end_s'], '{}s')} model={s['model']} "
                   f"tool_uses={s['tool_uses']} reported_tok={s['reported_tokens']} turns={s['turns']} new_tok={s['new_tokens']} final_ctx={s['final_ctx']}")
    out.append(f"TOKENS lead_turns={k['lead_turns']} first_turn_ctx={_v(k['first_turn_ctx'])} last_ctx={_v(k['last_turn_ctx'])} growth/turn={_v(k['growth_per_turn'])}")
    out.append(f"  ctx/turn={k['ctx_series']}  out/turn(streamed)={k['out_series']}")
    for m, v in k["by_model"].items():
        out.append(f"  {m}: in={v['input']} out={v['output']} cache_create={v['cache_creation']} cache_read={v['cache_read']}")
    out.append("  hook-injected chars: " + ("; ".join(f"{i['hook']} {i['chars']}" for i in k["hook_injected_chars"]) + f" (total {k['hook_injected_total_chars']})" if k["hook_injected_chars"] else "none in stream"))
    out += render_router(r)
    out.append("BOTTLENECK")
    out += ["  " + s for s in d["summary"]]
    return "\n".join(out)


def trial_metrics(arm, tdir, detail=False, events=None):
    task, _, run = tdir.name.rpartition("__r")
    row = {"arm": arm, "task": task or tdir.name, "run": run}
    log = tdir / "agent" / "stdout.jsonl"
    if not log.is_file():
        row["status"] = "no-log"
        return row
    res, jev = _load(tdir / "result.json"), _load(tdir / "jev.json")
    ex = res.get("agent_execution") or {}
    row.update(
        status="ok",
        reward=((res.get("verifier_result") or {}).get("rewards") or {}).get("reward"),
        wall_s=_secs(ex.get("started_at"), ex.get("finished_at")),
        cost_usd=(res.get("agent_result") or {}).get("cost_usd"),
    )
    row.update(parse_stream(log))
    row["exec_style"] = exec_style(row)
    ef = find_events(tdir, events)
    sid = jev.get("session_id")
    rv = router_view(load_events(ef).get(sid) if ef and sid else None, row["sub_model_by_id"])
    row["router"] = rv if rv else NO_EVENTS
    row["failure_cause"] = failure_cause(jev, rv)
    if detail:
        try:
            row["detail"] = parse_detail(log, row["wall_s"])
            ft = row["detail"]["tokens"]["first_turn_ctx"]
            if rv and isinstance(rv["injected_chars_total"], int):  # approx: 4 chars per token
                first = rv["injected_per_turn"][0] if rv["injected_per_turn"] else 0
                row["detail"]["tokens"]["injected_first_turn_share"] = round(first / 4 / ft, 3) if ft else "unknown"
        except Exception as ex:  # keep the row; only the detail is lost
            row["detail"] = {"error": f"{type(ex).__name__}: {ex}"}
    return row


def safe_trial(arm, tdir, detail=False, events=None):
    try:
        return trial_metrics(arm, tdir, detail, events)
    except Exception as ex:  # one bad trial must not stop the report
        task, _, run = tdir.name.rpartition("__r")
        return {"arm": arm, "task": task or tdir.name, "run": run, "status": "bad", "reason": f"{type(ex).__name__}: {ex}"}


def collect(out_dirs, detail=False, events=None):
    rows = []
    for out in out_dirs:
        for arm in sorted(p for p in Path(out).iterdir() if p.is_dir()) if Path(out).is_dir() else []:
            for t in sorted(p for p in arm.iterdir() if p.is_dir() and "__r" in p.name):
                rows.append(safe_trial(arm.name, t, detail, events))
    return rows


def aggregate(rows):
    agg = {}
    for arm in sorted({r["arm"] for r in rows}):
        ok = [r for r in rows if r["arm"] == arm and r["status"] == "ok"]
        mean = lambda k: round(statistics.mean(v), 3) if (v := [r[k] for r in ok if r.get(k) is not None]) else None
        walls = [r["wall_s"] for r in ok if r.get("wall_s") is not None]
        agg[arm] = {
            "trials": len(ok),
            "no_log": sum(1 for r in rows if r["arm"] == arm and r["status"] == "no-log"),
            "solved": sum(1 for r in ok if (r.get("reward") or 0) >= 1),
            "median_wall_s": round(statistics.median(walls), 1) if walls else None,
            "mean_cost_usd": mean("cost_usd"),
            "mean_new_tokens": mean("new_tokens"),
            "mean_agent_calls": mean("agent_calls"),
            "parallel_share": round(sum(r["max_agent_calls_in_one_message"] >= 2 for r in ok) / len(ok), 2) if ok else None,
        }
    return agg


# --- recommended (router events) vs actual (stream) ---------------------------------------
NO_EVENTS = "unknown (no router events)"
FAMILIES = ("opus", "sonnet", "haiku")
_EV_CACHE = {}


def _family(name):
    n = str(name or "").lower()
    return next((f for f in FAMILIES if f in n), None)


def applied_state(rec, actual):
    """True/False when both sides have a known model family, else 'unknown'."""
    a, b = _family(rec), _family(actual)
    return "unknown" if a is None or b is None else a == b


def load_events(path):
    """sessionId -> events. Malformed lines skipped; missing file -> {}."""
    try:
        key = (str(path), os.stat(path).st_mtime_ns)
    except (OSError, TypeError):
        return {}
    if key not in _EV_CACHE:
        by = {}
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(e, dict) and isinstance(e.get("sessionId"), str):
                        by.setdefault(e["sessionId"], []).append(e)
        except OSError:
            pass
        _EV_CACHE[key] = by
    return _EV_CACHE[key]


def find_events(tdir, explicit=None):
    for c in (tdir / "router-events.jsonl", tdir / "agent" / "events.jsonl", explicit,
              os.environ.get("JEV_EVENTS"),
              Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "jev-router" / "events.jsonl"):
        if c and Path(c).is_file():
            return c
    return None


def exec_style(r):
    """Actual execution style from the stream (not what the router recommended)."""
    if r.get("workflow_calls"):
        return "workflow"
    n, peak = r.get("agent_calls", 0), r.get("peak_concurrent_agents", 0)
    if n == 0:
        return "no agents"
    if peak >= 2:
        return f"parallel agents (peak {peak})"
    return "one agent" if n == 1 else f"sequential agents ({n})"


def router_view(evs, sub_model_by_id):
    """Recommended vs actual per agent call, strategy and injected chars for one session."""
    if not evs:
        return None
    ctx = [e for e in evs if e.get("event") == "route_context"]
    strat = next((str(e["strategy"]).split("/")[0] for e in ctx if e.get("strategy")), "undecided")
    forks = {e["toolUseId"]: e for e in evs if e.get("event") == "fork" and e.get("routedModel") and e.get("toolUseId")}
    app = {e["toolUseId"]: e for e in evs if e.get("event") == "agent_applied" and e.get("toolUseId")}
    calls = []
    for tid in dict.fromkeys([*forks, *app]):
        f, a = forks.get(tid, {}), app.get(tid, {})
        rec = f.get("routedModel")
        act = a.get("resolvedModel") or sub_model_by_id.get(tid)
        ap = a["applied"] if a.get("applied") in (True, False, "unknown") else (
            "unknown" if f.get("modelApplied") is False else applied_state(rec, act))
        calls.append({"tool_use_id": tid, "agent": a.get("agent") or f.get("selectedAgent") or "unknown",
                      "recommended_model": rec or "unknown", "actual_model": act or "unknown", "applied": ap,
                      "direction": f.get("direction"), "effort": f.get("routedEffort") or "unknown",
                      "status": a.get("status"), "duration_ms": a.get("durationMs"), "total_tokens": a.get("totalTokens"),
                      "tool_uses": a.get("toolUses"),
                      "failed": a.get("status") == "failed"})
    plan = plan_view(evs, sub_model_by_id, calls)
    chars = [e["injectedChars"] for e in ctx if isinstance(e.get("injectedChars"), (int, float))]
    return {"strategy": strat, "injected_chars_total": sum(chars) if chars else "unknown", "injected_per_turn": chars,
            "calls": calls, "plan": plan, "agent_failed": any(e.get("event") == "agent_result" and e.get("failed") for e in evs) or any(c["failed"] for c in calls)}


def plan_view(evs, sub_model_by_id, calls):
    """The registered plan against what ran, or None. A recommended model is never counted as applied."""
    regs = [e for e in evs if e.get("event") == "plan_registered" and e.get("planId")]
    if not regs:
        return None
    reg = regs[-1]
    pid = reg["planId"]
    disp = [e for e in evs if e.get("event") == "plan_dispatch" and e.get("planId") == pid]
    wf = [e for e in evs if e.get("event") == "plan_workflow" and e.get("planId") == pid]
    applied = {(e.get("planId"), e.get("taskId")): e for e in evs if e.get("event") == "agent_applied" and e.get("planId") == pid and e.get("taskId")}
    tasks = [t for t in reg.get("tasks") or [] if isinstance(t, dict)]
    statuses = Counter()
    for e in wf:
        for k, n in (e.get("statuses") or {}).items():
            statuses[k] += n if isinstance(n, int) else 0
    per_task = []
    for t in tasks:
        if t.get("owner") == "lead":
            continue
        a = applied.get((pid, t.get("id")), {})
        act = a.get("resolvedModel") or sub_model_by_id.get(a.get("toolUseId"))
        per_task.append({"id": t.get("id"), "planned_model": t.get("model") or "unknown", "actual_model": act or "unknown",
                         "applied": a.get("applied", "unknown") if a else "unknown"})
    # Workflow agents fire no PreToolUse(Agent), so there is no plan_dispatch: count them from SubagentStart/Stop.
    sub = {"started": 0, "peak": 0}
    if not disp:
        live, after = 0, False
        for e in evs:
            after = after or e is reg
            if after and e.get("event") == "handoff" and str(e.get("agentType", "")).startswith("jev-"):
                if e.get("kind") == "start":
                    live += 1
                    sub["started"] += 1
                    sub["peak"] = max(sub["peak"], live)
                elif e.get("kind") == "stop":
                    live = max(0, live - 1)
    cps = [e for e in evs if e.get("event") == "checkpoint"]
    cp = cps[-1] if cps else {}
    return {"plan_id": pid, "strategy": reg.get("strategy") or "unknown", "effective": reg.get("effective") or reg.get("strategy") or "unknown",
            "planned": len(tasks), "lead_owned": sum(1 for t in tasks if t.get("owner") == "lead"),
            "dispatched": len(disp), "matched": sum(1 for e in disp if e.get("matched") is True),
            "workflow_pieces": sum(e["pieceCount"] for e in wf if isinstance(e.get("pieceCount"), int)) if wf else 0,
            "workflow_statuses": dict(statuses), "workflow_status_known": any(e.get("statusKnown") is True for e in wf), "subagents": sub, "checkpoint": cp.get("why") or cp.get("action") or "unknown", "tasks": per_task}


def _selected(r):
    rv = r.get("router", NO_EVENTS)
    if isinstance(rv, str):
        return "unknown"
    p = rv.get("plan")
    if not p:
        return "none"
    return p["strategy"] if p["strategy"] == p["effective"] else f"{p['strategy']} (effective {p['effective']})"


def _plan_cell(r):
    rv = r.get("router", NO_EVENTS)
    p = None if isinstance(rv, str) else rv.get("plan")
    if not p:
        return "unknown" if isinstance(rv, str) else "none"
    st = ",".join(f"{k}:{v}" for k, v in sorted(p["workflow_statuses"].items())) or "unknown"
    wf = f"wf={p['workflow_pieces']}[{st}]" if p["workflow_status_known"] or not p["workflow_pieces"] else f"wf=launched {p['workflow_pieces']} (final status not visible to hooks)"
    sub = p["subagents"]
    hooks = f" subagents={sub['started']} peak={sub['peak']} (from SubagentStart/Stop hooks)" if sub["started"] else ""
    return (f"planned={p['planned']} dispatched={p['dispatched']} matched={p['matched']} lead={p['lead_owned']} "
            f"{wf}{hooks}")


def failure_cause(jev, rv):
    """'none' when nothing failed; otherwise the recorded cause or 'unknown'."""
    reason = jev.get("errored_reason")
    if jev.get("errored") or reason:
        return str(reason or "unknown")
    if jev.get("permission_denied"):
        return "permission_denied"
    if rv and rv["agent_failed"]:
        return "agent_failed (cause unknown)"
    return "none"


def _strategy(r):
    rv = r.get("router", NO_EVENTS)
    return "unknown" if isinstance(rv, str) else rv["strategy"]


def _applied_sum(r):
    rv = r.get("router", NO_EVENTS)
    if isinstance(rv, str):
        return "unknown"
    c = Counter(str(x["applied"]).lower() for x in rv["calls"])
    return "/".join(f"{k}:{c[k]}" for k in ("true", "false", "unknown") if c[k]) or "no routed calls"


def _k(n):
    return "-" if n is None else f"{n / 1000:.1f}k"


def render(rows, agg):
    out = ["arm | task | run | reward | wall_s | cost_usd | new_tok | total_tok | agents | by_type | max/msg | peak | wf | skill | tools | skills | models | sub_models | strategy | exec_style | model_applied | failure | plan"]
    for r in rows:
        if r["status"] != "ok":
            out.append(f"{r['arm']} | {r['task']} | {r['run']} | {r['status']}" + (f" ({r['reason']})" if r.get("reason") else ""))
            continue
        sm = "; ".join(f"{k}={'+'.join(v)}" for k, v in r["subagent_models"].items()) or "-"
        out.append(" | ".join(map(str, [
            r["arm"], r["task"], r["run"], r["reward"], r["wall_s"],
            None if r["cost_usd"] is None else round(r["cost_usd"], 2), _k(r["new_tokens"]), _k(r["total_tokens"]), r["agent_calls"],
            ",".join(f"{k}:{v}" for k, v in r["agent_types"].items()) or "-",
            r["max_agent_calls_in_one_message"], r["peak_concurrent_agents"], r["workflow_calls"], r["skill_calls"],
            r["setup"].get("tools", "-"), r["setup"].get("skills", "-"),
            ",".join(f"{k}=${v:.2f}" if v is not None else k for k, v in r["cost_by_model"].items()) or "-", sm,
            _strategy(r), r["exec_style"], _applied_sum(r), r["failure_cause"], _plan_cell(r)]))
            + (f"  [malformed={r['malformed_lines']}]" if r["malformed_lines"] else ""))
    out.append("")
    out.append("arm | trials | no_log | solved | median_wall_s | mean_cost_usd | mean_new_tokens | mean_agent_calls | share(max/msg>=2)")
    for a, g in agg.items():
        out.append(" | ".join(map(str, [a, *g.values()])))
    out.append("note: same-named arms from different input dirs are pooled")
    return "\n".join(out)


def main(argv):
    as_json, detail = "--json" in argv, "--detail" in argv
    events = argv[argv.index("--events") + 1] if "--events" in argv and argv.index("--events") + 1 < len(argv) else None
    dirs = [a for a in argv if a not in ("--json", "--detail", "--events", events)]
    if not dirs:
        sys.exit(__doc__)
    rows = []
    for d in dirs:
        got = collect([d], detail, events)
        if not got:
            sys.exit(f"no <arm>/<task>__rN trial dirs under {d}")
        rows += got
    agg = aggregate(rows)
    print(json.dumps({"trials": rows, "aggregate": agg}, indent=2) if as_json else render(rows, agg)
          + ("\n\n" + "\n\n".join(render_detail(r) for r in rows) if detail else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
