# Running the JEV arms under Harbor

Two arms of the Claude Code agent:

| arm | what runs |
|---|---|
| `jev-off` | Plain Claude Code. Differs only by `JEV_DISABLED=1` in the agent environment (and no hooks, agents or rule are installed). |
| `jev-on` | Claude Code plus this repo's hooks, the three `jev-*` agent definitions and `rules/superpowers.md`, installed inside the task container, with `JEV_DISABLED=0` and `JEV_CODEX_DISABLED=1`. |

## What this evaluation measures

`jev-on` measures JEV's routing, hooks, agent definitions and rule file WITHOUT the Codex gate.
The benchmark container has no Codex CLI and no OpenAI login, so the Codex QA gate cannot run there.
`jev-on` therefore sets `JEV_CODEX_DISABLED=1`, which in the router:

- drops the `QA GATE: ... codex-task.sh verify` lines from the prompt hook's policy
  (`jev-harness-router/bin/claude-hook.ts:84`);
- keeps Codex out of the routing candidates, so no prompt is routed to Codex
  (`jev-harness-router/src/claude-routing.ts:44`);
- makes `bin/codex-task.sh` exit early if it is called anyway (`codex-task.sh:68`).

Unit tests fail if any of those three guards disappears from the router source (the two TypeScript
conditions and the `JEV_CODEX_DISABLED` early exit in `codex-task.sh`, whose own `if ... fi` block must
exit non-zero and come before the `command -v codex` check). `jev-off` is unchanged.

Known confound: the staged rule file is kept exactly as `install.sh` installs it (only
`{{CODEX_TASK}}` is rendered, as `install.sh` does). Its "Verification gate" section still tells the
lead to run Codex QA and to treat the work as done only on `VERDICT: PASS`. It is not stripped,
because changing the rule would change what is being evaluated; but the lead in `jev-on` may try to
run Codex, fail, and report that QA could not run. Read the pilot transcripts for this.

The hook command (including `JEV_PROVIDER=none`) is the one the current `install.sh` generates,
the source of truth for a fresh install. An existing installation may have been made by an older
installer with a different `JEV_PROVIDER` value, so a container result describes a fresh install.

Both arms start from the same clean container config, so `jev-off` vs `jev-on` isolates JEV's hooks,
agents and rule; the user's own plugins and skills are in neither.

## Dataset

Terminal-Bench 2.1 (`-d terminal-bench/terminal-bench-2-1`, 89 CPU-only tasks). A first comparison
uses a subset where solo agents often fail; see `tasks-tb21.txt`.

## Status: untested

Smoke-tested on 2026-12-20 (db-wal-recovery, both arms). Harbor installs with `pip install --user uv && uv tool install --python 3.12 harbor`;
`eval.harbor.jev_agent` imports under that Harbor (checked 2026-12-20). Running needs Docker reachable
from WSL and a `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) or `ANTHROPIC_API_KEY`.

- `jev_arm.py` (pure builders) is unit-tested: `python3 -m unittest eval/harbor/test_jev_arm.py -v`.
  The tests parse `install.sh` (the `scripts = [...]` list and the expression that builds each hook
  command) and require the hooks and commands here to be identical. With `ast` (not executed) they also
  require the registration loop body to be exactly the expected statements (the compared `command`, the
  `group` literal whose entry stores that `command` unchanged and whose other fields (`type`, `timeout`)
  equal `hook_settings()`, the `matcher` assignment, the `append` and the `print`), so any added, removed or
  changed statement fails; code after that loop which could rewrite the settings before they are saved is
  not covered. They also run `bash -n` on every shell block
  in this README.
- `jev_agent.py` was only byte-compiled. Harbor: written against the main branch at commit `956fcb575dcc0cc21810c18445f68f38a4efb22a` (pyproject version 0.28.0); not verified against the published 0.28.0 package.
  The commands below pin `harbor==0.28.0`, the closest published version;
  if it differs from that commit, the pilot will show it. Expect to fix things after the first run.
- Whether Claude Code actually loads agents and rules from `$CLAUDE_CONFIG_DIR/agents` and
  `$CLAUDE_CONFIG_DIR/rules`, and whether `--settings` hooks fire, was not checked. The pilot must
  confirm it (see "Pilot checks").

## Files

- `jev_arm.py`: `hook_command`, `hook_settings`, `arm_env`, `final_env`, `merge_settings`,
  `upload_manifest`, `setup_commands`.
- `jev_agent.py`: `JevClaudeCode(ClaudeCode)`, constructor kwarg `arm` (`jev-on` default, `jev-off`).
- `test_jev_arm.py`: unittest.

## Prerequisites

- Docker running (Harbor's default environment is Docker: `cli/jobs.py:983-989`).
- `uv` and Python >= 3.12 (`pyproject.toml:9`) for Harbor (install command below).
- Host Node >= 22 and `npm ci` run once in `jev-harness-router` (the scorer, `npm run eval:agent`, runs there with `tsx`).
- Claude credentials as Harbor reads them: `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN`
  (`agents/installed/claude_code.py:211,221,2348-2370`; `CLAUDE_FORCE_OAUTH=1` makes it use the OAuth token).
- For `jev-on` only: a non-empty `INFERENCE_API_KEY` (required, see `.env.example`; `jev_arm.REQUIRED_ENV`),
  optionally `TYPESAFE_DEFAULT_MODEL`, in the host environment or through `--ae`. A non-empty `--ae` value wins over the host's;
  an empty `--ae` value is ignored. `final_env` fails before any container starts if no non-empty key is found.
- Optional `JEV_APT_MIRROR` (e.g. `http://mirror.kakao.com`) in the harbor process environment: both arms move
  Debian's main archive to that mirror before Claude Code's apt install, and fall back to the original sources if
  `apt-get update --error-on=any` fails. Parallel trials failed on deb.debian.org fetches without it (2026-12-20).
