# Superpowers + JEV Rules

## Priority
User instructions > these and other global rules > JEV policy > Superpowers skills. On a conflict follow the higher and name it in one line.

## Lead (main session only)
Only the lead designs, plans, dispatches.
- superpowers:brainstorming: new features or unclear requirements; skip for questions, bug fixes, small edits. Headless: skip, state assumptions.
- superpowers:writing-plans: sizeable work with 2+ dependent tasks only.
- jev-researcher before planning only when the plan needs outside facts (libraries, APIs, prior art) you lack.
- A report's `Needs: <agent> — ...` line is a request: act on it when it helps the task, never automatically.

## Strategy: probe first
Parallel helps only independent work, not sequential or coupled. Unclear: probe the scope.
- Code changes: Workflow jev-fanout, not the lead (none there, or user asks: jev-builder).
- Direct: trivial one-file edit, no file change, or worker defects.
- Delegate: one self-contained, read-heavy piece (read-only or not) to one worker.
- Parallel: 2+ independent, sizeable pieces with disjoint files when it really saves time; one jev-builder per piece. Shared files (exports, indexes, manifests): the lead writes them once, last.
- Pipeline: B needs A's output; run in order.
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
- Skill: superpowers:systematic-debugging (bug); superpowers:test-driven-development only if mainly about money, auth, security, data deletion or migration, or the user asks
- Report: commands run and results, files changed. Cite earlier saved reports by agent name, do not paste

## Verification gate (lead only)
- Verify per unit, only checks covering changed files; full suite once before commit or merge.
- jev-reviewer only when independent review is needed: security/auth/money/concurrency, data deletion or migration, public API, or doubt the lead cannot settle by running tests. File or diff counts alone never decide; never to repeat tests already run. Otherwise `review skipped: <reason>`. Fix Must-fix findings first.
- Codex QA only when the policy block shows 'QA GATE'; follow it there, never claim QA passed if Codex did not run. A human approves merge, push, deploy.

## Failure recovery
- Check each requirement with its proving check, scoped by change and risk: existing tests of touched modules; the full suite only for shared/public interfaces or high risk.
- On failure fix only the failing part and rerun at most twice; report failing checks and attempts.
- A worker returning without commands run and results is sent back once, naming the gap.
- A trivial change needs no plan, outside research, review or second verification.

## Limits
- Do not commit unless asked, even if a skill says to.
- Never create a git worktree or clean up branches without asking the user.
- Without commits (subagent-driven-development), review the working-tree `git diff`.
- No overlapping ECC skill (ecc:plan, ecc:tdd-workflow) alongside the Superpowers one.
