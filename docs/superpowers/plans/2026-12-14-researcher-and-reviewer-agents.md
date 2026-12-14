# Researcher and Reviewer Agents Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the JEV harness a dedicated external-research agent (`jev-researcher`) and a dedicated code-review agent (`jev-reviewer`, which runs the Ponytail plugin's review skill), and make the lead use them.

**Architecture:** Two new agent definitions next to the existing three. The prompt hook recommends them from two small text checks and names them in its standing policy lines; the rule file tells the lead when each is mandatory. The subagent (fork) hook is left alone: it already ignores every agent that is not one of the original three, so the new agents run exactly as defined.

**Tech Stack:** TypeScript (vitest, tsx), Bash + embedded Python (`install.sh`), Python unittest (`eval/harbor`), Claude Code agents/plugins.

**Spec:** No separate spec. The decisions below were agreed in the session of 2026-12-14.

> **Outcome (2026-12-14), which overrides the text below where they differ:**
> - Task 2 was removed. Keyword detection of research and review requests (`wantsResearch`, `wantsReview`, the `research` / `review` flags, the `RESEARCH FIRST` line) failed Codex QA three times on false matches and did not converge, so the user dropped it. `src/claude-intent.ts` and `src/claude-routing.ts` are unchanged. The lead decides from the standing policy lines and the rule file.
> - D4 was reversed in one point: `bin/claude-fork.ts` refuses a `jev-reviewer` call when the user's latest message forbids changes, and points at `jev-opus`, because the reviewer has a shell.
> - D8: Ponytail's default mode is `off`, written only when the install run itself installed the plugin.
> - `jev-opus` keeps plan, spec and spec-compliance review, and code review when the user forbids changes.
> - Codex QA gave no verdict on the final state (the workspace ran out of credits). 696 vitest tests pass; `eval/harbor/test_jev_arm.py` has 6 failures that predate this work.

## Decisions

| # | Decision | Reason |
|---|---|---|
| D1 | `jev-researcher`: model `sonnet`, effort `high`, tools `Read, Glob, Grep, Skill, WebFetch, WebSearch` | External research was going to `jev-haiku`, whose prompt says to minimize reads and be concise. Read-only tools keep it eligible under a ban on changes. |
| D2 | `jev-reviewer`: model `opus`, tools `Read, Glob, Grep, Bash, Skill`; it invokes the skill `ponytail:ponytail-review` | The user chose Ponytail for review. Ponytail ships a skill, not an agent, and the skill reads the diff, so the agent needs a shell. `jev-opus` has none. |
| D3 | `jev-opus` keeps design decisions and root-cause analysis; "code review" moves to `jev-reviewer` | One owner per job. |
| D4 | The fork hook (`bin/claude-fork.ts`) is not changed | It returns early for any `subagent_type` outside the original three. Re-routing a read-only worker to `jev-reviewer` would give it a shell, which that file forbids. |
| D5 | New agents are recommended only at stage `prompt`, never at stage `fork` | Same reason as D4: at stage `fork` the recommended agent can replace `jev-haiku`. |
| D6 | Review is a step before the Codex QA gate, not a replacement for it | The rule file already says a review is an intermediate check and Codex gives the verdict. |
| D7 | Ponytail is installed by `install.sh` like Superpowers (optional, `JEV_PONYTAIL=0` skips, failure does not stop the install) | Same pattern as the existing plugin install. |
| D8 | **Open, needs the user:** Ponytail's default mode | See "Ponytail facts". Recommended: `off`. |

## Ponytail facts (checked against the source, commit `5cc6136`, 2026-12-13)

- Repo: `https://github.com/DietrichGebert/ponytail`, MIT, plugin version 5.4.0. Install: `claude plugin marketplace add DietrichGebert/ponytail`, then `claude plugin install ponytail@ponytail`.
- `skills/ponytail-review/SKILL.md` is a full quality review. Its order is: correct, safe, holds under load, tested, fast, lean. It reads callers and tests, not only the diff, changes no code, and ends with `Verdict: Ship.` or `Verdict: fix N first.` (Several plugin directories still describe it as an over-engineering review only. That describes an older version.)
- Side effect 1: the plugin registers `SessionStart`, `SubagentStart` and `UserPromptSubmit` hooks. With the default mode `full` they inject Ponytail's "simplest solution" rules into every session and every subagent, the JEV agents included. `PONYTAIL_DEFAULT_MODE=off`, or `{"defaultMode": "off"}` in `~/.config/ponytail/config.json`, stops the injection. The review skill does not depend on the mode.
- Side effect 2: the option `ledger` defaults to on and writes `~/.config/ponytail/band/<project>.csv` after each turn. Nothing leaves the machine unless `webhookUrl` is set (default empty).
- The hooks need `node` on `PATH`. This repo already requires it.

