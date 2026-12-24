"""Pure helpers for the local benchmark runner: command building, stream parsing,
result building, ordering. No process or filesystem side effects except reading the
router events log."""
import json
import math
import re
from datetime import datetime, timezone

DEFAULT_ARMS = ["jev-off", "jev-on-noboard", "jev-on"]
PARALLEL_ARMS = ["stock", "stock-native", "jev-on"]

# Extra environment per arm. Names are fixed; the values are what the harness reads.
ARM_ENV = {
    "jev-off": {"JEV_DISABLED": "1"},
    "jev-on": {},
    "jev-on-noboard": {"JEV_BOARD_DISABLED": "1"},
    "jev-on-noqa": {"JEV_CODEX_DISABLED": "1"},
    # Like jev-off, and user-level settings, hooks, rules, agents and skills are left out.
    "stock": {"JEV_DISABLED": "1"},
    # Claude Code's own subagent/workflow tools stay enabled (parallel-team); user-level settings come
    # from its config dir (see make_native_config.py), so no --setting-sources.
    "stock-native": {"JEV_DISABLED": "1"},
}

# The solo arm's execution instructions. The review step matches the one the JEV lead gets from
# its policy (review the change, fix "Must fix" findings, run the tests); here the agent does it
# itself because delegation tools are disabled. Neither arm runs Codex QA.
SOLO_INSTRUCTIONS = (
    "Implement and verify the task yourself. Work as a single agent. "
    "Before you report done, review your own diff as a code reviewer would: correctness against "
    "the requirements, security, concurrency and missing tests. Then fix every real problem you "
    "find and run the tests again."
)

# stock-native keeps only the review step: the session decides by itself whether to delegate.
NATIVE_INSTRUCTIONS = (
    "Before you report done, review your own diff as a code reviewer would: correctness against "
    "the requirements, security, concurrency and missing tests. Then fix every real problem you "
    "find and run the tests again."
)

# Extra command-line arguments per arm (appended to the command line).
ARM_ARGS = {
    "stock": ["--setting-sources", "project,local"],
}

# Conservative: run tests and inspect files in the workspace, no network tools, no
# arbitrary shell. Rule syntax is passed to `claude --allowedTools` unchanged.
DEFAULT_ALLOWED_TOOLS = ",".join([
    "Bash(python3:*)", "Bash(node:*)", "Bash(npm test:*)", "Bash(ls:*)", "Bash(cat:*)",
    "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)",
    # Seen denied in benchmark runs (compound commands are checked per part): navigation,
    # read-only search/inspection, and scratch-copy helpers.
    "Bash(cd:*)", "Bash(pwd:*)", "Bash(echo:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(wc:*)",
    "Bash(grep:*)", "Bash(find:*)", "Bash(sort:*)", "Bash(diff:*)", "Bash(sed:*)",
    "Bash(mkdir:*)", "Bash(cp:*)", "Bash(python:*)", "Bash(pytest:*)",
    # Local frontend verification the workspace README instructs (`npm ci`, then `npx vitest run && npm run build`).
    # Observed denied in two PMIS runs (npm ci 11x, npx vitest 9x, npm run build 6x, npx tsc 5x); every arm gets the same list.
    "Bash(npm ci:*)", "Bash(npx vitest:*)", "Bash(npx tsc:*)", "Bash(npm run build:*)",
    "Agent", "Task", "Workflow", "Read", "Edit", "Write", "Glob", "Grep", "Skill",
])

DEFAULT_PERMISSION_MODE = "acceptEdits"

MODEL_ALIASES = {"opus", "sonnet", "haiku", "default", "best", "opusplan"}

# Infrastructure-error patterns (case-insensitive). Numbers must stand alone so token
# counts and durations such as 14290 or 0.401 do not match.
ERROR_PATTERNS = [
    r"rate[ _-]?limit",
    r"usage[ _-]?limit",
    r"overloaded",
    r"authentication",
    r"(?<![\w.])401(?![\w.])",
    r"(?<![\w.])429(?![\w.])",
]
_ERROR_RE = re.compile("|".join("(?:%s)" % p for p in ERROR_PATTERNS), re.IGNORECASE)


