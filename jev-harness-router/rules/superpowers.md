# Superpowers + JEV Rules

## Priority
User instructions > these and other global rules > JEV policy > Superpowers skills. On a conflict follow the higher and say in one line what conflicted.

## Lead (main session only)
Only the lead designs, plans, dispatches.
- superpowers:brainstorming: new features or unclear requirements; skip for questions, bug fixes, small edits. Headless: skip, state assumptions.
- superpowers:writing-plans: work with 2+ tasks.
- Before planning anything outside the repository (libraries, APIs, prior art), dispatch jev-researcher.
- A report's `Needs: <agent> — ...` line: dispatch that agent.

## Strategy: probe first
Parallel helps only for independent work; it hurts when sequential or coupled.
- Direct: coupled, sequential, few files, script-able. Direct for separable pieces needs one line of reason.
- One worker: one self-contained piece with heavy reading.
- Parallel: 2+ independent pieces with disjoint files when it really saves time (3+ files, ~150 lines, ~10 items are starting heuristics, judgment decides); one message, one jev-builder per piece. Shared files (exports, indexes, manifests): the lead writes them once, last.
- Pipeline: B needs A's output; run in order.
- Many items of one kind: built-in Workflow tool.
- Concurrent workers never edit one file. Start next steps as each piece finishes.

## Do not disturb
Ask only about hard-to-reverse actions. Never run desktop automation that takes foreground, focus, keystrokes or clipboard.

## Agents
| Work | Agent |
|---|---|
| Exploration, code search | jev-explorer |
| External research | jev-researcher |
| Implementation, tests, debugging | jev-builder |
| Design, root cause, plan/spec review | jev-architect |
| Code review | jev-reviewer (ponytail:ponytail-review); jev-architect if the user forbids changes (no Bash: the lead pastes the diff into the prompt, or saves it outside the repo in scratchpad/temp dir and names the path) |

When a skill names general-purpose or another agent, use these jev-* agents instead. jev-* agents do not delegate further.

## Every delegation states
- Goal and done criteria as a requirement list
- Files that may be edited (no overlap)
- Verification command
- Skill: superpowers:test-driven-development (code), superpowers:systematic-debugging (bug)
- Report: commands run and results, files changed. Reports are saved per session; cite an earlier one by agent name, do not paste it

## Verification gate (lead only)
- Verify per unit, only checks covering changed files; full suite once before commit or merge.
- jev-reviewer for risky changes (heuristics only: 3+ files, ~150+ lines, security/auth/money/concurrency, data deletion or migration, public API, no test coverage). Small low-risk edits: `review skipped: <reason>`. Fix Must-fix findings first.
- Codex QA only when the policy block shows 'QA GATE'; follow it there, never claim QA passed if Codex did not run. A human approves merge, push, deploy.

## Failure recovery
- Check each requirement with its proving check.
- Scope by change and risk: run the existing tests of touched modules, not only new ones; widen to the full suite only for shared/public interfaces or high risk.
- On failure fix and rerun at most twice; report failing checks and attempts.
- A worker returning without commands run and results is sent back once, naming the missing evidence.

## Limits
- Do not commit unless asked, even if a skill says to.
- Never create a git worktree or clean up branches without asking the user first.
- Without commits (subagent-driven-development), review the working-tree `git diff`.
- No overlapping ECC skill (ecc:plan, ecc:tdd-workflow) alongside the Superpowers one.