## Global Constraints

- Do not commit or push. The user decides that.
- Do not change `bin/claude-fork.ts`.
- Agent names are exactly `jev-researcher` and `jev-reviewer`. The skill id is exactly `ponytail:ponytail-review`.
- Text added to the hook and the rule file is plain English, like the lines around it.
- Verification for TypeScript tasks, run in `jev-harness-router/`: `npm run typecheck && npm run lint && npm test`.
- After all code tasks: Codex QA from the repo root, `jev-harness-router/bin/codex-task.sh verify`, with this plan's goal, the diff scope and the test commands on stdin. Done only on `VERDICT: PASS`.

## Review Focus

1. **A ban on changes with `jev-reviewer`.** "Do not modify any files" is enforced for the original three agents by their tool lists. `jev-reviewer` has `Bash`. Expected: it still changes nothing. Pinned in Task 1 (the definition forbids edits and limits the shell to reading and running tests) and Task 3 (a banned prompt never recommends `jev-reviewer`).
2. **Ponytail not installed.** Expected: `jev-reviewer` says the skill is missing and still reviews in the same order, and the hook text does not claim Ponytail ran. Pinned in Task 1 (definition text).
3. **Words that look like research or review but are not.** "계획대로 진행해", "리뷰 반영해서 고쳐줘", "review comments 반영해". Expected: no researcher or reviewer recommendation. Pinned in Task 2.
4. **Harness-delivered text.** An agent report that contains "code review" or "조사" must not change the recommendation. Expected: `wantsResearch` and `wantsReview` look only at `userText(message)`. Pinned in Task 2.
5. **An existing install.** `install.sh sync-agents` on a machine that has the three old agents must add the two new ones and leave customized old ones alone. Pinned in Task 1 (run against a temporary `CLAUDE_CONFIG_DIR`).

---

### Task 1: Agent definitions, installer, eval staging

**Files:**
- Create: `jev-harness-router/.claude/agents/jev-researcher.md`
- Create: `jev-harness-router/.claude/agents/jev-reviewer.md`
- Create: `jev-harness-router/test/claude-agents.test.ts`
- Modify: `install.sh` (the `agents = [...]` list near line 116; the plugin block near line 57)
- Modify: `eval/harbor/jev_arm.py:44` (`AGENT_NAMES`), `eval/harbor/test_jev_arm.py` (the tests that list three agents, near lines 558, 581, 603, 630)

**Interfaces:**
- Consumes: `agentTools(cwd, agent)`, `readOnlyAgent(cwd, candidates)` from `src/claude-agent-tools.ts`.
- Produces: installed agents `jev-researcher` and `jev-reviewer` with the tool lists in D1 and D2.

- [ ] **Step 1: Write the failing test** `test/claude-agents.test.ts`

```ts
const cwd = tmpdir(); // no .claude/agents above it, so the packaged definitions are read
// stub CLAUDE_CONFIG_DIR to an empty temp directory so installed copies do not shadow them

it("jev-researcher is a read-only worker", () => {
  expect([...agentTools(cwd, "jev-researcher")].sort()).toEqual(["Glob", "Grep", "Read", "Skill", "WebFetch", "WebSearch"]);
  expect(readOnlyAgent(cwd, ["jev-researcher"])).toBe("jev-researcher");
});

it("jev-reviewer can read the diff but cannot edit", () => {
  expect([...agentTools(cwd, "jev-reviewer")].sort()).toEqual(["Bash", "Glob", "Grep", "Read", "Skill"]);
});

it("jev-reviewer names the Ponytail skill and its fallback", () => {
  const text = readFileSync(new URL("../.claude/agents/jev-reviewer.md", import.meta.url), "utf8");
  expect(text).toContain("ponytail:ponytail-review");
  expect(text).toMatch(/not installed/i);
  expect(text).toMatch(/do not (edit|modify|change)/i);
});
```

