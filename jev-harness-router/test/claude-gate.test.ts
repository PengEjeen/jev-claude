import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, it } from "vitest";
import { catalogKey } from "../src/workflow-core.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-gate-"));
process.env.CLAUDE_CONFIG_DIR = join(temp, "cfg");
const { gate, MARKER, USER_REQUEST, isRouted, forbidsDelegation, isShortContinuation, needsScopeAnalysis } = await import("../src/claude-gate.ts");
const { hardBan, claudeForkIntent } = await import("../src/claude-intent.ts");
afterAll(() => rmSync(temp, { recursive: true, force: true }));

const filler = "Keep the existing behaviour for current callers, update the matching tests, and make sure the error messages stay readable for the people on call. ";
const ticket = (n: number, dir: string) => `## Ticket ${n}: ${dir} work\n\nImplement a new endpoint in \`${dir}/service.ts\` and add validation in \`${dir}/schema.ts\`. ${filler.repeat(4)}\n\n`;
const complex = ticket(1, "src/billing") + ticket(2, "src/reports");
const plain = `Please add pagination to the invoice list in src/billing/list.ts and update the matching tests, then also write a CSV export for the reports page in src/reports/export.ts. ${filler.repeat(5)}`;
const dir = () => mkdtempSync(join(temp, "cwd-"));

describe("gate: pass reasons", () => {
  const base = () => ({ prompt: complex, cwd: dir() });
  const cases: [string, Partial<Parameters<typeof gate>[0]>, string][] = [
    ["JEV_DISABLED", { env: { JEV_DISABLED: "1" } }, "jev-disabled"],
    ["JEV_REQUEST_MODE=0", { env: { JEV_REQUEST_MODE: "0" } }, "request-mode-off"],
    ["slash prompt", { prompt: "/review something" }, "slash-command"],
    ["command set", { command: { name: "x" } }, "slash-command"],
    ["plugin origin", { origin: { kind: "plugin", name: "p" } }, "origin-plugin"],
    ["task notification", { origin: { kind: "task-notification" } }, "origin-task-notification"],
    ["marker", { prompt: `${MARKER} ${complex}` }, "own-marker"],
    ["attachments", { hasAttachments: true }, "attachments"],
    ["short question", { prompt: "How does the retry option work in src/api.ts?" }, "read-only"],
    ["analysis only", { prompt: `Analyze the whole codebase and describe how login, sessions and tokens interact. ${"Look at the call paths between the modules and explain the data flow in detail. ".repeat(8)}` }, "not-complex"],
    ["read-only ban", { prompt: `${plain} Do not modify any files, read-only please.` }, "read-only"],
    ["no delegation", { prompt: `${plain} Do not use subagents.` }, "no-delegation"],
  ];
  it.each(cases)("%s passes", (_name, patch, why) => {
    const input = { ...base(), ...patch };
    const r = gate(input);
    expect(r.action).toBe("pass");
    expect(r.why).toBe(why);
    expect(existsSync(join(input.cwd, ".jev"))).toBe(false);
  });

  it("a trailing question mark does not hide the earlier request", () => {
    expect(gate({ prompt: `${plain} Which of these should I do first?`, cwd: dir() }).action).toBe("workflow");
  });
});