def validate_model(model):
    """Return an error string when `model` is not a pinned full model id, else None."""
    m = (model or "").strip()
    if not m or m.lower() in MODEL_ALIASES or m.lower().startswith(("opus[", "sonnet[", "haiku[")):
        return "model must be a full model id (e.g. claude-sonnet-5-6), not the alias %r" % model
    if "-" not in m or not any(ch.isdigit() for ch in m):
        return "model %r does not look like a full model id" % model
    return None


def rotation(arms, task_index, run):
    start = (task_index + run) % len(arms)
    return arms[start:] + arms[:start]


def plan_order(task_ids, arms, runs):
    plan = []
    for r in range(runs):
        for t, task in enumerate(task_ids):
            for arm in rotation(arms, t, r):
                plan.append({"index": len(plan), "run": r, "task": task, "arm": arm})
    return plan


def build_argv(claude_bin, prompt, model, max_turns, permission_mode, allowed_tools,
               arm=None, max_budget_usd=None, strict_mcp_config=False, no_session_persistence=False,
               parallel_team=False):
    argv = [claude_bin, "-p", prompt, "--output-format", "stream-json", "--verbose",
            "--model", model, "--max-turns", str(max_turns),
            "--permission-mode", permission_mode, "--allowedTools", allowed_tools]
    if max_budget_usd is not None:
        argv += ["--max-budget-usd", str(max_budget_usd)]
    if strict_mcp_config:
        argv.append("--strict-mcp-config")
    if no_session_persistence:
        argv.append("--no-session-persistence")
    argv += ARM_ARGS.get(arm, [])
    if parallel_team and arm == "stock":
        argv += ["--append-system-prompt", SOLO_INSTRUCTIONS,
                 "--disallowedTools", "Agent,Task,TeamCreate,Workflow"]
    elif parallel_team and arm == "stock-native":
        argv += ["--append-system-prompt", NATIVE_INSTRUCTIONS]
    return argv


def recorded_command(argv):
    """The command line as recorded in jev.json: the prompt (argv[2]) is replaced."""
    return argv[:2] + ["<prompt>"] + argv[3:]


def arm_env(arm, parallel_team=False):
    """Arm variables; a parallel-team comparison runs no Codex QA in either arm."""
    env = dict(ARM_ENV.get(arm, {}))
    if parallel_team and arm == "jev-on":
        env["JEV_CODEX_DISABLED"] = "1"
    return env


def arm_env_names(arm, config_dir, parallel_team=False, effort=None):
    names = sorted(arm_env(arm, parallel_team))
    if effort:
        names.append("CLAUDE_CODE_EFFORT_LEVEL")
    if config_dir:
        names.append("CLAUDE_CONFIG_DIR")
    names.append("DISABLE_AUTOUPDATER")
    names.append("ENABLE_CLAUDEAI_MCP_SERVERS")
    return names


# Switches owned by the arms: whatever the parent exports must never reach a child.
ARM_SWITCHES = ("JEV_DISABLED", "JEV_CODEX_DISABLED", "JEV_BOARD_DISABLED")


def inherited_switches(base_env):
    """Names (never values) of arm switches present in the parent environment."""
    return [k for k in ARM_SWITCHES if k in base_env]


def base_env_without_switches(base_env):
    return {k: v for k, v in base_env.items() if k not in ARM_SWITCHES}


def verifier_env(base_env):
    """Hidden-test environment: the agent's switch-stripped base environment without any
    arm variable (no JEV_* switch, CLAUDE_CONFIG_DIR only if the parent had it)."""
    env = base_env_without_switches(base_env)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def build_env(base_env, arm, config_dir, parallel_team=False):
    env = base_env_without_switches(base_env)
    env.update(arm_env(arm, parallel_team))
    if config_dir:
        env["CLAUDE_CONFIG_DIR"] = config_dir
    env["DISABLE_AUTOUPDATER"] = "1"
    # Account connectors (claude.ai) connect asynchronously: one arm saw 73 tools, another 308 for the same
    # config. Every arm runs without them so the tool set cannot depend on connection timing.
    env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    return env


