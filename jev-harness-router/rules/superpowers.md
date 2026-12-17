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

## Parallel dispatch
- Split before delegating: list the pieces, the files or state each changes and what it needs
  first. Independent means no unmet prerequisite and no conflicting change; read-only work on
  the same files and experiments in separate working copies count as independent.
- Parallel is the default. Dispatch every ready, independent piece in one message, several of the
  same agent type at once: one jev-builder per module, one jev-researcher per question, one
  jev-explorer per group of directories or repositories. Using one worker for a large job needs a
  stated reason. Small tasks stay with one worker or the lead.
- Concurrent workers never edit the same file. They report what belongs in shared files
  (indexes, manifests, lockfiles, shared docs), and one worker or the lead writes those last.
- Start review, QA or the next step for each piece as it finishes; do not wait for the batch.

## Do not disturb
- Decide small matters yourself; ask only for actions that are hard to reverse or leave the machine.
- Never run desktop automation that takes the foreground, focus, keystrokes or clipboard: the
  user keeps using the computer while agents work.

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
- QA one unit of change at a time: a single fix or feature with its own files. Name it with
  `--unit <name>`, give Codex only that unit's requirements and diff, and keep findings and the
  retry count with that unit.
- Pass only the checks that cover the changed files (the affected test files or modules, plus a
  cheap typecheck). Run the full suite once before commit or merge, not on every round.
- After code changes, jev-reviewer reviews the diff first, unless the change is a trivial edit. Fix its "Must fix" findings. Its review is an intermediate check, not the pass decision.
- Then run Codex QA last, from the target checkout. Codex cannot run tests in
  its sandbox, so pass each test command as a `--check`; the wrapper runs them first and a
  failing check makes the verdict FAIL. It reads the task on stdin:

      {{CODEX_TASK}} verify --unit <name> --check '<test command>' --check '<another>' <<'JEV_TASK_EOF'
      <original requirements, diff scope>
      JEV_TASK_EOF

  The task text must not contain a line that is exactly `JEV_TASK_EOF`.
- Done only on "VERDICT: PASS". On FAIL, fix and rerun at most twice with the same
  requirements; the rerun is given the previous findings automatically.
- If Codex cannot run, do not claim QA passed.
- A human approves merge, push and deploy.

## Limits
- Do not commit unless the user asked, even if a skill says to.
- Ask before creating a git worktree or cleaning up branches.
- superpowers:subagent-driven-development commits after each task and its review-package script fails on an empty commit range. Without commits, review the working-tree `git diff` instead of the review package.
- Do not run an overlapping ECC skill (ecc:plan, ecc:tdd-workflow, etc.) alongside the Superpowers one.