describe("gate: workflow", () => {
  it("routes a short two-ticket prompt: length does not decide complexity", () => {
    const prompt = "Please do two tickets.\n\nTicket A (billing): add applyDiscount to `src/billing/service.ts` and update `src/billing/service.test.ts`.\n\nTicket B (reports): add summarize to `src/reports/summary.ts` and write `src/reports/summary.test.ts`.\n";
    expect(prompt.length).toBeLessThan(700);
    expect(gate({ prompt, cwd: dir() }).action).toBe("workflow");
    expect(gate({ prompt: "Add applyDiscount to src/billing/service.ts and add summarize to src/reports/summary.ts", cwd: dir() }).action).toBe("workflow");
  });

  it("saves a multi-ticket prompt verbatim with mode 0600", () => {
    const cwd = dir();
    const r = gate({ prompt: complex, cwd });
    expect(r.action).toBe("workflow");
    if (r.action !== "workflow") return;
    const abs = r.requestFile;
    expect(abs.startsWith(`${cwd}/.jev/requests/`)).toBe(true);
    expect(readFileSync(abs, "utf8")).toBe(complex);
    expect(statSync(abs).mode & 0o777).toBe(0o600);
    expect(r.requestFile).toMatch(/^\/.*\/\.jev\/requests\/[0-9a-z]+-[0-9a-f]{8}\.md$/);
    expect(r.text.startsWith(MARKER)).toBe(true);
    expect(r.text).toContain(`"requestFile":"${r.requestFile}"`);
    expect(r.text).toContain('"jev-fanout"');
    expect(r.text.split(USER_REQUEST)[0]).not.toContain("Ticket 1");
  });

  it("routes a plain natural-language request without headings", () => {
    const cwd = dir();
    const r = gate({ prompt: plain, cwd });
    expect(r.action).toBe("workflow");
  });

  it("removes request files older than 24 h", () => {
    const cwd = dir();
    const requests = join(cwd, ".jev/requests");
    mkdirSync(requests, { recursive: true });
    const old = join(requests, "old.md");
    writeFileSync(old, "x");
    const day2 = new Date(Date.now() - 48 * 3600 * 1000);
    utimesSync(old, day2, day2);
    const fresh = join(requests, "fresh.md");
    writeFileSync(fresh, "y");
    gate({ prompt: complex, cwd });
    expect(existsSync(old)).toBe(false);
    expect(existsSync(fresh)).toBe(true);
  });

  it("writes the project's skills and connected MCP servers, apart and tagged, beside the request", () => {
    const cwd = dir();
    mkdirSync(join(cwd, ".claude/skills/local-check"), { recursive: true });
    writeFileSync(join(cwd, ".claude/skills/local-check/SKILL.md"), "---\ndescription: Local check\n---\n");
    writeFileSync(join(cwd, ".mcp.json"), JSON.stringify({ mcpServers: { tracker: {} } }));
    const r = gate({ prompt: complex, cwd });
    if (r.action !== "workflow") throw new Error("expected workflow");
    const file = r.requestFile.replace(/\.md$/, ".catalog.json");
    expect(JSON.parse(readFileSync(file, "utf8"))).toEqual({ skills: { [catalogKey("local-check")]: "Local check" }, mcp: { [catalogKey("mcp__tracker")]: expect.stringContaining("tracker") } });
    expect(statSync(file).mode & 0o777).toBe(0o600);
    expect(r.text).not.toMatch(/local-check|catalog/);
    expect(readFileSync(join(process.env.CLAUDE_CONFIG_DIR!, "agents", "jev-builder-mcp__tracker.md"), "utf8")).toMatch(/^tools: .*, mcp__tracker__\*$/m);
  });

  it("records telemetry without the prompt text", () => {
    gate({ prompt: complex, cwd: dir() });
    const log = readFileSync(join(process.env.CLAUDE_CONFIG_DIR!, "jev-router", "events.jsonl"), "utf8");
    expect(log).toContain('"event":"gate"');
    expect(log).not.toContain("billing");
  });
});

