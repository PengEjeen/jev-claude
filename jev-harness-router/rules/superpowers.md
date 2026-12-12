# Superpowers + JEV Rules

## Priority
User instructions > these rules and other global rules > JEV policy > Superpowers skills.
When they conflict, follow the higher one and say in one line what conflicted.

## Lead (main session only)
Only the lead designs, plans and dispatches.
- superpowers:brainstorming: new features or unclear requirements. Skip for questions, bug fixes and small changes.
- superpowers:writing-plans: work that splits into two or more tasks.
- superpowers:subagent-driven-development, superpowers:dispatching-parallel-agents: lead only.
- Headless or unattended runs (no one to answer): skip brainstorming; state assumptions and continue.

## Agent mapping
When a skill names general-purpose or another agent, use these instead.

| Work | Agent |
|---|---|
| Exploration, search | jev-haiku |
| Implementation, tests, debugging | jev-sonnet |
| Design decisions, code review | jev-opus |

jev-* agents do not delegate further.

## Every delegation states
- Goal and done criteria
- Files that may be edited (no overlap between concurrent tasks)
- Verification command
- Skill to use:
  - implementation: superpowers:test-driven-development
  - bug: superpowers:systematic-debugging
  - before reporting done: superpowers:verification-before-completion
- Report back: commands run, their results, files changed

## Verification gate
- A jev-opus review is an intermediate check, not the pass decision.
- After code changes, run Codex QA last, from the target checkout. It reads the task on stdin:

      {{CODEX_TASK}} verify <<'EOF'
      <original requirements, diff scope, test commands>
      EOF
- Done only on "VERDICT: PASS". On FAIL, fix and rerun at most twice.
- If Codex cannot run, do not claim QA passed.
- A human approves merge, push and deploy.

## Limits
- Do not commit unless the user asked, even if a skill says to.
- Ask before creating a git worktree or cleaning up branches.
- Do not run an overlapping ECC skill (ecc:plan, ecc:tdd-workflow, etc.) alongside the Superpowers one.