def matches_error_pattern(text):
    m = _ERROR_RE.search(text or "")
    return m.group(0) if m else None


def _strings(value):
    """Every string VALUE in a JSON structure, in document order; never keys, never numbers.
    Iterative, so any nesting depth the parser accepted is safe."""
    stack = [value]
    while stack:
        v = stack.pop()
        if isinstance(v, str):
            yield v
        elif isinstance(v, dict):
            stack.extend(reversed(list(v.values())))
        elif isinstance(v, list):
            stack.extend(reversed(v))


def _scannable(obj):
    """Text of a stream value worth scanning for infrastructure errors. Top-level strings
    and arrays are scanned whole. Assistant/user messages are not scanned: the agent may
    write 'rate limit' in code. On a successful result line (subtype "success", is_error
    not true) the agent's own `result` summary and `permission_denials` (echoed tool inputs)
    are skipped for the same reason; any other
    result line is scanned fully."""
    if not isinstance(obj, dict):
        return list(_strings(obj))
    t = obj.get("type")
    if t in ("assistant", "user"):
        return []
    if t == "system" and str(obj.get("subtype") or "").startswith("task_"):
        # task_started/progress/notification carry the lead's prompt and subagent text.
        return []
    if t == "system" and obj.get("subtype") == "init":
        # The session's inventory (tool, skill, MCP names such as show_usage_limits), not an error.
        return []
    if t == "result" and obj.get("subtype") == "success" and obj.get("is_error") is not True:
        # permission_denials echo the denied tool inputs (code the agent tried to write).
        obj = {k: v for k, v in obj.items() if k not in ("result", "permission_denials")}
    return list(_strings(obj))


def _reject_constant(name):
    raise ValueError("non-finite JSON constant %s" % name)


class _IntTooLarge(str):
    """Type of INT_TOO_LARGE; a str subclass so that it serialises, distinct from any parsed string."""


# What strict_loads returns for an integer literal with more than MAX_INT_DIGITS digits. It is
# not an int or float, so it is never a valid counter, and metadata holding it is dropped.
INT_TOO_LARGE = _IntTooLarge("<integer too large>")
MAX_INT_DIGITS = 40


def _parse_int(literal):
    """int(literal), or INT_TOO_LARGE when it has more than MAX_INT_DIGITS digits (sign not
    counted). Keeps parsing independent of Python 3.10+'s int conversion digit limit."""
    if len(literal.lstrip("-")) > MAX_INT_DIGITS:
        return INT_TOO_LARGE
    return int(literal)


def strict_loads(text):
    """json.loads that rejects NaN, Infinity and -Infinity and parses integers longer than
    MAX_INT_DIGITS digits as INT_TOO_LARGE. Float literals use float(): a huge exponent gives
    +/-inf, which finite_json/finite_number turn into null before anything is written."""
    return json.loads(text, parse_constant=_reject_constant, parse_int=_parse_int)


INIT_KEYS = ("model", "permissionMode", "claude_code_version", "agents", "skills", "plugins", "mcp_servers")


def init_record(obj):
    """Only the listed keys of a system/init line, plus tools_count."""
    rec = {k: obj[k] for k in INIT_KEYS if k in obj}
    if isinstance(obj.get("tools"), list):
        rec["tools_count"] = len(obj["tools"])
    return rec


def builder_activity(events, builder_calls):
    """Count overlapping lifetimes with both a start and a terminal event in this stream."""
    starts, started, boundaries = {}, set(), []
    for index, (subtype, task_id, tool_id, status) in enumerate(events):
        if subtype == "task_started" and tool_id in builder_calls:
            starts.setdefault(task_id, index)
            started.add(task_id)
        elif subtype == "task_notification" and status in ("completed", "failed", "stopped"):
            start = starts.pop(task_id, None)
            if start is not None:
                boundaries.extend(((start, 1), (index, -1)))
    peak = running = 0
    for _, change in sorted(boundaries):
        running += change
        peak = max(peak, running)
    return len(started), peak


