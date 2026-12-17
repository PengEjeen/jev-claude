# QA Follow-ups and Skill Follow-through Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:test-driven-development per task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Close the open Codex findings, stop routing machine messages, and measure whether recommended skills are used.

**Architecture:** Three tasks with disjoint files, run in parallel. Execution: subagent-driven (the user delegated process choices). No commits.

**Tech Stack:** bash, TypeScript (vitest), embedded Python 3.7 in install.sh, PowerShell 5.

**Spec:** Codex findings of 2026-12-12 (below, per task) and improvements A/B/C agreed with the user.

## Global Constraints
- Python 3.7 compatible. No commit, no push. Keep existing uncommitted changes.
- Never write to the real `~/.claude`; tests use a temporary `CLAUDE_CONFIG_DIR`.
- Do not lower any QA pass criterion.

## Review Focus
- A user's real message that merely quotes a notification tag mid-text must still be routed.
- A ban given before a very large tool result must still apply.
- Classifier unavailable: the ban still works through the regex.
- A failed check with a Codex reply ending `VERDICT: PASS` must not print a final PASS line.
- A draft the user changed only in whitespace must be neither sent nor deleted.

### Task 1: Router and QA wrapper
**Files:** `jev-harness-router/bin/{codex-task.sh,claude-hook.ts,claude-fork.ts,claude-result.ts,claude-stats.ts}`, `jev-harness-router/src/*`, `jev-harness-router/test/*` except `install-rule.test.ts`.

- [ ] Wrapper: when a check failed, stdout ends with `VERDICT: FAIL` (Codex's own final verdict line is not shown as final); a Codex error after a failed check records FAIL. `JEV_CODEX_CHECK_TIMEOUT` must be a positive integer, else the default 600. "timed out" only for the wrapper's own timeout. Saved findings are not truncated in a way that drops failed-check details; a `CLAUDE_CONFIG_DIR` inside the checkout stores nothing.
- [ ] Hook: the `codexMode === "verify"` instruction also says to pass `--check`.
- [ ] Ban (claude-fork.ts, claude-routing.ts): the classifier's `prohibited` answer (existing `PROHIBITED_BAR`) decides when the classifier answers; `hardBan` regex decides only when it does not. Tests: "Do not make any file changes" bans; "In the tests, do not edit any files, but fix the bug" does not (with a fake classifier).
- [ ] `latestClaudeUserMessage` finds the user's message even when more than 256 KiB follows it (bounded backward chunked read).
- [ ] A: `claude-hook.ts` emits nothing for a prompt that starts with `<task-notification>`, `[SYSTEM NOTIFICATION`, `<agent-message`, `Another Claude session sent a message` or `[Subagent hand-back]`, and records no route. The same text mid-prompt is routed.
- [ ] B: when `route.skill` is set, the context says: `Required: before other work, call the Skill tool with <name>, or state in one line why it does not fit.` Route events record the skill confidence when the router exposes it.
- [ ] C: `claude-result.ts` records `skill_use` {sessionId, skill} for `PostToolUse` of tool `Skill`; `claude-stats.ts` prints recommended vs. invoked counts per skill.
- [ ] Verify: `npm run typecheck && npm run lint && npm test && bash -n bin/codex-task.sh`.

**Produces:** `claude-result.ts` handles `tool_name: "Skill"` with `tool_input.skill`.

### Task 2: Installer
**Files:** `install.sh`, `jev-harness-router/test/install-rule.test.ts`.

- [ ] Rule conflict check runs before the plugin step, so "No changes made" is true.
- [ ] A missing CLI or failed plugin install is reported in the final summary as not installed (non-fatal; `JEV_SUPERPOWERS=0` stays silent).
- [ ] After writing the rule, confirm the file at the intended path is the one written; otherwise fail.
- [ ] Register `("PostToolUse", "Skill", "claude-result.ts")`; uninstall removes it.
- [ ] Verify: `bash -n install.sh`, `npm test -- install-rule` in `jev-harness-router`.

### Task 3: ChatGPT bridge drafts
**Files:** `agent-monitor/windows-bridge.ps1`, `agent-monitor/tests/test_bridge_draft.py`.

- [ ] Cleanup ownership normalizes only line-ending characters (CRLF, CR, U+2029) and non-breaking spaces. Added trailing spaces or blank lines mean the draft is left alone.
- [ ] Send comparison no longer collapses repeated spaces inside a line.
- [ ] The draft is read again immediately before the Send click; a mismatch aborts without sending.
- [ ] Verify: `python3 -m unittest tests.test_bridge_draft` in `agent-monitor`.