- `--ae` cannot change the arm: `--ae JEV_DISABLED=...` or `--ae JEV_CODEX_DISABLED=...` with a value other than
  the arm's is rejected (`jev_arm.final_env`).
- The Claude config directory is fixed by the wrapper: `--ae CLAUDE_CONFIG_DIR=...` is rejected for both arms, whatever
  the value (`jev_arm.WRAPPER_OWNED_ENV`). Harbor's Claude Code runner sets it to `<environment_logs_dir>/sessions`
  and `JevClaudeCode.run()` copies the agents and rule there; an `--ae` value would take precedence and point Claude
  Code elsewhere. `JEV_PROVIDER` and `MOCK` need no such check: the hook command assigns them inline.

```bash
# Harbor, pinned, and the scorer's dependencies.
uv tool install harbor==0.28.0
node -p 'process.versions.node'   # must print 22 or later
(cd jev-harness-router && npm ci)
```

Put secrets in an env file rather than the command line (Harbor also has `--env-file`, `cli/jobs.py:1170`).

## How the module path is resolved

`-a module.path:ClassName` goes to `importlib.import_module(module_path)` (`utils/import_path.py:8-27`;
`--agent` accepts it: `cli/jobs.py:731-745`). Harbor does not touch `sys.path` for this (the only
`sys.path` edits are in `lint/rules.py:111-118` and `langgraph_runner.py:122`), and a console-script `harbor` does not
put the cwd on `sys.path`. So run from the repository root with `PYTHONPATH=.`; the directories
`eval/` and `eval/harbor/` are namespace packages (no `__init__.py`), so the path is `eval.harbor.jev_agent:JevClaudeCode`.
`jev_agent.py` imports its sibling with a relative import, so it must be loaded under that name.

## Pilot (3 tasks, 1 sample, both arms)

Set `MODEL` to one pinned model id and use the same for both arms; set `ENV_FILE` to a file holding
`ANTHROPIC_API_KEY` and `INFERENCE_API_KEY`.

```bash
cd /home/pengejeen/jev-claude
MODEL=anthropic/claude-sonnet-5-5
ENV_FILE=$HOME/.config/jev-eval.env
JOBS=$PWD/eval/harbor/jobs
set -a; . "$ENV_FILE"; set +a
export PYTHONPATH=.

harbor run -d terminal-bench@2.0 -l 3 -k 1 -n 1 -m "$MODEL" -o "$JOBS" --job-name pilot-jev-off \
  -a eval.harbor.jev_agent:JevClaudeCode --ak arm=jev-off

harbor run -d terminal-bench@2.0 -l 3 -k 1 -n 1 -m "$MODEL" -o "$JOBS" --job-name pilot-jev-on \
  -a eval.harbor.jev_agent:JevClaudeCode --ak arm=jev-on

# Score the pilot. The scorer's default k is 3; the pilot has 1 sample per task.
(cd jev-harness-router && npm run eval:agent -- --arm jev-on="$JOBS/pilot-jev-on" --arm jev-off="$JOBS/pilot-jev-off" --k 1)
```