def _context_tokens(message):
    """Prompt size of one assistant message: input + cache read + cache creation, or None."""
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict):
        return None
    total = 0
    for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        value = usage.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        total += value
    return total


def parse_stream(text):
    """Parse stream-json stdout. Lines are split on "\n" only (U+2028 and friends may
    appear raw inside JSON strings). Non-JSON lines, including lines with NaN/Infinity,
    are ignored for counting but kept for error scanning."""
    out = {"result": None, "agent_calls": 0, "agent_types": [], "skill_calls": 0, "skills": [],
           "codex_calls": 0, "permission_denied": 0, "permission_denied_async": 0,
           "session_id": None, "scan_text": [], "init": None}
    builder_calls, task_events = set(), []
    lead_turns, last_lead_id, sub_peaks = [], None, {}
    for line in (text or "").split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            obj = strict_loads(line)
        except (ValueError, RecursionError):
            out["scan_text"].append(line)
            continue
        if isinstance(obj, dict) and obj.get("type") == "rate_limit_event":
            # Claude Code emits this informational line on every run; only a refused request is an error.
            info = obj.get("rate_limit_info")
            status = info.get("status") if isinstance(info, dict) else None
            if status not in ("allowed", "allowed_warning"):
                out["scan_text"].append("rate_limit status %s" % status)
            continue
        out["scan_text"].extend(_scannable(obj))
        if not isinstance(obj, dict):
            continue
        if obj.get("session_id") and not out["session_id"]:
            out["session_id"] = obj["session_id"]
        t = obj.get("type")
        if t == "system":
            subtype = obj.get("subtype")
            if subtype == "permission_denied":
                out["permission_denied"] += 1
                out["permission_denied_async"] += obj.get("decision_reason_type") == "asyncAgent"
            if subtype == "init" and out["init"] is None:
                out["init"] = init_record(obj)
            task_id, tool_id = obj.get("task_id"), obj.get("tool_use_id")
            if (subtype in ("task_started", "task_notification")
                    and isinstance(task_id, str)
                    and (subtype == "task_notification"
                         or obj.get("task_type") == "local_agent" and isinstance(tool_id, str))):
                task_events.append((subtype, task_id, tool_id, obj.get("status")))
        if t == "result":
            out["result"] = obj
        elif t == "assistant":
            msg = obj.get("message")
            size = _context_tokens(msg)
            parent = obj.get("parent_tool_use_id")
            if size is not None and isinstance(parent, str):
                sub_peaks[parent] = max(sub_peaks.get(parent, 0), size)
            elif size is not None and not parent:
                mid = msg.get("id")
                if mid is None or mid != last_lead_id:
                    lead_turns.append(size)
                last_lead_id = mid
            content = msg.get("content") if isinstance(msg, dict) else None
            for b in content if isinstance(content, list) else []:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                name, inp = b.get("name"), b.get("input")
                inp = inp if isinstance(inp, dict) else {}
                if name in ("Agent", "Task"):
                    out["agent_calls"] += 1
                    if inp.get("subagent_type"):
                        out["agent_types"].append(inp["subagent_type"])
                    if inp.get("subagent_type") == "jev-builder" and isinstance(b.get("id"), str):
                        builder_calls.add(b["id"])
                elif name == "Skill":
                    out["skill_calls"] += 1
                    if inp.get("skill"):
                        out["skills"].append(inp["skill"])
                elif name == "Bash" and isinstance(inp.get("command"), str) and "codex-task.sh" in inp["command"]:
                    out["codex_calls"] += 1
    if out["result"] and out["result"].get("session_id"):
        out["session_id"] = out["result"]["session_id"]
    out["builders_started"], out["peak_parallel_builders"] = builder_activity(task_events, builder_calls)
    # Prompt size per lead turn (one turn may span several stream lines with the same message id)
    # and the largest prompt each sub-agent reached: where the context actually fills up.
    out["context"] = {
        "lead_turns": len(lead_turns),
        "lead_start": lead_turns[0] if lead_turns else None,
        "lead_peak": max(lead_turns) if lead_turns else None,
        "lead_total": sum(lead_turns),
        "subagent_peaks": sorted(sub_peaks.values()),
    }
    return out


