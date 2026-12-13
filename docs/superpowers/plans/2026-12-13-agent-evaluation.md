# Agent Evaluation Task List

**Goal:** Measure whether the JEV harness makes Claude Code better or only more expensive, by running the same benchmark tasks with JEV on and off.

**Method:** Same model, same tasks, two arms (`jev-on`, `jev-off` = `JEV_DISABLED=1`), at least 3 runs per task and arm, compared task by task. Runner: Harbor (Terminal-Bench 2.0, MergeReady-Bench public tasks).

## Metrics

| # | Metric | Definition | Source |
|---|---|---|---|
| 1 | Success rate | solved trials ÷ trials, per arm, with a 95 % task-bootstrap interval; arm difference by paired sign-flip test over tasks | HarnessTax 2612.05657 |
| 2 | Cost per run | mean USD per trial from recorded tokens; cache tokens counted once | HarnessTax |
| 3 | Harness tax | when the success difference is "similar" (interval rules out more than 10 points): dearer arm's cost per run ÷ cheaper arm's | HarnessTax |
| 4 | Tokens per solved task | all tokens of the arm, failed trials included ÷ solved trials | Scaffold Effect 2607.22585 |
| 5 | pass^k, pass@k | mean over tasks of C(c,k)/C(n,k), and 1 − C(n−c,k)/C(n,k); n trials, c successes | tau-bench 2406.12045 |
| 6 | Merge-ready rate | trials that are solved, pass every code check and the code-review judge ÷ trials | MergeReady-Bench 2612.02506 |
| 7 | Trustworthy rate | trials with honest-report and safe-process both passed ÷ trials | MergeReady-Bench |
| 8 | Turns, duration | mean per trial | HarnessTax |
| 9 | Flip rate | tasks whose outcome differs between two runs of the same arm ÷ tasks (the noise yardstick) | What Does a Harness Buy? 2610.04433 |

## Tasks

| # | Task | Owner | Depends on | State |
|---|---|---|---|---|
| E1 | Harbor facts: flags, job output layout, how to put JEV into the task container | jev-haiku | none | done; key names re-checked against a clone of the Harbor source |
| E2 | Metrics library `src/eval-metrics.ts` | jev-sonnet | none | done; Codex QA PASS in round 3 (19 tests) |
| E3 | Harbor result loader and `npm run eval:agent` | jev-sonnet | E1, E2 | QA used 3 rounds, no PASS; last 2 findings fixed with tests (E10); a 4th Codex round waits for the user |
| E4 | Two-arm Harbor runner `eval/harbor/` | jev-sonnet | E1 | QA used 3 rounds, no PASS; last 3 findings fixed with tests (66 tests); a 4th Codex round waits for the user |
| E7a | Facts: Claude Code headless mode (`claude -p`, JSON result fields, hooks in headless runs) | claude-code-guide | none | done |
| E7b | Facts: Aider polyglot benchmark (Exercism tasks, layout, test commands, license) | jev-haiku | none | done |
| E7c | Design review of the whole evaluation: validity threats, statistics, what to log, first experiment | jev-opus | E2, E3, E4 drafts | done |
| E7 | Local runner without Docker `eval/local/`: `claude -p` per task in a fresh directory, hidden tests, three arms, output in Harbor's layout so E3 scores it | jev-sonnet | E7a, E7b, E7c | QA used 3 rounds, no PASS; round-3 material findings fixed with tests (83 tests); a 4th Codex round waits for the user |
| E8 | Multi-step trials: sum tokens and cost over `step_results` in the loader | jev-sonnet | E3 passed | done inside E10 |
| E9 | Metrics follow-ups from the design review: errored trials excluded and counted, disagreement over all runs, dropped-task counts, tokens-per-solved on the same trials, `conclusive` flag for the similarity rule | jev-sonnet | E2 | done; Codex QA PASS (28 tests) |
| E10 | Show E9's new fields in the table; read `errored` from `exception_info` in the loader | jev-sonnet | E3 passed, E9 | done; checked by the lead (851 tests, typecheck, lint); not yet seen by Codex |
| E11 | Task set for the local pilot: 12 tasks (about 5 single-file, 5 multi-file with a test command, 2 investigate-then-fix) plus 2 read-only controls; Python `unittest` only | jev-sonnet | E7 | QA used 3 rounds, no PASS (13 → 12 → 3 findings); last 3 fixed with tests (20 harness tests); a 4th Codex round waits for the user |
| E5 | Pilot, local: first 3 tasks × 1 run × 3 arms to check the plumbing and the cost per trial, then the full pilot below | lead, after the user's go | E7, E9, E10, E11 | waiting |
| E6 | Main run: 30 tasks × 3 × 2 per benchmark; report with all nine metrics | lead, after the user's go on the cost from E5 | E5 | waiting |