Flags (all confirmed in `cli/jobs.py`): `-d/--dataset` 1313, `-p/--path` 1265, `-i/--include-task-name`
(glob, repeatable) 1363, `-l/--n-tasks` 1383, `-k/--n-samples` 596, `-n/--n-concurrent` 677,
`-o/--jobs-dir` 584, `--job-name` 575, `-a/--agent` 731, `-m/--model` 757, `--ak/--agent-kwarg` 805,
`--ae/--agent-env` 855, `--env-file` 1170, `-e/--env` 983. The dataset form `terminal-bench@2.0` is from the Harbor README (lines 30-46).
`-l 3` takes the first three tasks after filters; for a fixed set use `-i` with a task-name glob instead, with the same globs for both arms.

Use the same tasks, model and `-k` for both arms. `arm` is passed through `--ak` as the string `jev-on` / `jev-off`.

### Pilot checks (read before scaling up)

For one `jev-on` trial, in `$JOBS/pilot-jev-on/<trial>/agent/`:
1. Setup did not fail (Node >= 22 first on PATH right after the Node install step and again after `npm ci --include=dev`,
   `npm ci` ok, `tsx` exists). A failure here shows as a trial error.
2. The session log (`claude-code.txt`, the stream-json) shows hook activity and the `jev-*` agents in the
   init event's agent list. If `jev-*` agents are missing, the `$CLAUDE_CONFIG_DIR/agents` assumption is wrong.
3. Success signal for routing: at least one `jev-on` trial has an injected `[JEV ORCHESTRATION POLICY]` block with
   `Source: jev`, the only value that proves the API classifier answered and its route was used. "Not `fallback`" is
   not enough: `cache` makes no new API request, and `shortcut` is emitted both without any API request (a bare
   continuation, a prompt that only turns QA off) and for a prompt judged prohibited, after the classifier was called
   (whether it answered or failed); see "When the prompt hook routes, and what `Source:` means" below. Count each value
   across the trials, and check that no block contains a `QA GATE` line.
4. Per-prompt latency and hook timeouts (12 s each) are acceptable.
5. `jev-off` has `JEV_DISABLED=1` (hooks would exit 0 immediately; no hooks are registered for it anyway).

### When the prompt hook routes, and what `Source:` means

From `jev-harness-router/bin/claude-hook.ts` and `src/router.ts`. The prompt hook returns without routing and without
injecting any block (`if (!prompt || prompt.startsWith("/") || isHarnessPrompt(prompt)) return;`) for:

- an empty prompt (after trimming);
- a prompt that starts with `/` (a slash command);
- a prompt the harness, not the user, submitted (`isHarnessPrompt`, `src/claude-intent.ts`): a subagent hand-back, a
  message from another Claude session, a `[SYSTEM NOTIFICATION - NOT USER INPUT]` notice, or text made only of harness
  tags such as `<task-notification>`.

Every other prompt gets the block, whose `Source:` line is the router's decision source (`DecisionSource`, `src/types.ts`):

- `Source: jev`: the API classifier (`api.inference.sh`, `JEV_PROVIDER=inference`) answered within the deadline and
  did not judge the prompt prohibited. This is the routing being evaluated.
- `Source: cache`: an identical turn was already routed by the same router instance; no new API request. Each hook run
  is a new process with a new router, so this should be rare or absent in the prompt hook.
- `Source: shortcut`: the fixed read-only (or, for a QA toggle, empty) shortcut route, not a classifier route. Emitted
  in two ways. Without an API request: a bare continuation such as "continue" (`src/router.ts:107-110`, `isShortcut`)
  or a prompt that only turns QA off. After the classifier was called: when the prompt is judged prohibited, either
  by the classifier's own ban answer or, when the classifier failed or left the ban question out, by the hard-ban
  regex (`hardBan`); the classifier's or the failed attempt's route is then replaced by the read-only shortcut route
  (`src/claude-routing.ts`, `ownBan` / `route = { ...shortcut, ... }`).