def classify_errored(parsed, timed_out, returncode, stderr_text):
    """Return a reason string when the trial is an infrastructure error, else None."""
    result = parsed["result"]
    if timed_out:
        return "timeout"
    if result is None:
        return "no result object (exit code %s)" % returncode
    if result.get("subtype") == "error_during_execution":
        return "error_during_execution"
    for chunk in parsed["scan_text"] + [stderr_text or ""]:
        hit = matches_error_pattern(chunk) if chunk else None
        if hit:
            return "rate-limit or authentication error (matched %r)" % hit
    return None


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def finite_json(value):
    """`value` with every non-finite float replaced by None (recursively)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: finite_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [finite_json(v) for v in value]
    return value


MAX_METADATA_DEPTH = 20
# Largest integer accepted as a token counter (and as any other number the runner writes).
MAX_TOKEN_COUNT = 10 ** 15
# Integers with this many digits or more may not be printable (Python 3.10+ limits int->str
# conversion to 4300 digits by default); raw metadata holding one is dropped.
_UNPRINTABLE_INT = 10 ** 4299


def _unsafe_shape(value, max_depth):
    """True when `value` nests containers more than `max_depth` deep or holds an integer too
    long to print (or INT_TOO_LARGE, its parsed form). Iterative: never recurses, whatever
    the depth."""
    stack = [(value, 0)]
    while stack:
        v, depth = stack.pop()
        if isinstance(v, _IntTooLarge):
            return True
        if isinstance(v, (dict, list)):
            if depth + 1 > max_depth:
                return True
            stack.extend((c, depth + 1) for c in (v.values() if isinstance(v, dict) else v))
        elif isinstance(v, int) and not isinstance(v, bool) and abs(v) >= _UNPRINTABLE_INT:
            return True
    return False


def _json_text(value):
    return json.dumps(value, allow_nan=False)


def bounded_json(value, max_depth=MAX_METADATA_DEPTH):
    """(clean, True) with non-finite floats replaced by None, or (None, False) when `value`
    is nested too deeply, holds an unprintable integer, or raises while checked or
    serialised. Never raises for any parsed JSON value."""
    try:
        if _unsafe_shape(value, max_depth):
            return None, False
        clean = finite_json(value)
        _json_text(clean)
        return clean, True
    except (RecursionError, ValueError, OverflowError):
        return None, False


def bound_metadata(record):
    """`record` with each field passed through bounded_json (`init` key by key); a field that
    fails becomes null and is named in `metadata_dropped` (sorted)."""
    out, dropped = {}, []
    for k, v in record.items():
        if k == "init" and isinstance(v, dict):
            init = {}
            for ik, iv in v.items():
                init[ik], ok = bounded_json(iv)
                if not ok:
                    dropped.append("init." + ik)
            out[k] = init
            continue
        out[k], ok = bounded_json(v)
        if not ok:
            dropped.append(k)
    out["metadata_dropped"] = sorted(dropped)
    return out


def finite_number(value):
    """A finite int/float (never a bool), else None. An int beyond +/-MAX_TOKEN_COUNT is None
    so that every number written stays printable."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, int):
        return value if abs(value) <= MAX_TOKEN_COUNT else None
    return value if math.isfinite(value) else None


def token_count(value):
    """A usage counter: an int (never a bool or float) with 0 <= value <= MAX_TOKEN_COUNT,
    else None."""
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_TOKEN_COUNT:
        return value
    return None


def usage_numbers(result):
    """The four usage counters; a missing or invalid counter is None."""
    u = (result or {}).get("usage")
    u = u if isinstance(u, dict) else {}
    keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    return {k: token_count(u.get(k)) for k in keys}