- [ ] **Step 2: Run it and see it fail**

Run: `cd jev-harness-router && npx vitest run test/claude-agents.test.ts`
Expected: FAIL, the definitions do not exist (empty tool sets).

- [ ] **Step 3: Write `jev-researcher.md`**

Frontmatter: `name: jev-researcher`, `description: External research worker for planning: libraries, APIs, products, prior art and current facts, with sources.`, `model: sonnet`, `effort: high`, `tools: Read, Glob, Grep, Skill, WebFetch, WebSearch`.

Body, in the style of the other definitions. It must say all of this:
- Answer the questions in the task, and say what decision each answer feeds.
- Read primary sources (official documentation, the repository itself, release notes, papers) and not only search summaries. When a summary and the source disagree, the source wins, and say that they disagreed.
- Check each important claim against at least two independent sources, or mark it as single-source.
- Give the URL, the version or commit, and the date for every claim. Say when a source is older than a year.
- Separate what was verified from what is inferred, and list what could not be found.
- Compare options in a table when there are two or more, and end with one recommendation and its main risk.
- Do not edit files. Do not delegate.

- [ ] **Step 4: Write `jev-reviewer.md`**

Frontmatter: `name: jev-reviewer`, `description: Code reviewer for a finished change. Runs the Ponytail review skill on the diff and reports findings.`, `model: opus`, `tools: Read, Glob, Grep, Bash, Skill`.

Body. It must say all of this:
- Invoke the skill `ponytail:ponytail-review` on the change named in the task (default: the uncommitted changes) and follow it exactly.
- If that skill is not installed, say so in the first line of the report, then review in the same order: correct, safe, holds under load, tested, fast, lean. Every finding needs a concrete failing case.
- Use the shell only to read (`git diff`, `git log`, `git show`, `grep`) and to run the project's existing tests. Do not edit, create or delete files, do not commit, do not install anything.
- Report findings as the skill does (Must fix / Should fix / Nice to have, numbered, with `file:line`), ending with the verdict line. Do not delegate.

- [ ] **Step 5: Run the test and see it pass**

Run: `npx vitest run test/claude-agents.test.ts`
Expected: PASS (3 tests).

- [ ] **Step 6: Installer**

In `install.sh`: add `"jev-researcher"` and `"jev-reviewer"` to `agents`. No `legacy_agents` entries are needed for new names. Turn the Superpowers plugin block into a loop over two entries, each with its own opt-out variable and marketplace:

| Plugin id | Marketplace to add on failure | Opt-out |
|---|---|---|
| `superpowers@claude-plugins-official` | `anthropics/claude-plugins-official` | `JEV_SUPERPOWERS=0` |
| `ponytail@ponytail` | `DietrichGebert/ponytail` | `JEV_PONYTAIL=0` |

Messages keep their current wording with the plugin id substituted. (D8, if the user picks `off`: after a successful Ponytail install, create `${XDG_CONFIG_HOME:-$HOME/.config}/ponytail/config.json` with `{"defaultMode": "off"}` only when that file does not exist, and print one line saying so.)

- [ ] **Step 7: Verify the installer against a temporary config directory**

```bash
tmp=$(mktemp -d)
mkdir -p "$tmp/agents" && printf 'custom\n' > "$tmp/agents/jev-haiku.md"
CLAUDE_CONFIG_DIR="$tmp" ./install.sh sync-agents; echo "exit=$?"
ls "$tmp/agents"
```

Expected: the run refuses to overwrite the customized `jev-haiku.md` (the existing conflict message, non-zero exit, no other file written). Then remove that file and run again: exit 0 and five files, `jev-haiku.md jev-opus.md jev-researcher.md jev-reviewer.md jev-sonnet.md`. Also run `bash -n install.sh`.

- [ ] **Step 8: Eval staging**

`eval/harbor/jev_arm.py`: `AGENT_NAMES = ("jev-haiku", "jev-sonnet", "jev-opus", "jev-researcher", "jev-reviewer")`. Update the tests that enumerate the staged agents (rename `test_contains_three_agents_and_rule_in_config_dir` to `..._all_agents_...`).