- `Source: fallback`: the classifier failed, timed out (deadline `HARNESS_ROUTER_DEADLINE_MS`, default 7000 ms) or was
  unreachable and no hard ban applied; a keyword heuristic chose the route and the block carries SELF-ROUTING
  instructions.

## Main run (30 tasks, 3 samples per task)

```bash
cd /home/pengejeen/jev-claude
MODEL=anthropic/claude-sonnet-5-5
JOBS=$PWD/eval/harbor/jobs
export PYTHONPATH=.
harbor run -d terminal-bench@2.0 -l 30 -k 3 -n 4 -m "$MODEL" -o "$JOBS" --job-name main-jev-off \
  -a eval.harbor.jev_agent:JevClaudeCode --ak arm=jev-off
harbor run -d terminal-bench@2.0 -l 30 -k 3 -n 4 -m "$MODEL" -o "$JOBS" --job-name main-jev-on \
  -a eval.harbor.jev_agent:JevClaudeCode --ak arm=jev-on
```

## MergeReady-Bench form

For a local task or dataset directory use `-p` instead of `-d`:

```bash
cd /home/pengejeen/jev-claude
MODEL=anthropic/claude-sonnet-5-5
JOBS=$PWD/eval/harbor/jobs
TASK_DIR=$PWD/eval/mergeready/tasks
export PYTHONPATH=.
for ARM in jev-off jev-on; do
  harbor run -e docker -p "$TASK_DIR" -k 3 -n 4 -m "$MODEL" -o "$JOBS" --job-name "mrb-$ARM" \
    -a eval.harbor.jev_agent:JevClaudeCode --ak "arm=$ARM"
done
```

(`TASK_DIR` is an example path; point it at the task or dataset directory you run.)

## Scoring

```bash
cd /home/pengejeen/jev-claude
JOBS=$PWD/eval/harbor/jobs
cd jev-harness-router
npm run eval:agent -- --arm jev-on="$JOBS/main-jev-on" --arm jev-off="$JOBS/main-jev-off" --k 3
```

(`bin/eval-agent.ts` takes exactly two `--arm <name>=<jobDir>[,<jobDir>...]` options and `--k`, default 3,
`src/eval-harbor.ts:179,193`.)

## What `jev-on` does in the container

1. `install()` (after `ClaudeCode.install()`, which returns early if Claude is already at the requested version,
   `claude_code.py:712-717`): uploads the files from `upload_manifest` (router `package*.json`, `tsconfig*.json`, `src/`, `bin/`
   to `/opt/jev-harness-router`, skipping any file or directory named exactly `node_modules`, `test`, `fixtures` or `docs` at any depth, and
   `.env*`, `*.bak`, `*.before-*` files; agents and rule to a staging dir `/opt/jev-claude-config`) with
   `environment.upload_file` (`environments/base.py:1192`), then runs `setup_commands` as root
   (`exec_as_root`, `agents/installed/base.py:1104`): install Node 22 from NodeSource when `node` is older (Debian/Ubuntu image, root, apt-get and network assumed),
   check that the `node` first on PATH is >= 22 (before `npm ci` runs on it),
   `npm ci --include=dev` (always with dev dependencies, wherever `tsx` is listed: every hook runs through `tsx`, and plain
   `npm ci` omits dev dependencies when `NODE_ENV=production`), check node >= 22 again, check `node_modules/.bin/tsx`, render `{{CODEX_TASK}}` in the rule (as `install.sh` does), `chmod a+rX`.
