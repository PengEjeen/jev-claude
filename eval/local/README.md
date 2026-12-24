# Local benchmark runner (no Docker)

**Threat model.** Task directories are written by the developer running the tool and are
checked for mistakes, not for malice. Whatever the agent leaves in its temporary
workspace is untrusted: it must not be able to make the runner write outside that
temporary workspace, crash the run, or lose a trial's artifacts. (The agent itself is
not sandboxed; see Permissions.)

Runs Claude Code headless (`claude -p`) once per (task, arm, run) in a fresh temporary
directory, scores the result with hidden tests, and writes the Harbor job layout so the
existing scorer (`jev-harness-router`, `npm run eval:agent`) can read it. Python 3.9,
stdlib only. Trials run sequentially, one at a time (parallel runs under one Claude
configuration directory are not supported).

## What it measures

Whether the JEV harness changes task outcome, cost, tokens and turns for the same model.
The model id must be a full pinned id (`claude-sonnet-5-6`); bare aliases such as `opus`,
`sonnet`, `haiku` are rejected so runs stay comparable.

## Arms

| Arm | Extra env | Meaning |
|---|---|---|
| `jev-off` | `JEV_DISABLED=1` | harness hooks disabled |
| `jev-on` | none | full harness |
| `jev-on-noboard` | `JEV_BOARD_DISABLED=1` | harness on, shared session board off |
| `jev-on-noqa` | `JEV_CODEX_DISABLED=1` | harness on, Codex QA gate disabled |
| `stock` | `JEV_DISABLED=1` | like `jev-off`, plus `--setting-sources project,local` |
| `stock-native` | `JEV_DISABLED=1` | user-level settings come from its config dir (no `--setting-sources`); under `--parallel-team` Claude Code's own subagent/workflow tools stay enabled |

The default `--arms` are `jev-off,jev-on-noboard,jev-on`; `jev-on-noqa` is available but not default.

Under `--parallel-team`, `jev-on` also gets `JEV_CODEX_DISABLED=1`, so no arm runs Codex QA.

`stock` is not in the default `--arms`; ask for it explicitly (`--arms jev-off,stock`). Per
the Claude Code documentation, `--setting-sources project,local` leaves out user
`settings.json` (hooks), `~/.claude/rules` and user agents, skills and commands, and keeps
the login. So `stock` differs from `jev-off` by ALL user-level customisations, not only
JEV. Per-arm extra arguments live in `ARM_ARGS` in `trial.py` and show up in dry-run output
and in the `command` recorded in `jev.json`.

Arm order rotates: for run `r` and task index `t` (sorted ids) the arms start at
`(t + r) mod len(arms)`, so no arm always goes first.

## Solo Opus versus a parallel JEV team

Use `--parallel-team` with the [Bookshop pickup task](tasks-pickup/README.md). Both arms receive
the same task prompt. The default arms are `stock`, `stock-native` and `jev-on` (any subset
can be passed with `--arms`):

- `stock`: plain Claude Code works solo (`--disallowedTools Agent,Task,TeamCreate,Workflow` plus a
  solo review prompt).
- `stock-native`: plain Claude Code with its own subagent tools enabled; the only added prompt
  is the review step, and the session decides by itself whether to delegate. Its
  `execution_format_met` is true whenever the trial produced a result.
- `jev-on`: the JEV lead follows its usual delegation rules; JEV model tiers are unchanged.

Under `--parallel-team`, `jev.json` also records `agent_calls` (Agent tool calls of any
subagent type). The runner records the number of implementation workers, evidence of their overlap,
wall time through verification, integration tests passed and reported session cost.

`--effort LEVEL` (low, medium, high, xhigh or max) exports `CLAUDE_CODE_EFFORT_LEVEL=LEVEL` to
every arm's child process. Without the flag, a `CLAUDE_CODE_EFFORT_LEVEL` already exported in the
parent shell is inherited unchanged. Either way the value is recorded as `effort` in `jev.json`, and
`--resume` reruns a trial recorded under a different effort. No flag forces the subagent model.