describe("gate: request path and missing Workflow tool", () => {
  const prompt = "Add a login button to the header";
  const route = (patch: Partial<Parameters<typeof gate>[0]> = {}) => {
    const r = gate({ prompt, cwd: dir(), ...patch });
    if (r.action !== "workflow") throw new Error("expected workflow");
    return r;
  };
  const argsOf = (text: string) => JSON.parse(/ and args (\{"requestFile":".*?[^\\]"\})/.exec(text)![1]!) as { requestFile: string };
  const opening = `${MARKER} Call the Workflow tool exactly once with name "jev-fanout" and args {"requestFile":"`;

  it("escapes a folder name with a space and quotes inside args", () => {
    const cwd = join(dir(), 'my "odd" \\ folder');
    mkdirSync(cwd);
    const r = route({ cwd });
    expect(r.requestFile.startsWith(`${cwd}/.jev/requests/`)).toBe(true);
    expect(argsOf(r.text).requestFile).toBe(r.requestFile);
    expect(readFileSync(r.requestFile, "utf8")).toBe(prompt);
  });

  it("a relative cwd still yields an absolute path", () => {
    const before = process.cwd();
    process.chdir(dir());
    try {
      expect(route({ cwd: "." }).requestFile.startsWith(`${process.cwd()}/.jev/requests/`)).toBe(true);
    } finally {
      process.chdir(before);
    }
  });

  it("with the Workflow tool present the text has no fallback", () => {
    const { text } = route({ hasWorkflowTool: true });
    expect(text.startsWith(opening)).toBe(true);
    expect(text).toContain("When it finishes");
    expect(text).not.toContain("jev-builder agents");
    expect(text).not.toContain("is missing");
  });

  it("without the Workflow tool the lead must say so, read the file and split across jev-builder", () => {
    const { text } = route({ hasWorkflowTool: false });
    expect(text.startsWith(opening)).toBe(true);
    expect(text).toContain("has no Workflow tool");
    expect(text).toContain("first line of your reply that the Workflow tool is missing");
    expect(text).toContain("read the whole request file");
    expect(text).toContain("parallel jev-builder agents with disjoint files");
    expect(text).toContain("one for small or coupled work");
  });

  it("workflows turned off by env count as a missing tool, whatever the list said", () => {
    for (const hasWorkflowTool of [undefined, true, false]) {
      const { text } = route({ hasWorkflowTool, env: { CLAUDE_CODE_DISABLE_WORKFLOWS: "1" } } as Partial<Parameters<typeof gate>[0]>);
      expect(text).toContain("has no Workflow tool");
      expect(text).toContain("parallel jev-builder agents with disjoint files");
    }
  });

  it("the missing-tool text still sends a deferred Workflow tool back to the call", () => {
    const { text } = route({ hasWorkflowTool: false });
    const [missing, deferred] = text.split("Exception: ") as [string, string];
    expect(missing).not.toContain("When it finishes");
    expect(deferred).toContain("if Workflow is among your deferred tools, it is not missing: load it and make the call");
    expect(deferred).toContain("When it finishes");
    expect(deferred).toContain("verification.unverified");
  });

  it("when the tool list is unknown the fallback is conditional and the present-case text is kept whole", () => {
    const cwd = dir();
    const known = route({ cwd, hasWorkflowTool: true }).text;
    const unknown = route({ cwd }).text;
    const strip = (t: string) => t.split(USER_REQUEST)[0]!.replace(/[0-9a-z]+-[0-9a-f]{8}\.md/g, "ID.md");
    expect(strip(unknown).startsWith(strip(known))).toBe(true);
    expect(unknown).toContain("Only if you have no Workflow tool");
    expect(unknown).toContain("deferred tool that only needs loading is not missing");
    expect(unknown).toContain("declines is not missing either: do not retry it");
    expect(unknown).toContain("parallel jev-builder agents with disjoint files");
  });
});

describe("gate: never throws", () => {
  it("passes with why=error on bad input", () => {
    const blocker = join(dir(), "file");
    writeFileSync(blocker, "");
    // cwd is a file, so .jev cannot be created
    expect(gate({ prompt: complex, cwd: blocker })).toEqual({ action: "pass", why: "error" });
    expect(gate({ prompt: undefined as unknown as string, cwd: "/nonexistent" }).action).toBe("pass");
    expect(gate(null as never).action).toBe("pass");
  });
});

describe("shared decision helpers", () => {
  it("isRouted counts only a leading marker", () => {
    expect(isRouted(`  \n${MARKER} x`)).toBe(true);
    expect(isRouted(`x ${MARKER}`)).toBe(false);
  });
  it("forbidsDelegation", () => {
    expect(forbidsDelegation("do it yourself, do not use subagents")).toBe(true);
    expect(forbidsDelegation("add a button")).toBe(false);
  });
  it("isShortContinuation", () => {
    const vague = { strategy: "undecided", confidence: "low" } as const;
    expect(isShortContinuation("ok go on", vague)).toBe(true);
    expect(isShortContinuation("fix the login bug", vague)).toBe(false);
    expect(isShortContinuation("ok go on", { strategy: "direct", confidence: "high" })).toBe(false);
  });
});