2. The constructor merges `hook_settings` into the `config` you pass (`merge_settings`: your hook groups for an event are kept
   and JEV's are appended; `config` is the ClaudeCode settings mechanism: `base.py:656-700`, `claude_code.py:637-670`).
   `run()` uploads it to `/tmp/claude-code-settings/settings.json` and starts claude with `--settings` on it (`claude_code.py:2517-2520`).
3. `run()` sets `CLAUDE_CONFIG_DIR=<environment_logs_dir>/sessions` (`claude_code.py:2488`), which does not exist at install time and
   replaces `~/.claude`. So `JevClaudeCode.run()` first copies the staged agents and rule into `$CLAUDE_CONFIG_DIR/agents` and `/rules`, the same way `run()` itself copies `~/.claude/skills` (`claude_code.py:2490-2497`).
4. `final_env` variables go in as `extra_env`. `--ae` reaches the agent as the keyword `extra_env` (`cli/jobs.py:1874`,
   `agents/factory.py:318-335`), and Harbor applies `extra_env` as a scoped exec-env overlay during setup and run
   (`trial/trial.py:1929,733`) that takes precedence over the per-exec env (`environments/base.py:649-665`), so the hooks see the arm's values.

## Known risks

- **Network from inside the container.** The prompt hook calls the classification API at `https://api.inference.sh/apps/run`
  (`src/inference.ts:84`, key `INFERENCE_API_KEY`) for each prompt it routes through the classifier (not for skipped
  prompts, bare continuations or prompts that only turn QA off; see "When the prompt hook routes"), with an 8 s request timeout (`src/inference.ts:81`).
  Harbor's default network mode is public (`models/task/config.py:73,253-255`), but a task or run can use an allowlist
  (`NetworkMode.ALLOWLIST`, `config.py:40-45`); then allow the host with `--allow-agent-host api.inference.sh` (`cli/jobs.py:823`).
  Setup also needs `registry.npmjs.org` and, when Node is installed, `deb.nodesource.com` and the distro mirrors; whether an
  allowlist applies during agent setup was not checked.
- **Failed routing is not plain Claude Code.** When the classifier is unreachable or fails, the prompt hook still injects the
  `[JEV ORCHESTRATION POLICY]` block. Usually it carries `Source: fallback`, a keyword-fallback route, and SELF-ROUTING
  instructions: the lead is told to classify the task itself and dispatch exploration to `jev-explorer`, implementation to
  `jev-builder` and review to `jev-architect`, and to look for matching skills (`bin/claude-hook.ts:42,58-66`). But if the prompt
  matches the hard ban (`hardBan`, `src/claude-routing.ts`), the failed result is replaced by the read-only `shortcut` route
  and the block carries `Source: shortcut` without SELF-ROUTING instructions. So a `jev-on` run without a working classifier
  measures JEV's fallback and hard-ban policy plus the routing delay, not JEV's routing. Only when the hook process itself
  fails or exceeds its 12 s timeout does Claude Code continue without the injected policy. Count `Source: fallback` and
  `Source: shortcut` in the logs.
- **Secrets enter the container.** `INFERENCE_API_KEY` is in the agent environment, so the model and any task code can read it.
  Use a key with a spend cap and rotate it afterwards. Harbor redacts sensitive keys in its debug logging (`base.py:1076-1081`) but the key still lives in the container.
- **Latency.** Every prompt starts `tsx` (Node + TypeScript transpile), and every routed prompt that reaches the classifier adds a
  network round trip; Agent/Skill tool calls trigger more hooks.
  The arms differ in wall time, which matters for tasks with timeouts.
- **Node may be missing or old** in task images. The setup installs Node 22 from NodeSource, which needs apt, root, network and a Debian/Ubuntu base; Alpine or non-root images will fail.
  If an older `node` comes earlier on PATH than the installed one, the setup fails rather than running the hooks on it.
  Installing NodeSource `nodejs` can replace the distro `npm` package that `ClaudeCode.install()` installed (`claude_code.py:721-723`).
  The root PATH used by the setup check and the agent user's PATH used by the hooks may differ; the pilot must show the hooks start.
- **Codex QA gate disabled; rule still mentions it.** See "What this evaluation measures".
- **Per-trial setup cost.** Each trial uploads about 60 files one by one and runs a full `npm ci --include=dev` (including `@anthropic-ai/claude-agent-sdk`, vitest, typescript). Expect minutes per container.
  A prebuilt image with the router baked in would be faster but was not built.
- **Everything in `jev_agent.py` is untested**, including: the config-dir agent/rule locations, `--settings` hook merge, and that `environment.upload_file` creates nothing it needs (parent directories are created with `mkdir -p` first).
- The hooks write telemetry/state under the Claude config dir or the router dir; the router dir is root-owned and may not be writable for the agent user. Check the pilot logs for permission errors.