## Same environment for native vs JEV

`stock-native` should have the same user tools, plugins, skills, MCP config and permissions as
`jev-on`, minus the JEV pieces (hooks, `JEV_*` env, `jev-*` agents, `rules/superpowers.md`, the
`creative-web-development` skill, `CLAUDE.md`). Build that directory (symlinks, plus filtered copies
of `settings.json` and `settings.local.json`) and pass it:

    python3 eval/local/make_native_config.py /tmp/cfg-native
    python3 eval/local/run.py ... --arms stock-native,jev-on --config-dir stock-native=/tmp/cfg-native

`jev-on` gets no config dir and uses the ambient `~/.claude`. `exec_metrics.py` shows each arm's
tool and skill counts; compare them to confirm the environments match.

## Why isolated config directories matter

`JEV_DISABLED=1` only switches off the hooks. Without an isolated `CLAUDE_CONFIG_DIR`,
`jev-off` still loads the installed JEV rules (`~/.claude/rules`), the `jev-*` agent
definitions and plugins from the ambient configuration, so the arms are not really
different. Give each arm its own directory with `--config-dir ARM=DIR` (exported to the
child as `CLAUDE_CONFIG_DIR`). The `jev-off` directory should contain no JEV rules,
agents or hooks; the `jev-on*` directories should contain the harness. When an arm has no
directory, the runner prints a warning to stderr naming that arm and the child inherits the
ambient setup (for `stock` the warning says user-level settings are excluded by
`--setting-sources` but the login and plugins directory are shared; for `stock-native` it says the
arm loads the ambient JEV rules and agents and is not a native baseline).
Router telemetry is read from `<config dir>/jev-router/events.jsonl` (or `~/.claude` when
ambient).

## Open question: authenticating an isolated config directory (user decision)

An empty config directory has no login. Under a subscription there are two options:

1. A long-lived token from `claude setup-token`, exported as `CLAUDE_CODE_OAUTH_TOKEN`
   in the shell that runs the tool (it is inherited by every arm).
2. Point all arms at separately prepared directories, each logged in by you.

This must be decided by the user. The runner does not copy, read or script credentials.

## Permissions (trade-off)

This runs on your real machine, not in a container. The default is
`--permission-mode acceptEdits` with a conservative `--allowed-tools` list:

```
Bash(python3:*),Bash(node:*),Bash(npm test:*),Bash(ls:*),Bash(cat:*),Bash(git status:*),Bash(git diff:*),Bash(git log:*),Bash(git show:*),Bash(cd:*),Bash(pwd:*),Bash(echo:*),Bash(head:*),Bash(tail:*),Bash(wc:*),Bash(grep:*),Bash(find:*),Bash(sort:*),Bash(diff:*),Bash(sed:*),Bash(mkdir:*),Bash(cp:*),Bash(python:*),Bash(pytest:*),Bash(npm ci:*),Bash(npx vitest:*),Bash(npx tsc:*),Bash(npm run build:*),Agent,Task,Workflow,Read,Edit,Write,Glob,Grep,Skill
```