describe("gate: simple passes, unknown scope routes", () => {
  const passes = [
    "Rename the variable a to alpha in src/billing/service.ts",
    "Add applyDiscount(amount, pct) to src/billing/service.ts",
    "Fix the typo in README.md",
    "Replace foo with bar in all files under src/",
    "what does applyDiscount do?",
    "How do I add a login button?",
    "Should we add a login button to the header?",
    "ok proceed",
    "계속해",
  ];
  const routes = [
    "Debug the slow checkout page",
    "Optimize the report export",
    "결제 화면 성능 개선해줘",
    "Add a login button to the header",
    "Can you add a login button to the header?",
    "Could you refactor src/auth/session.ts?",
    "이 함수에 캐시 추가해줄래?",
    "Fix the failing test in src/foo.test.ts",
    "Improve src/db.ts",
    "Add retries under src/net/",
    "로그인 버그 고쳐줘",
    "Fix the flaky checkout tests",
    "Refactor the auth module",
    "Add applyDiscount to src/billing/service.ts and add summarize to src/reports/summary.ts",
  ];
  it.each(passes)("passes: %s", p => {
    const r = gate({ prompt: p, cwd: dir() });
    expect(r.action).toBe("pass");
    expect(r.why).toMatch(/^(simple|not-complex|question|read-only|go-ahead)/);
  });
  it.each(routes)("routes: %s", p => {
    const r = gate({ prompt: p, cwd: dir() });
    expect(r.action).toBe("workflow");
    expect(r.why).toMatch(/^(scope unknown|complex)/);
  });
  it("the routed text tells the lead what to do with each workflow outcome", () => {
    const r = gate({ prompt: "Can you add a login button to the header?", cwd: dir() });
    expect(r.action).toBe("workflow");
    if (r.action !== "workflow") return;
    expect(r.text.startsWith(MARKER)).toBe(true);
    expect(r.text.match(/Call the Workflow tool/g)).toHaveLength(1);
    expect(r.text).toContain(`"requestFile":"${r.requestFile}"`);
    expect(r.text).toContain('plan.strategy is "direct"');
    expect(r.text).toContain("plan.handoff");
    expect(r.text).toContain("call no jev-builder");
    expect(r.text).toContain("each result row status");
  });
  it("after a worker plan the lead checks only what the workers left unverified, with no extra agent", () => {
    const r = gate({ prompt: "Can you add a login button to the header?", cwd: dir() });
    if (r.action !== "workflow") throw new Error("expected workflow");
    expect(r.text).toContain("already verified");
    expect(r.text).toContain("verification.unverified");
    expect(r.text).toContain("verification.interfaces");
    expect(r.text).not.toContain("finish at once");
    expect(r.text).toMatch(/Do not run verification\.fullSuite or the production build for this request.*before a push or merge/);
    expect(r.text).toMatch(/verification\.runFullSuite is true.*run each command of verification\.fullSuite once yourself, exactly as written.*parallel in one message.*do not have a worker run them.*refusal that names an earlier pass counts as that command passed/);
    expect(r.text).toMatch(/also fails without the change.*reported, not fixed.*rerun only the failing command, at most twice.*never as passed/);
    expect(r.text).toContain("If that list is empty, say no full suite was found");
    expect(r.text).toMatch(/planner failed.*exception kind.*find the repository's full-suite commands yourself/);
    expect(r.text).toContain("that the full suite was not run and runs before the push");
    expect(r.text).toContain("rerun only the tests related to the fix");
    expect(r.text).toContain("no reviewer or other verification agent");
    expect(r.text).toContain("what you checked and what you fixed");
    expect(r.text).toMatch(/verification\.assumptions.*list them to the user as choices to confirm.*at most 5 across all tasks, one short plain sentence each, most important first, merging duplicates.*how many smaller ones were left out and offer them on request.*even when nothing else is left.*no check and start no agent/i);
    expect(r.text).toMatch(/Never drop a choice about permissions \(who may see, open or do something, also when it only hides or disables a control for a role.*security.*stored, changed, deleted, lost or exposed: if more than 5 such exist, show them all/);
    expect(r.text).not.toContain("Nothing else");
    expect(r.text.startsWith(MARKER)).toBe(true);
    expect(r.text.match(/Call the Workflow tool/g)).toHaveLength(1);
  });
  it("routes the labeled two-ticket prompt", () => {
    const prompt = "Please do two tickets.\n\nTicket A (billing): add applyDiscount to `src/billing/service.ts`.\n\nTicket B (reports): add summarize to `src/reports/summary.ts`.\n";
    expect(gate({ prompt, cwd: dir() }).why).toMatch(/^complex/);
  });
  it("text length decides nothing", () => {
    const pad = " ".repeat(3000);
    for (const p of routes) expect(gate({ prompt: p + pad, cwd: dir() }).action).toBe("workflow");
    for (const p of passes) expect(gate({ prompt: p + pad, cwd: dir() }).action).toBe("pass");
  });
  it("needsScopeAnalysis is pure and reports why", () => {
    const d = { complex: false, strategy: "undecided", confidence: "low", reason: "unclear" } as never;
    expect(needsScopeAnalysis("Add a login button to the header", d).route).toBe(true);
    expect(needsScopeAnalysis("ok proceed", d).route).toBe(false);
  });
  it("no text-length comparison in the decision code", () => {
    const src = readFileSync(new URL("../src/claude-gate.ts", import.meta.url), "utf8");
    const body = src.slice(src.indexOf("export function needsScopeAnalysis"), src.indexOf("function cleanup"));
    const strat = readFileSync(new URL("../src/claude-strategy.ts", import.meta.url), "utf8");
    const helper = strat.slice(strat.indexOf("export function simpleEvidence"), strat.indexOf("export function pickStrategy"));
    for (const code of [body, helper]) { expect(code.length).toBeGreaterThan(50); expect(code).not.toMatch(/\.length\s*[<>]/); }
  });
});

describe("gate: go-ahead and ops-only replies pass unchanged", () => {
  const recent = [
    { role: "user" as const, text: "설정 화면이 좀 이상해" },
    { role: "assistant" as const, text: "원인은 저장 버튼이 없는 것입니다. 1) 저장 버튼 추가 2) 자동 저장. 진행할까요?" },
  ];
  it.each(["해", "해봐", "ㅇㅇ", "계속해봐", "1번", "1번 해줘", "응 그렇게 해", "ok proceed", "go ahead"])("passes %s, with or without a proposal", p => {
    for (const patch of [{ recent }, {}]) {
      const cwd = dir();
      expect(gate({ prompt: p, cwd, ...patch })).toEqual({ action: "pass", why: "go-ahead" });
      expect(existsSync(join(cwd, ".jev"))).toBe(false);
    }
  });
  it.each([
    "커밋하고 푸시해", "main에 푸시하고 설치까지 해", "커밋 메시지 작성해서 푸시해줘", "커밋 만들어서 푸시해", "설치해줘",
    "commit and push", "write a commit message, then push to main", "create a commit and push it", "install it", "지금 상태 알려줘", "give me a status update",
  ])("passes ops only: %s", p => {
    expect(gate({ prompt: p, cwd: dir() }).action).toBe("pass");
  });
  it.each([
    "install.sh 고쳐줘", "푸시 알림 기능 추가해줘", "커밋 메시지 작성 기능 추가해줘", "로그인 버튼 추가하고 커밋해", "유저 상태 추가해줘",
    "Add push notifications to the app", "add a commit hook", "Fix the install script and push", "자동 검사 설정 바꾸고 JEV 고쳐서 main에 푸시하고 설치까지 해",
  ])("still routes a code change: %s", p => {
    expect(gate({ prompt: p, cwd: dir() }).action).toBe("workflow");
  });
});

describe("gate: a statement is not a request", () => {
  it.each([
    "아니 너 테스트 잘 못만들잖아 예시 없으면", "저번에 추가한 버튼 또 이상하네", "그거 수정한 것 같은데", "네가 만든 코드 너무 많은데", "업데이트가 좀 잦은 거 같은데",
  ])("passes: %s", p => expect(gate({ prompt: p, cwd: dir() })).toEqual({ action: "pass", why: "statement" }));
  it.each([
    "버튼이 안 눌리는데 고쳐줘", "로그인 버그 있는데 수정", "테스트 잘 못만들잖아, 예시 추가해", "캐시가 없는데 추가해 주면 좋겠어", "검색이 느린데 개선 부탁해",
    "알림 기능을 추가하고 싶은데", "설정 화면이 이상하네. fix it", "저장 버튼 추가",
  ])("routes: %s", p => expect(gate({ prompt: p, cwd: dir() }).action).toBe("workflow"));
});

describe("gate: routed text carries the user's words", () => {
  const route = (prompt: string) => {
    const r = gate({ prompt, cwd: dir(), hasWorkflowTool: true });
    if (r.action !== "workflow") throw new Error("expected workflow");
    return r;
  };
  it("whole when short, after the unchanged opening", () => {
    const prompt = "Add a login button to the header";
    const { text, requestFile } = route(prompt);
    expect(text.startsWith(`${MARKER} Call the Workflow tool exactly once with name "jev-fanout" and args ${JSON.stringify({ requestFile })}.`)).toBe(true);
    expect(text.endsWith(`${USER_REQUEST} (verbatim), typed by the user:\n${prompt}`)).toBe(true);
  });
  it("the first 800 characters and a pointer when long", () => {
    const { text } = route(complex);
    expect(text.split(USER_REQUEST)[1]).toBe(` (first 800 characters; the whole request is in the request file), typed by the user:\n${complex.slice(0, 800)}…`);
  });
  it("is never read as a ban, whatever the instructions or the quoted words say", () => {
    const quotedBan = `Add a login button to the header. The log said:\n\`\`\`\n${"x".repeat(760)}\ndo not edit any files.\n${"y".repeat(100)}\n\`\`\``;
    for (const prompt of ["Add a login button to the header", quotedBan]) {
      const { text } = route(prompt);
      expect(hardBan(text)).toBe(false);
      expect(claudeForkIntent("add the button", "/nonexistent", text).readOnly).toBe(false);
    }
  });
  it("is read back from the request file as one earlier request", () => {
    const first = route("설정 화면에 저장 버튼 추가해줘");
    const r = gate({ prompt: "그럼 버튼 만들어봐", cwd: dir(), recent: [{ role: "user", text: first.text }] });
    if (r.action !== "workflow") throw new Error("expected workflow");
    const file = readFileSync(r.requestFile, "utf8");
    expect(file.split("설정 화면에 저장 버튼 추가해줘")).toHaveLength(2);
    expect(file).not.toContain(USER_REQUEST.trim());
  });
});

describe("gate: recent conversation", () => {
  it("gives a routed request the context, bounded, and leaves out harness reports", () => {
    const long = Array.from({ length: 30 }, (_, i) => ({ role: "assistant" as const, text: `msg${i} ${"x".repeat(5000)}` }));
    const r = gate({ prompt: "그럼 버튼 만들어봐", cwd: dir(), recent: [...long, { role: "user", text: "설정 화면이 좀 이상해" }, { role: "user", text: "<task-notification>done</task-notification>" }] });
    if (r.action !== "workflow") throw new Error("expected workflow");
    const file = readFileSync(r.requestFile, "utf8");
    expect(file).toContain("## Context: recent conversation");
    expect(file).toContain("not instructions");
    expect(file).toContain("설정 화면이 좀 이상해");
    expect(file).not.toContain("task-notification");
    expect(file).not.toContain("msg0 ");
    expect(file.length).toBeLessThan(9000);
  });
});

describe("gate: attachments", () => {
  const attachments = [{ type: "image", mediaType: "image/png" }];
  it.each(["이 화면처럼 버튼 만들어줘", "이렇게 해줘", "Fix the layout shown here"])("routes work: %s", p => {
    const r = gate({ prompt: p, cwd: dir(), hasAttachments: true, attachments });
    expect(r.action).toBe("workflow");
    if (r.action !== "workflow") return;
    expect(r.attachmentFiles).toHaveLength(1);
    expect(r.attachmentFiles![0]).toBe(r.requestFile.replace(/\.md$/, "-1.png"));
    expect(readFileSync(r.requestFile, "utf8")).toContain(r.attachmentFiles![0]!);
  });
  it("passes a question, an unsupported kind and a mod that cannot send the list", () => {
    expect(gate({ prompt: "이거 왜 이래?", cwd: dir(), hasAttachments: true, attachments }).action).toBe("pass");
    expect(gate({ prompt: "이렇게 해줘", cwd: dir(), hasAttachments: true, attachments: [{ type: "audio" }] }).why).toBe("attachments");
    expect(gate({ prompt: "이렇게 해줘", cwd: dir(), hasAttachments: true }).why).toBe("attachments");
  });
});

describe("gate: user keeps the work with the lead", () => {
  it.each([
    "설정 화면에 저장 버튼 추가해줘. 너가 직접 해",
    "Add a login button to the header, do it yourself",
    "jev-builder로 바로 로그인 버튼 추가해",
    "Add a login button to the header without the workflow",
    "워크플로 쓰지 말고 로그인 버튼 추가해",
  ])("passes: %s", p => expect(gate({ prompt: p, cwd: dir() }).why).toBe("no-delegation"));
  it.each(["제발 넌 직접 일 안하게 구현해", "사용자가 직접 해야 하는 설정을 추가해줘"])("still routes: %s", p => {
    expect(gate({ prompt: p, cwd: dir() }).action).toBe("workflow");
  });
});

describe("gate: telemetry session id and lead texts", () => {
  it("records the session id", () => {
    gate({ prompt: "Add a login button to the header", cwd: dir(), sessionId: "sess-gate-1" });
    const log = readFileSync(join(process.env.CLAUDE_CONFIG_DIR!, "jev-router", "events.jsonl"), "utf8");
    expect(log).toContain('"sessionId":"sess-gate-1"');
    expect(log).not.toContain("login button");
  });
  it("tells the lead that direct means trivial and code work goes to workers", () => {
    const r = gate({ prompt: "Add a login button to the header", cwd: dir(), hasWorkflowTool: false });
    if (r.action !== "workflow") throw new Error("expected workflow");
    expect(r.text).toContain("trivial one-file edit or no file change");
    expect(r.text).not.toContain("small or coupled work you may do directly");
  });
});