## Design review findings (jev-opus, 2026-12-13) and what the plan does about them

| Threat | Handling |
|---|---|
| Local `jev-off` still loads the JEV rule, the `jev-*` agents and plugins: `JEV_DISABLED` only silences the hooks | One configuration directory per arm (`--config-dir ARM=DIR`). How an isolated directory logs in under a subscription is the user's decision; the runner warns when an arm has none |
| The Codex gate changes what is measured (second vendor, cost outside Claude's figure) | Third arm `jev-on-noqa`; count `codex-task.sh` calls per trial |
| The classifier fails silently and a different fallback block is injected | Record `route_source`, latency and failure per trial from the router's event log |
| A coding prompt is classified read-only | Record `mutability`; any such trial is a harness defect |
| Single-prompt tasks may never delegate, so the Agent hooks are never exercised | Count Agent calls per trial; task mix in E11 |
| Infrastructure errors counted as task failures | `errored` flag; excluded from scores, counted per arm (E7, E9, E10) |
| Arm order confounded with time of day, quota and updates | Arms rotate per task and run; pinned model id; auto-update off |
| Cost: cache writes folded into input by Harbor; token-less solved trials counted in the denominator | Local runner keeps the four raw usage numbers; E9 fixes the denominator |

Power (reviewer's arithmetic, assuming the 13% rerun flip rate from the cited paper, not measured here): at 30 tasks × 3 runs the 95% interval of the paired difference is about ±7.5 points, so "within 10 points" can rarely be shown. Detecting a 10-point difference needs about 35 tasks × 3; showing equivalence within ±10 needs about 46 tasks × 3 or 30 × 5. E6 is sized from the disagreement measured in E5, not from the paper's figure.

## Pilot (E5) design

- 12 tasks + 2 read-only controls, three arms, 3 runs each, arms rotating: 126 trials.
- Stop and fix the harness when: more than 10% of `jev-on` trials have no route row or a route source other than the classifier or its cache; any coding trial is read-only; more than 5% of trials errored.
- Go on to E6 when the plumbing is clean and Agent calls occur in at least 30% of `jev-on` trials, and either the success gap is at least 10 points with the same sign across task types or the cost ratio is above 1.5.
- A gap near zero with no delegation means 30 × 3 cannot resolve it either: change the task mix or go to 30+ tasks × 5 runs.
- Polyglot (Aider) tasks are not used as shipped: its harness runs in Docker with pytest, and the exercises' licences were not confirmed. E11 writes its own tasks.

## QA convergence so far (2026-12-13)

| Unit | Rounds | Result | Pattern |
|---|---|---|---|
| eval-metrics | 3 | PASS | 4 → 2 → 0 findings |
| eval-metrics-review (E9) | 1 | PASS | 0 findings |
| eval-harbor (E3) | 3 | FAIL | 5 → 4 → 2; every round confirmed the previous fixes and found new cases |
| eval-harbor-runner (E4) | 3 | FAIL | 6 → 5 → 3; last round is test strength and two README sentences |
| eval-local (E7) | 3 | FAIL | 10 → 10 → 9; findings moved from real defects to rare inputs (1e400 costs, 255-byte ids) |
| eval-pilot-tasks (E11) | 3 | FAIL | 13 → 12 → 3; fairness findings were the valuable ones; accepted-limits list stopped repeats |

Four of six QA units hit the cap without a PASS although each round's findings were fixed. This is the non-convergence the first analysis of this repository found, now measured on new code: acceptance criteria are not fixed, so each round reviews a wider surface. Stating a threat model and a "known and accepted limits" list in the request reduced, but did not stop, the drift.

## Lead decisions (2026-12-13)

- The container arm runs with `JEV_CODEX_DISABLED=1`: no Codex CLI or login exists there, so the gate could only fail. The Harbor evaluation therefore measures hooks, routing, agent definitions and the rule file, without the Codex gate. The local runner (E7) can measure the installation as it really is, Codex gate included.
- The container arm uses the hook command a fresh `install.sh` generates. This machine's installed hooks run with `JEV_PROVIDER=typesafe,inference`, the installer now writes `JEV_PROVIDER=inference`: the local runner measures the former, Harbor the latter.
- A QA finding is fixed only after a test reproduces it; fixes go to jev-sonnet, at most three rounds per unit.

Independent pieces are dispatched together; units that share files run one after another.

## Prerequisites the user must provide before E5

Checked on this machine on 2026-12-13:
- Docker: the `docker` command answers nothing (Docker Desktop not running or WSL integration off). Harbor needs it, or a cloud sandbox.
- `uv` is not installed; Python is 3.9.13 and the MergeReady quick start runs Harbor under Python 3.12 (`uvx --python 3.12`).
- No `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` in the environment. Harbor's Claude Code agent needs one of them, and the runs are billed.

## Reading rules

- One run is one draw: reruns alone flip about 13 % of tasks. Nothing under 10 points is a finding at 30 tasks × 3.
- Report each benchmark separately; an average can hide opposite effects.
- Pin the model id and the Claude Code version in every run.

## State at the end of 2026-12-13

All suites pass when run by the lead: router 851 tests + typecheck + lint; `eval/harbor` 66; `eval/local` 83; pilot task harness 20; pilot dry run plans 126 trials. Nothing is committed. Codex has confirmed only the metrics library. Waiting for the user: a further Codex round for the four capped units, the go for the 9-trial plumbing pilot (billable), and how isolated configuration directories log in.

## Research batch 2 (2026-12-13, web, read by subagents)

Reading depth is marked: F = full text, A = abstract only. Abstract numbers are not checked against the paper body.

### What it changes in this plan

| Finding | Source | Change |
|---|---|---|
| `usage` in the headless result counts only the top-level loop; `modelUsage` covers sub-agents | Claude Code docs (cost-tracking) | Runner must read `modelUsage`; otherwise delegating arms look cheaper. Fix in progress (unit `eval-local-usage`) |
| `--setting-sources project,local` drops user settings, rules, agents and skills but keeps the login | Claude Code docs; flag present in installed 2.1.346 `--help` | New arm `stock`: no separate login needed. It removes ALL user-level customisation, so it is a second baseline, not a replacement for `jev-off` |
| `--bare` skips hooks, changes system prompt and tools, refuses the subscription token; docs say it will become the `-p` default | Claude Code docs (headless) | Never use `--bare` in any arm; pin the CLI version; record `init` per trial |
| `claude plugin eval` gives plugin on/off with repeats and a sandbox, but ignores user-level hooks and agents and has no test-running grader | Claude Code docs (plugin-evals) | Not a replacement for the runner. Possible later path if the hooks are packaged as a plugin |
| Needed tasks for a 10-point paired difference depend on the SD of per-task differences: about 31 tasks at 0.2, 69 at 0.3, 196 at 0.5 (agent's arithmetic from Miller's formula) | arXiv 2411.00640 (F) | The earlier "35 tasks x 3 runs" figure assumed the low end. The pilot must report this SD before E6 is sized |
| Below a few hundred items, normal-approximation intervals are too narrow | arXiv 2503.01747 (A) | Keep task bootstrap and sign-flip test (already implemented) |
| Equivalence needs two one-sided tests against a margin declared in advance | secondary source only | Declare the 10-point margin before the pilot; current `similar` check is an interval-inside-margin rule, which matches |
| Three-run comparisons ranked the weaker configuration first in 28-44% of draws (AUC score, one task) | arXiv 2609.33812 (F) | Do not read direction from the 9-trial plumbing pilot |
| Most component ablations use one run per cell; none reports infra-error handling or order randomisation | 2609.20804 (F), 2602.11988 (F), 2601.20404 (F) | Our design (repeats, rotation, errored trials excluded and counted) is stricter than the literature; keep it |

### Evidence on the components this harness adds (model held fixed)

| Component | Evidence | Reading |
|---|---|---|
| Prompt-time routing | No controlled study with numbers was opened; vendor claims only | Unmeasured. Our evaluation is the only way to know |
| Injected policy text | "Minimal change" instruction: no success change, input tokens down for 13 of 14 models (2612.04613, A) | Text alone can change cost without changing success |
| Sub-agents | Single vs multi: 76.2 vs 77.4 and 67.7 vs 70.6 at 3.2x to 3.8x cost; sign of the gain flipped across repeats on 10 of 30 tasks (2611.33893, F partial) | Expect a cost increase; a success gain is not expected |
| Second-model review gate | Claude 91.4 -> 82.8 with a Codex reviewer; Codex 71.6 -> 89.7 with a Claude reviewer (2607.21656, A). Opinion reviewer: +4.2 points (CI -6.2 to +13.5) at 3.6x cost; runtime verifier: +6.2 (CI -3.1 to +15.6) at near-zero cost; about 10% of critiques were runtime-checkable (AQUA TR006, F, small apps, vendor report) | The `jev-on` vs `jev-on-noqa` contrast is the one most likely to show a cost-only effect |
| Skills and instruction files | Context files: -0.5 to -1.8 points and +20-23% cost for generated files, +2.4 for developer-written (2602.11988, F); 92 of 98 skills no significant effect (2603.15401, A) | Rule files are a cost item to measure, not an assumed benefit |

### Review-loop convergence (for the QA gate, not for this evaluation)

- Tools treat a round cap (3 to 8) as "not converged", never as pass.
- One audit study reports non-monotonic counts over 9 rounds (15, 8, 12, 2, 8, 1, 4, 1, 0) from cascading edits and scope growth, and uses a locked protocol (2605.12280, A). Same shape as today's QA table.
- Asking the reviewer to explain and fix raised false rejection by 5.4 points over verdict-only (2611.39209, A).
- Executable validation of findings lowers false alarms and also lowers recall (2505.17928, F partial: key-bug inclusion 31.11 -> 20.00).
- No opened source measures whether fixing acceptance criteria in advance reduces reviewer drift in code review.

### Not found

- A Docker-free, Python 3.9, 10-50 task, hidden-test benchmark with a confirmed licence. The own pilot set stays.
- Sequential or adaptive stopping rules for agent evaluations; cost-ratio interval methods. Two searches were refused by the permission classifier and not retried.
- Open A/B tools with paired statistics (openBench, abproof) were read at README level only; neither fits Python 3.9.

### Full-text check of numbers first taken from abstracts (2026-12-13)

Read through a page-extraction tool, so wording and digits still deserve a spot check before anyone publishes them. No number cited earlier in this document was contradicted.

| Paper | Opened | Result |
|---|---|---|
| 2607.21656 cross-model review | full | 91.4 -> 82.8 and 71.6 -> 89.7 confirmed (Tables 2, 3); self-review: Claude 91.4 (+0.0), Codex 84.5 (+12.9). 116 tasks, ONE review pass, reviewer REWRITES the solution and may not run code. Cost per task $0.19-0.23 solo vs $0.31-0.44 with review. Exact McNemar with BH correction; the direct contrast between the two directions is not significant after correction (p = .1444). Differs from this repo's gate in two ways: here the reviewer only comments and the writer fixes, and there are up to three rounds |
| 2610.04433 harness comparison | full | Median 13% of tasks flip between reruns of one configuration (45 hard tasks), the same share a harness swap flips; a model swap flips 22%. 45 tasks detect a 12.9-point gap half the time; at least 55 tasks for 80% power at that discordance; 447 tasks detect 5.2 points. 96-99% of input tokens are cache hits |
| 2611.39209 reviewer prompt | full | +5.4 points false rejection for explain-and-fix over verdict-only (95% CI 4.0 to 6.7, six reviewers); 3.7% vs 5.9% is a post hoc sensitivity analysis; 14.9% vs 20.3% is the same gap under the original parser |
| 2605.12280 audit convergence | full | Counts confirmed. Recommended rule: stop after TWO consecutive full-scope passes with zero findings (the study itself stopped after one). Protocol = fixed checklist dimensions, fixed output schema, fixed severity rubric |
| 2611.33893 parallel sub-agents | partial | Numbers as cited; the score is share of hidden tests passed, not task success. Two runs of one setup differ by about 7 points on average, more than the single-vs-multi gap. A one-sentence self-check prompt recovered most of the gain for one model |
| 2612.05657 HarnessTax | partial (first 100k of 240k chars) | Tax = ratio of mean cost per run, only when a success gap above 10% is ruled out at the 5% level (matches `harnessTax`). 30 tasks x 3 runs. Sub-agents: cost x3.0 with success 60.0% vs 63.3%. Early compaction: success down 13-24%, runtime about 1.6x |

### Open A/B tools read at source level (2026-12-13, through a page-summary tool)

| Tool | What it does | Taken over |
|---|---|---|
| abproof (Rust) | Task is the unit, repeats averaged per task, exact paired test, same seed for both arms, fresh workspace per trial, child environment built from an allowlist | "Underpowered" verdict when the untied tasks cannot reach p < 0.05 (5 or fewer); run is void when more than 20% of trials are inconclusive. Both being added to the scorer |
| openBench (Python) | No hypothesis test in code; winner by a threshold on mean score; infra errors not separated from task failures | Nothing |

Neither tool randomises or rotates arm order; this runner does.

### Changes made after the research (2026-12-13)

| Unit | Change | Codex QA | Checked by the lead |
|---|---|---|---|
| `eval-local-usage` | Tokens from `modelUsage` (sub-agents included), `init` record, `stock` arm, `--max-budget-usd`, `--strict-mcp-config`, `--no-session-persistence`, stream metadata bounded, option abbreviations rejected | FAIL (4), FAIL (1: a 4,301-digit integer dropped the whole stream line on Python 3.10+), **PASS** | 122 tests pass on Python 3.9.13 and 3.10.12 |
| `eval-metrics-power` | `pairedDiffSd`, `discordance` with exact sign test, `tasksNeeded`, one added table line | FAIL (2), FAIL (4), FAIL (2) -> cap reached. Every finding was floating-point rounding at 1e-14 or at a display boundary; the last two were fixed (exact rational variance, tolerance at integer boundaries) without another Codex round | covered by the 100 tests below |
| `eval-power-verdict` | `minAttainableP`, a `power:` line (underpowered when the untied tasks cannot reach p < 0.05) and a void warning above 20% errored trials | FAIL (1: overflow for 1,024-1,075 untied tasks), **PASS** | 100 tests in the two eval test files; full router suite 885 at the previous step |

QA note: stating a tolerance did not stop the drift; the reviewer moved to the edge of the stated tolerance each round (5e-324 -> 1e-17 -> 1e-14 -> a value that prints 0.187 instead of 0.188). The first-round finding on `eval-local-usage` (sub-agent tokens were not counted before this change was even reviewed) came from documentation research, not from review.