Edits happen in a temporary copy of the workspace. The allowlist narrows what the agent
may start without asking, but it is NOT a sandbox and does not prevent arbitrary
commands: an allowed interpreter (`python3`, `node`) can launch any subprocess and touch
files anywhere your user can. The cost of the list: anything outside it is denied in
headless mode, which can fail a trial that legitimately needs another command (and can
differ between arms if one arm's workflow needs a command the list lacks). Change the mode with `--permission-mode` and the
list with `--allowed-tools "<comma list>"` (rule syntax is passed through unchanged). The
runner never defaults to `bypassPermissions`; choosing it is your call.

## Task format

```
<tasks>/<task_id>/task.json      {"prompt": "..." | "prompt_file": "prompt.md",
                                  "test_cmd": ["python3","-m","unittest","-q"], "test_timeout_s": 120}
<tasks>/<task_id>/workspace/     files the agent starts with (copied to a temp dir)
<tasks>/<task_id>/hidden/        copied over the workspace after the agent finishes
```

The agent never sees `hidden/`; the task directory is never modified. Every directory
directly under `--tasks` that matches the selection (`--only`) is a task, except names
starting with `.` and `__pycache__`; loose files are ignored. Tasks are validated before
any trial runs (also with `--dry-run`); an invalid task is an error naming the task and
the field:

- `task.json` must exist and be a file (a selected directory without one is an error);
- `workspace/`, `hidden/` and, when present, `reference/` must be real directories, not
  symlinks;
- every symlink inside `workspace/` must be relative and resolve inside `workspace/`
  (an absolute link is rejected even when it points inside, because the copy would still
  point at the source); such links are copied as symlinks;
- exactly one of `prompt` / `prompt_file` must give a non-empty prompt; `prompt_file`
  must be a regular file directly inside the task directory (not a symlink, not under
  `hidden/` or `reference/` or any subdirectory);
- `test_cmd` a non-empty list of strings, `test_timeout_s` a finite positive number
  (default 120; NaN, infinities and booleans are rejected);
- neither the prompt nor any `test_cmd` element may contain a NUL character.

`--timeout-s` must be a finite positive number and `--max-turns` at least 1; string
options must not contain NUL. `--out` must not be the filesystem root or be inside,
equal to, or contain the tasks directory (real paths compared component-wise, checked
before anything is created). Before a trial directory is written or deleted, the real
path of its parent (`<out>/<arm>`) must be inside the real `--out` and outside the tasks
directory, otherwise the run stops with an error (for example an arm directory that is a
symlink into the task tree); a trial directory that is itself a symlink is removed as a
link, never followed. Before the first trial the real paths of all arm directories are
compared, and the run stops with an error when two arms resolve to the same directory.
Examples (each also has a `reference/` solution used only by the
tests): `tasks-example/`.

### Hidden tests

After the agent finishes, every symlink the agent left in the temporary workspace whose
target resolves outside it (checked with `lstat`/`readlink`, never followed while walking;
a dangling link, or one too long to resolve, counts as outside) is removed, and the
removed links' relative paths are recorded in `jev.json` as `removed_links` (null when the
hidden tests did not run). Links that resolve inside the workspace are kept. Then
`hidden/` is copied over the temporary workspace. Any error while reading `hidden/` (for
example an unreadable subdirectory) is a `verifier_setup_failed` trial: an incomplete
overlay is never graded. For each path
the copy writes, whatever the agent left there is removed first if it is a symlink, a
file where a directory is needed, a directory where a file is needed, or any existing
file (checked with `lstat`, links are never followed), and every directory written into
must resolve inside the temporary workspace. The hidden tests run with the same switch-stripped base environment as the agent minus the arm variables: `JEV_DISABLED` and `JEV_CODEX_DISABLED` absent, `CLAUDE_CONFIG_DIR` not set by the runner.
(A `CLAUDE_CONFIG_DIR` exported in the parent shell is inherited unchanged;
`PYTHONDONTWRITEBYTECODE=1` is added.) Any failure while copying or starting the tests
records the trial as errored with reason `verifier_setup_failed` (`exception_info` set
with the traceback, `verifier_result` null); all artifact files are still written, the
temporary directory is removed, and the run continues with the next trial.

All artifact files of a trial are written before its temporary directory is removed. The
removal is iterative and never follows symlinks, so a very deep tree left by the agent
does not hit the recursion or path-length limits. A removal that fails anyway never
aborts the run: the error is recorded in `jev.json` as `cleanup_error` (null otherwise)
and one stderr line names the leftover directory. A process
left behind that keeps the output pipes open cannot hang the run: after the timeout the
group is killed and the pipes are closed after a short grace period.