Run: `python3 eval/harbor/test_jev_arm.py`
Expected: OK, same test count as before.

---

### Task 2: Research and review intent, prompt-stage recommendation

**Files:**
- Modify: `jev-harness-router/src/claude-intent.ts` (two new exports; `claudeIntent`'s return shape does not change)
- Modify: `jev-harness-router/src/claude-routing.ts:87-120` (agent, model, effort), and the returned object
- Test: `jev-harness-router/test/claude-intent.test.ts`, `jev-harness-router/test/claude-routing.test.ts`

**Interfaces:**
- Produces: `wantsResearch(message: string): boolean` and `wantsReview(message: string): boolean` in `src/claude-intent.ts`. Both look only at `unquoted(userText(message))`.
- Produces: `routeClaudeTask(...)` returns two more fields, `research: boolean` and `review: boolean`. Both are `false` when `stage !== "prompt"`, when the message is banned from making changes and it is the review flag, or when `statusQuery` is true.

- [ ] **Step 1: Write the failing intent tests**

```ts
describe("wantsResearch", () => {
  it.each([
    "결제 모듈 기획해줘", "인증 방식 계획 짜봐", "큐 라이브러리 조사해줘", "Redis랑 NATS 비교해줘",
    "이거 선행 사례 찾아봐", "대안 뭐가 있는지 알아봐", "research rate limiting libraries",
    "compare the two SDKs and plan the migration", "what are the alternatives to vitest?",
  ])("%s", m => expect(wantsResearch(m)).toBe(true));

  it.each([
    "계획대로 진행해", "이 버그 고쳐줘", "테스트 돌려줘", "지금 진행 상황 알려줘",
    'The log says "research" and stops. Fix it.',
    '<agent-message from="w">\n조사 완료, 비교표 첨부\n</agent-message>',
  ])("not: %s", m => expect(wantsResearch(m)).toBe(false));
});

describe("wantsReview", () => {
  it.each([
    "코드 리뷰해줘", "방금 변경 리뷰해줘", "이 PR 리뷰해줘", "마지막 커밋 검토해줘",
    "review the diff", "code review please", "review my PR", "is this over-engineered?",
  ])("%s", m => expect(wantsReview(m)).toBe(true));

  it.each([
    "리뷰 반영해서 고쳐줘", "review comments 반영해", "계획 검토해줘", "이 문서 검토해줘",
    '<task-notification>\n<result>code review done</result>\n</task-notification>',
  ])("not: %s", m => expect(wantsReview(m)).toBe(false));
});
```

- [ ] **Step 2: Run and see them fail**

Run: `npx vitest run test/claude-intent.test.ts`
Expected: FAIL, `wantsResearch` is not exported.

- [ ] **Step 3: Implement the two functions**

Regex decisions (the tests above are the contract; adjust the patterns until they pass, do not adjust the tests):
- Research, Korean: `기획`, `계획` only when followed within the clause by `짜|세워|작성|수립|잡아`, `조사`, `리서치`, `비교`, `대안`, `선행\s*사례`, `레퍼런스`, `알아봐`, `찾아봐`. English: `\bresearch\b`, `\bcompare\b`, `\balternatives?\b`, `\bprior art\b`, `\bplan\s+(?:the|a|an|out)\b`.
- Review, Korean: `(?:코드|변경|diff|PR|커밋)[^.!?\n]{0,12}(?:리뷰|검토)`, or `리뷰해` with no other object. A `리뷰|review` followed by `반영|comments?|feedback|결과` is not a request for a review. English: `\bcode review\b`, `\breview\s+(?:the|my|this|that|last)\s+(?:diff|pr|change|changes|commit|branch|code)\b`, `\bover-?engineered\b`.

- [ ] **Step 4: Run and see them pass**

Run: `npx vitest run test/claude-intent.test.ts`
Expected: PASS.

- [ ] **Step 5: Write the failing routing tests** in `test/claude-routing.test.ts`, using the file's `stubInference`

```ts
it("recommends jev-reviewer for a review request at the prompt stage", async () => {
  stubInference([]);
  const { agent, review } = await routeClaudeTask("방금 변경 코드 리뷰해줘", cwd, "s", "prompt");
  expect({ agent, review }).toEqual({ agent: "jev-reviewer", review: true });
});

it("recommends jev-researcher for a planning request at the prompt stage", async () => {
  stubInference([]);
  const { agent, research, route } = await routeClaudeTask("큐 라이브러리 조사해서 계획 짜봐", cwd, "s", "prompt");
  expect({ agent, research, effort: route.effort }).toEqual({ agent: "jev-researcher", research: true, effort: "high" });
});

it("never recommends the new agents for a delegated task", async () => {
  stubInference([]);
  for (const task of ["Review the diff in src/a.ts", "Research queue libraries and compare them"]) {
    const { agent, research, review } = await routeClaudeTask(task, cwd, "s", "fork");
    expect(["jev-haiku", "jev-sonnet", "jev-opus"]).toContain(agent);
    expect({ research, review }).toEqual({ research: false, review: false });
  }
});

it("does not recommend jev-reviewer when changes are banned", async () => {
  const { agent, review } = await routeClaudeTask("코드 리뷰해줘. 파일은 절대 수정하지 마", cwd, "s", "prompt");
  expect(review).toBe(false);
  expect(agent).not.toBe("jev-reviewer");
});

it("keeps the Django review route", async () => {
  // a cwd with manage.py: agent stays jev-opus, as the existing Django test expects
});
```

- [ ] **Step 6: Run and see them fail**

Run: `npx vitest run test/claude-routing.test.ts`
Expected: FAIL on the four new tests.

- [ ] **Step 7: Implement in `routeClaudeTask`**

`const review = stage === "prompt" && !banned && !intent.djangoReview && !intent.statusQuery && wantsReview(message);`
`const research = stage === "prompt" && !review && !intent.djangoReview && !intent.statusQuery && wantsResearch(message);`
Agent order: `djangoReview` → `jev-opus`; `review` → `jev-reviewer`; `research` → `jev-researcher`; then the existing chain. Model: `review` → `catalog.modelFor("deep").id`, `research` → `catalog.modelFor("balanced").id`. Effort: `research` → `"high"`. Add `research` and `review` to the returned object. The telemetry `agent` field carries the new names; nothing else in `record` changes.

- [ ] **Step 8: Run the whole suite**

Run: `npm run typecheck && npm run lint && npm test`
Expected: all pass.

---

### Task 3: Hook policy text, rule file, docs

**Files:**
- Modify: `jev-harness-router/bin/claude-hook.ts:56-58, 87-101`
- Modify: `jev-harness-router/rules/superpowers.md` (sections "Lead", "Agent mapping", "Every delegation states", "Verification gate")
- Modify: `jev-harness-router/README.md` (the paragraph that lists the JEV agents, if there is one; otherwise the section near line 121)
- Modify: `agent-monitor/dashboard.html:181-183` (`STAGES`)
- Test: `jev-harness-router/test/claude-qa-gate.test.ts` (it already runs the prompt hook as a process)

**Interfaces:**
- Consumes: `research`, `review` from `routeClaudeTask` (Task 2).

- [ ] **Step 1: Write the failing hook tests**, in the "prompt hook QA gate" style of that file

Assertions on the hook's `additionalContext`:
1. For "로그인 기능 추가해줘": contains `Use jev-reviewer to review the change before the QA gate` and `Use jev-researcher for external research`, and still contains `QA GATE`.
2. For "큐 라이브러리 조사해서 계획 짜봐": contains `Recommended agent: jev-researcher` and `RESEARCH FIRST`.
3. For "방금 변경 코드 리뷰해줘": contains `Recommended agent: jev-reviewer`.
4. For "QA 꺼줘. 로그인 기능 추가해줘": contains the jev-reviewer line (review is not QA) and no `QA GATE`.
5. For "이 파일의 목적이 뭐야?" (read-only): contains neither `jev-reviewer` nor `RESEARCH FIRST`.

- [ ] **Step 2: Run and see them fail**

Run: `npx vitest run test/claude-qa-gate.test.ts`
Expected: FAIL on the five new tests.

- [ ] **Step 3: Change the hook text**

Exact copy:
- Self-routing list, replace the `jev-opus` line and add two:
  - `- External research (libraries, APIs, products, prior art, anything not in this repo): Agent jev-researcher, before the plan is written.`
  - `- Architecture decisions, hard failures: Agent jev-opus.`
  - `- Review of a finished change: Agent jev-reviewer.`
- When `research` is true (also on a read-only turn), add: `RESEARCH FIRST: dispatch jev-researcher with the open questions before you plan or recommend. Plan from its sources, and say which claims are unverified.`
- Standing lines for a writable turn, replace `Use jev-opus for difficult architecture and review.` with:
  - `Use jev-researcher for external research before planning.`
  - `Use jev-opus for difficult architecture and root-cause analysis.`
  - `Use jev-reviewer to review the change before the QA gate, unless the change is a trivial edit. Fix its "Must fix" findings first.`

- [ ] **Step 4: Run and see them pass**

Run: `npx vitest run test/claude-qa-gate.test.ts`
Expected: PASS.

- [ ] **Step 5: Rule file `rules/superpowers.md`**

- "Lead": add `- Before brainstorming or writing a plan that depends on anything outside the repository (libraries, APIs, products, prior art, current facts), dispatch jev-researcher and plan from its sources.`
- "Agent mapping" table becomes five rows: `Exploration, search in the codebase | jev-haiku`, `External research | jev-researcher`, `Implementation, tests, debugging | jev-sonnet`, `Design decisions, root-cause analysis | jev-opus`, `Code review | jev-reviewer (skill ponytail:ponytail-review)`.
- "Every delegation states", under "Skill to use": add `- review: ponytail:ponytail-review`. Add one bullet for research delegations: `- Research: the questions, the decision they feed, and how recent the sources must be`.
- "Verification gate", first bullet becomes: `- After code changes, jev-reviewer reviews the diff first. Its review is an intermediate check, not the pass decision.`

Check: `grep -c "jev-reviewer" rules/superpowers.md` prints 3 or more, and `grep -n "{{CODEX_TASK}}" rules/superpowers.md` still prints the placeholder line.

- [ ] **Step 6: README and dashboard**

README: one sentence each for the two agents where the agents are described, and one line that `install.sh` also installs Ponytail (`JEV_PONYTAIL=0` to skip) and what its default mode does. Dashboard `STAGES`: add `'jev-researcher'` to 기획 and `'jev-reviewer'` to 리뷰.

- [ ] **Step 7: Full check and QA**

Run in `jev-harness-router/`: `npm run typecheck && npm run lint && npm test`. Run `python3 eval/harbor/test_jev_arm.py`. For the dashboard, open `agent-monitor/dashboard.html` and confirm the `STAGES` edit is the only change (`git diff --stat agent-monitor`). Then Codex QA from the repo root as in Global Constraints.

---

### Task 4: Apply to this machine (needs the user's go-ahead)

Not code. Each step changes the user's global Claude Code setup.

- [ ] **Step 1:** `./install.sh sync-agents` — installs the two agents and the updated rule into `~/.claude`.
- [ ] **Step 2:** Install Ponytail (`claude plugin marketplace add DietrichGebert/ponytail`, `claude plugin install ponytail@ponytail --scope user`) and apply D8.
- [ ] **Step 3:** In `~/.claude/CLAUDE.md`, section "작업 위임 (JEV)", make the list five lines: 코드 탐색 → `jev-haiku`, 외부 조사 → `jev-researcher`, 구현 → `jev-sonnet`, 설계·원인 분석 → `jev-opus`, 코드 리뷰 → `jev-reviewer`.
- [ ] **Step 4:** In a new session, check that `/agents` lists five JEV agents and that "방금 변경 코드 리뷰해줘" produces `Recommended agent: jev-reviewer`; run `jev-reviewer` once on a real diff and confirm its report starts with `What this change does:` (the Ponytail format).

## Out of scope

- `agent-monitor/planning_queue.py` reviews queued plans with `claude -p --agent jev-opus`. That is plan review, not code review, and stays as it is.
- Re-routing delegated tasks to the new agents (D4, D5).
- Pinning Ponytail to a version. `claude plugin install` takes the current one, as it does for Superpowers.
