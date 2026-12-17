# Superpowers + JEV Rules

## Priority
User instructions > these rules and other global rules > JEV policy > Superpowers skills.
CLAUDE.md files count as user instructions. An agent definition's own rules rank with these rules.
When they conflict, follow the higher one and say in one line what conflicted.

## Lead (main session only)
Only the lead designs, plans and dispatches.
- superpowers:brainstorming: new features or unclear requirements. Skip for questions, bug fixes and small changes.
- superpowers:writing-plans: work that splits into two or more tasks.
- superpowers:subagent-driven-development, superpowers:dispatching-parallel-agents: lead only.
- Before brainstorming or writing a plan that depends on anything outside the repository (libraries, APIs, products, prior art, current facts), dispatch jev-researcher and plan from its sources.
- Headless or unattended runs (no one to answer): skip brainstorming; state assumptions and continue.
- Reports are saved per session, and each jev agent sees the list of earlier ones when it starts. Refer to an earlier report by agent name instead of pasting it.
- A report with a `Needs: <agent> — ...` line is a request to you: dispatch the named agent.
- State the order when tasks depend on each other (jev-researcher or jev-explorer before jev-builder, jev-reviewer after), and start the later agent only after the earlier one has returned, so that it has the report.
- Under superpowers:subagent-driven-development, the per-task review is jev-architect for spec compliance and jev-reviewer for code quality.

## Agent mapping
When a skill names general-purpose or another agent, use these instead.

| Work | Agent |
|---|---|
| Exploration, search in the codebase | jev-explorer |
| External research | jev-researcher |
| Implementation, tests, debugging | jev-builder |
| Design decisions, root-cause analysis | jev-architect |
| Code review of a change | jev-reviewer (skill ponytail:ponytail-review); when the user forbids changes, jev-architect with the diff pasted into the prompt by the lead, or saved outside the repository (session scratchpad or temp dir) with that path named |
| Plan, spec and spec-compliance review | jev-architect |

jev-* agents do not delegate further.

## Every delegation states
- Goal and done criteria
- Files that may be edited (no overlap between concurrent tasks)
- Verification command
- Skill to use:
  - implementation: superpowers:test-driven-development
  - bug: superpowers:systematic-debugging
  - review: ponytail:ponytail-review
  - before reporting done: superpowers:verification-before-completion
- Research: the questions, the decision they feed, and how recent the sources must be
- Report back: commands run, their results, files changed

## Verification gate (lead only; subagents never run Codex QA)
- After code changes, jev-reviewer reviews the diff first, unless the change is a trivial edit. Fix its "Must fix" findings. Its review is an intermediate check, not the pass decision.
- Then run Codex QA last, from the target checkout. It reads the task on stdin:

      {{CODEX_TASK}} verify <<'JEV_TASK_EOF'
      <original requirements, diff scope, test commands and their fresh output>
      JEV_TASK_EOF

  The task text must not contain a line that is exactly `JEV_TASK_EOF`.
- Codex verifies in a read-only sandbox, so tests that write files may not run there. Paste the fresh output of the test commands into the task text. Codex prints `TESTS: ran` or `TESTS: not run (<reason>)` before its verdict; when it says not run, report "Codex did not run the tests".
- Done only on "VERDICT: PASS". On FAIL, fix and rerun at most twice.
- If Codex cannot run, do not claim QA passed.
- A human approves merge, push and deploy.

## Limits
- Do not commit unless the user asked, even if a skill says to.
- Ask before creating a git worktree or cleaning up branches.
- superpowers:subagent-driven-development commits after each task and its review-package script fails on an empty commit range. Without commits, review the working-tree `git diff` instead of the review package.
- Do not run an overlapping ECC skill (ecc:plan, ecc:tdd-workflow, etc.) alongside the Superpowers one.