## Usage

```
python3 eval/local/run.py --tasks eval/local/tasks-example --out runs/pilot \
    --model claude-sonnet-5-6 --runs 3 \
    --config-dir jev-off=/path/cfg-off --config-dir jev-on=/path/cfg-on --config-dir jev-on-noqa=/path/cfg-noqa
```

Options: `--arms`, `--only GLOB` (repeatable), `--max-turns 60`, `--timeout-s 1800`,
`--claude-bin` (a value with a path separator is resolved to an absolute path once at
start, relative to the invocation directory; a bare name is looked up on PATH),
`--permission-mode`, `--allowed-tools`, `--dry-run`, `--resume` (skips a trial only when
its `result.json` parses strictly, without `NaN`/`Infinity` literals, to a JSON object
with a `"task_name"` string; anything else, including an empty, truncated or non-object
file, is rerun). The end-of-run summary reads skipped results defensively: a trial is
solved only when `verifier_result.rewards.reward` is a number equal to 1, and errored
when `exception_info` is an object and there is no `rewards` object.

Dry run (prints order, arm, task, run, exact argv and extra env names; runs nothing):

```
python3 eval/local/run.py --tasks eval/local/tasks-example --out /tmp/local-dry \
    --model claude-sonnet-5-6 --dry-run
```

Errors: a trial is `errored` (verifier_result null, not tested) when the
`claude` binary cannot be started (`launch_failed`), no result object,
`error_during_execution`, or a rate-limit/authentication pattern (see
`ERROR_PATTERNS` in `trial.py`). A trial that ends with `error_max_turns` or
`error_max_budget_usd` is still tested, and its reward is whatever the hidden tests say
(the work product is graded); the subtype is recorded as `subtype` in `jev.json`.
An agent timeout is also tested and scored (reward 0 or 1, with `exception_info` kept), so a
slow trial counts as a failure with its real duration instead of vanishing from the score.