MODEL_USAGE_KEYS = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")


def model_usage_totals(result):
    """(input, cache, output) summed over `modelUsage`, or None unless it is a non-empty
    object whose every entry has the four token fields as non-negative integers."""
    mu = (result or {}).get("modelUsage")
    if not isinstance(mu, dict) or not mu:
        return None
    tot = {k: 0 for k in MODEL_USAGE_KEYS}
    for entry in mu.values():
        if not isinstance(entry, dict):
            return None
        for k in MODEL_USAGE_KEYS:
            v = token_count(entry.get(k))
            if v is None:
                return None
            tot[k] += v
    return (tot["inputTokens"] + tot["cacheCreationInputTokens"] + tot["cacheReadInputTokens"],
            tot["cacheReadInputTokens"], tot["outputTokens"])


def token_totals(result):
    """(source, input, cache, output): modelUsage when valid (covers sub-agents), else the
    top-level `usage`. source is None when there is no result."""
    if result is None:
        return None, None, None, None
    mu = model_usage_totals(result)
    if mu is not None:
        return ("modelUsage",) + mu
    u = usage_numbers(result)
    parts = [u["input_tokens"], u["cache_creation_input_tokens"], u["cache_read_input_tokens"]]
    return "usage", (None if None in parts else sum(parts)), u["cache_read_input_tokens"], u["output_tokens"]


def cost_usd(value):
    v = finite_number(value)
    return v if v is not None and v >= 0 else None


def build_result(task_id, run, started_at, finished_at, agent_started, agent_finished,
                 parsed, reward, errored_reason, traceback_text=""):
    result = parsed["result"]
    agent_result = None
    if result is not None:
        _, n_in, n_cache, n_out = token_totals(result)
        agent_result = {
            "n_input_tokens": n_in,
            "n_cache_tokens": n_cache,
            "n_output_tokens": n_out,
            "cost_usd": cost_usd(result.get("total_cost_usd")),
        }
    exception = None
    if errored_reason:
        exception = {
            "exception_type": errored_reason.split(" ")[0].replace("-", "_"),
            "exception_message": errored_reason,
            "exception_traceback": traceback_text or "",
            "occurred_at": finished_at,
        }
    return {
        "task_name": task_id,
        "trial_name": "%s__r%d" % (task_id, run),
        "started_at": started_at,
        "finished_at": finished_at,
        "agent_execution": {"started_at": agent_started, "finished_at": agent_finished},
        "agent_result": agent_result,
        "verifier_result": None if reward is None else {"rewards": {"reward": reward}},
        "exception_info": exception,
    }


ROUTE_KEYS = ["hook_fired", "tool_route_rows", "prompt_route_rows", "route_source", "route_model", "route_agent", "route_skill",
              "mutability", "route_latency_ms", "failure"]


def route_fields(events_path, session_id):
    """Fields from the router events log for one session. Never raises."""
    fields = {k: None for k in ROUTE_KEYS}
    if not events_path or not session_id:
        return fields
    try:
        rows = []
        with open(events_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    row = strict_loads(line)
                except (ValueError, RecursionError):
                    continue
                if (isinstance(row, dict) and row.get("event") == "route"
                        and row.get("sessionId") == session_id):
                    rows.append(row)
        if not rows:
            return fields
        prompt_rows = [r for r in rows if r.get("stage") == "prompt"]
        fields["prompt_route_rows"] = len(prompt_rows)
        fields["tool_route_rows"] = len(rows) - len(prompt_rows)
        if prompt_rows:
            first = prompt_rows[0]
            fields["hook_fired"] = True
            fields.update(route_source=first.get("source"), route_model=first.get("model"),
                          route_agent=first.get("agent"), route_skill=first.get("skill"),
                          mutability=first.get("mutability"),
                          route_latency_ms=finite_number(first.get("latencyMs")),
                          failure=first.get("failure"))
            fields = finite_json(fields)
    except Exception:
        return {k: None for k in ROUTE_KEYS}
    return fields