Per-trial output in `<out>/<arm>/<task_id>__r<run>/`: `result.json`,
`agent/trajectory.json` (always written: `{"final_metrics": {"total_steps": <num_turns or null>}}`),
`agent/stdout.jsonl` and `agent/stderr.txt` (the exact bytes the process produced; both
empty when it could not be started, the launch error then appears only in
`exception_info.exception_message` and `jev.json`'s `errored_reason`),
`verifier/test-output.txt`, and `jev.json` (arm, model, claude version, order index,
error reason, `subtype`, normalized `usage` counters (each a non-negative integer, or
null when missing or not an integer) plus the `usage_raw` object, Agent call counts,
`codex_calls` (Bash calls whose `input.command` is a string containing `codex-task.sh`), `skill_calls` (count of Skill tool calls) and
`skills` (names, when present), and the first prompt-stage route row of the session:
`hook_fired`, `route_source`, `route_model`, `route_agent`, `route_skill`, `mutability`,
`route_latency_ms`, `failure`, plus `tool_route_rows`, the number of the session's route
rows whose stage is not `prompt`, and `prompt_route_rows`, the number whose stage is
`prompt`; both null when the session has no route rows), `context` (prompt tokens per lead turn, input + cache read + cache creation: `lead_turns`, `lead_start`, `lead_peak`, `lead_total` (the sum over all lead turns) and `subagent_peaks`, the largest prompt each sub-agent reached, sorted), `removed_links` and
`cleanup_error` (see Hidden tests). `hook_fired` is true only when a prompt-stage row matches the session;
otherwise it is null (treat null like false).

Token source: `n_input_tokens`, `n_cache_tokens` and `n_output_tokens` come from the final
`result` line's `modelUsage` (per model, whole tree including sub-agents) when it is a
non-empty object and every entry has `inputTokens`, `outputTokens`, `cacheReadInputTokens`
and `cacheCreationInputTokens` as non-negative integers (booleans do not count): input =
inputTokens + cacheCreationInputTokens + cacheReadInputTokens summed over models, cache =
cacheReadInputTokens, output = outputTokens. Otherwise the top-level `usage` is used
unchanged; it counts only the top-level agent loop, so sub-agent work is then missing.
`jev.json` records `usage_source` (`"modelUsage"`, `"usage"` or null without a result),
`model_usage_raw` (the `modelUsage` object as received, or null), `models_used` (its sorted
keys, `[]` if none), `subagent_tokens_missing` (true when the source is `usage` and the
stream has at least one Agent/Task call) and keeps `usage_raw`. `jev.json` also has
`permission_denied` and `permission_denied_async` (count of `system`/`permission_denied` events, and those
inside background agents, `decision_reason_type` `asyncAgent`), and `command` (the command line with the prompt replaced by `<prompt>`) and `init`: from the
first `system` line with subtype `init`, only `model`, `permissionMode`,
`claude_code_version`, `agents`, `skills`, `plugins`, `mcp_servers` (when present) and
`tools_count` (length of `tools` when it is a list); null without such a line. If several
`result` lines appear, the last one is used.

Optional flags passed to every trial only when given: `--max-budget-usd AMOUNT` (finite,
greater than 0, else exit 1; every occurrence is checked and the last one wins; a value
argparse reads as an option, such as `-inf`, needs the `--max-budget-usd=-inf` form and
otherwise fails with argparse's own non-zero exit), `--strict-mcp-config`, `--no-session-persistence`.

Abbreviated options are not supported: option names must be written in full (`--max 10` and `--run 2` are rejected).

The `modelUsage` field names and the `init` key set come from the documentation and are
NOT verified against real output.

`result.json` and `jev.json` are always strict JSON: a non-finite number anywhere
(including `usage_raw`) is written as null.
Token counters (`modelUsage` and `usage`) are valid only as integers from 0 to 10**15; a larger value makes that `modelUsage` invalid (so `usage` is used) or that `usage` counter null.
An integer literal with more than 40 digits (sign not counted) is read as the string `"<integer too large>"`, on every Python version, so its line still counts; it is never a valid counter, and a copied field holding it (`"init.<key>"`, `"model_usage_raw"`, `"usage_raw"`, ...) is dropped and named in `metadata_dropped`.
`metadata_dropped` in `jev.json` lists, sorted, the fields copied from the stream that were replaced by null because they nest deeper than 20 levels, hold an integer too long to print, or fail to check or serialise (for example `"init.agents"`, `"model_usage_raw"`, `"usage_raw"`); normally `[]`. In `result.json`, `n_input_tokens` is null
unless all three input counters are valid, and `cost_usd` is a finite non-negative
number or null.

## Scoring

```
cd <repo>/jev-harness-router && npm run eval:agent -- --arm jev-on=<out>/jev-on --arm jev-off=<out>/jev-off --k <runs>
```

At the end the runner prints one such command per pair of arms that ran: `jev-on` vs
`jev-off`, `jev-on-noboard` vs `jev-off`, `jev-on` vs `jev-on-noboard`, `jev-on-noqa` vs
`jev-off`, and `jev-on` vs `jev-on-noqa` (the baseline is always the second arm). For the
three-metric report across all arms at once (success, wall time, Claude tokens, by task
type and per task), run `npm run eval:agent -- <out>` with the output directory alone. The `cd` target is the absolute path of `jev-harness-router`, derived
from the location of `run.py` (`eval/local/run.py` and `jev-harness-router/` are
siblings under the repo root), and all paths are absolute and shell-quoted, so the
command works from any directory and with spaces. With a single arm it prints
`score with: needs two arms`.

## Assumptions to check in the pilot

The parser relies on these stream-json details of the real `claude`; confirm them on the
first pilot output (`agent/stdout.jsonl`) before trusting a full run:

- The last line with `"type": "result"` carries `subtype`, `is_error`, `num_turns`,
  `duration_ms`, `total_cost_usd`, `session_id` and `usage.input_tokens`,
  `usage.output_tokens`, `usage.cache_creation_input_tokens`,
  `usage.cache_read_input_tokens`. `input_tokens` is assumed to exclude cache tokens, so
  total input = input + cache_creation + cache_read.
- Confirm `usage_source` is `modelUsage` on every trial and compare `init.agents` /
  `init.plugins` across arms.
- Lines with `"type": "assistant"` carry `message.content[]` blocks of type `tool_use`
  named `Agent` or `Task` (with `input.subagent_type`), `Skill` (with `input.skill`) and
  `Bash` (with `input.command`, matched against `codex-task.sh`).
- The stream `session_id` equals the router log's `sessionId` (`jev-router/events.jsonl`),
  otherwise `hook_fired` stays null.
- stdout is split into lines on `\n` only (U+2028 and similar may appear raw inside JSON
  strings). A line with `NaN`/`Infinity` literals counts as non-JSON.
- Error text is looked for in: stderr; stdout lines that are not JSON; JSON lines that
  are a top-level string or array (their string values); and, for JSON object lines
  whose type is neither `assistant` nor `user` (nor a `system` line with subtype `init` or `task_*`), every string value anywhere in the
  object (for example `result`, `error`, `errors[]`, `message`), never numbers and never
  key names. Exception: on a successful `result` line (`subtype` `"success"` and
  `is_error` not true) the agent's own `result` summary text is not scanned; any other
  result line is scanned fully. So `{"type":"system","message":"Rate limit exceeded"}` is errored,
  `{"type":"system","subtype":"api_retry","retry_after_ms":429}` is not.
- `JEV_DISABLED` and `JEV_CODEX_DISABLED` exported in the parent shell are removed from
  every child; only the arm's own variables are set (a stderr line says when they were
  present and ignored).

## Known limits

- Symlinked task directories and a `TMPDIR` pointing into the task tree are developer mistakes not caught beyond the checks listed above.
- A relative workspace link of the form `../workspace/x` resolves outside the temporary workspace and is removed before the hidden tests.
- Task ids near the 255-byte file-name limit can make the trial directory name too long.
- A timeout too large for the platform's poll range is not rejected up front.
- JSON nested deeply enough to hit Python's recursion limit in the stream or a resume file is treated as non-JSON (a resume file is rerun); values that parse are scanned iteratively and bounded before they are written to `jev.json` (see `metadata_dropped`).
- NBSP-prefixed or invalid-UTF-8 stream lines are not treated specially: surrounding Unicode whitespace (NBSP included) is stripped before parsing, and invalid bytes are replaced with U+FFFD in the parsed text (the raw bytes stay in `agent/stdout.jsonl`).
- The example task's apostrophe rule is a property of the example, not checked by the runner.

## Pilot stop rules

Stop and fix before a full run if, in the pilot:

- more than 10% of `jev-on` trials have `route_source` other than `jev` or `cache`, or `hook_fired` false/null;
- any coding trial has `mutability` `READ_ONLY`;
- more than 5% of trials are errored.

## Tests

`python3 -m unittest eval/local/test_local.py -v` (from the repo root). Uses a fake
`claude` script; the real binary is never invoked.

## Execution metrics from existing logs

`exec_metrics.py` reads finished runs and makes no model calls:

```bash
python3 eval/local/exec_metrics.py <out_dir> [<out_dir> ...] [--json]
```

Per trial it reports reward, wall seconds, cost, Agent calls by subagent type, the most Agent
calls dispatched in one assistant message (the parallel-dispatch signal), Workflow and Skill calls,
and cost per model. The model of each subagent type comes from the stream (`parent_tool_use_id`
and `message.model`). The per-arm aggregate pools same-named arms across the given directories,
so pass one directory at a time to compare conditions.
