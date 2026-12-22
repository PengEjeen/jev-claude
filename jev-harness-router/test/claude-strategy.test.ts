import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { pickStrategy, strategyLine } from "../src/claude-strategy.ts";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-strategy-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
process.env.CLAUDE_CONFIG_DIR = temp;
const env = { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "none", JEV_CODEX_DISABLED: "1" };
const hook = (prompt: string, session = "s1"): string => JSON.parse(execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], {
  cwd: root, env, input: JSON.stringify({ prompt, cwd: temp, session_id: session }), stdio: ["pipe", "pipe", "ignore"],
}).toString()).hookSpecificOutput.additionalContext;

const many = Array.from({ length: 12 }, (_, i) => `${i + 1}. convert module m${i}`).join("\n");
const spec = readFileSync(new URL("./fixtures/pasted-spec.md", import.meta.url), "utf8");
const cases: [string, string, "high" | "low", boolean?][] = [
  ["Rename the variable foo to bar in utils.ts", "direct", "high"],
  ["오타 하나 고쳐줘", "direct", "high"],
  ["What does the retry option do?", "direct", "high"],
  ["이 함수는 왜 느려?", "direct", "high"],
  // independent, sizeable pieces
  ["Do these:\n1. add a login form in login.tsx\n2. add a logout button in logout.tsx\n3. add a profile page in profile.tsx", "parallel", "high"],
  ["- docs/api.md 문서 작성\n- test/api.test.ts 테스트 추가", "parallel", "high"],
  // items without their own files, or building on each other: not parallel
  ["Do these:\n1. add a login form\n2. add a logout button\n3. add a profile page", "undecided", "low"],
  ["1. Create the DB schema\n2. Build the API on top of the schema\n3. Write the UI that calls the API", "pipeline", "high"],
  ["1. Design the DB schema\n2. Implement the repository layer using that schema\n3. Expose it via REST", "pipeline", "high"],
  ["1. 스키마 마이그레이션 작성\n2. 그 스키마를 쓰는 API 수정", "pipeline", "high"],
  // one named file is not a tiny edit
  ["Add OAuth to src/app.ts", "undecided", "low"],
  ["Add input validation to src/api.ts", "undecided", "low"],
  ["Add caching to the user lookup in src/db.ts", "undecided", "low"],
  ["Write a CSV exporter in lib/export.py", "undecided", "low"],
  ["e.g. add a retry wrapper", "undecided", "low"],
  // sequence words or dependent steps win over the list
  ["Do these in order:\n1. write the schema\n2. then generate the client from it", "pipeline", "high"],
  ["1. 먼저 스키마를 정리\n2. 그다음 마이그레이션 작성", "pipeline", "high"],
  ["1. export the data\n2. using the output of step 1, build the report", "pipeline", "high"],
  ["First write the schema, then generate the client from it", "pipeline", "high"],
  ["먼저 스키마를 정리하고 그다음 마이그레이션을 작성해줘", "pipeline", "high"],
  // same edit in many places: script, not agents
  ["Convert 30 files from CommonJS to ESM", "direct", "high"],
  ["Rename getUser to fetchUser everywhere", "direct", "high"],
  ["모든 파일에서 foo를 bar로 일괄 변경해줘", "direct", "high"],
  [many, "direct", "high"],
  // investigation without edits: delegate when broad
  ["Investigate why the build is slow across the monorepo packages", "delegate", "high"],
  ["전체 인증 흐름을 분석해줘", "delegate", "high"],
  // unclear, overlapping or pasted: no decision
  ["Implement a retry in the HTTP client", "undecided", "low"],
  ["Add the cache layer, update the README, and write the changelog entry", "undecided", "low"],
  ["- change parser.ts to accept dates\n- add tests for parser.ts dates", "undecided", "low"],
  ["Refactor the billing module so that invoices and refunds share one pricing path while keeping the public API stable for all callers in the repository", "undecided", "low"],
  [spec, "undecided", "low"],
  [`${spec}\n${spec}\n${spec}\nplease do the above`, "undecided", "low"],
];

describe("pickStrategy", () => {
  it.each(cases)("%s", (prompt, strategy, confidence, workflow) => {
    const r = pickStrategy(prompt);
    expect([r.strategy, r.confidence, r.workflow]).toEqual([strategy, confidence, workflow ?? false]);
    if (strategy === "parallel" || strategy === "pipeline") expect(r.pieces.length).toBeGreaterThanOrEqual(2);
  });

  it("pasted document yields no pieces", () => {
    expect(pickStrategy(spec)).toMatchObject({ strategy: "undecided", pieces: [] });
  });

  it("a read-only investigation can be delegated; a read-only question is direct", () => {
    expect(pickStrategy("Analyze how auth works across all modules", { readOnly: true }).strategy).toBe("delegate");
    expect(pickStrategy("What does the retry option do?", { readOnly: true }).strategy).toBe("direct");
    expect(pickStrategy("look at a and b", { readOnly: true }).strategy).toBe("undecided");
  });

  it("twelve different items are a parallel workflow", () => {
    const items = Array.from({ length: 12 }, (_, i) => `${i + 1}. ${["add", "write", "fix"][i % 3]} the m${i} report in r${i}.ts`).join("\n");
    expect(pickStrategy(items)).toMatchObject({ strategy: "parallel", workflow: true });
  });
});

describe("pickStrategy confidence", () => {
  it.each(["ㅇㅇ", "진행해", "계속해", "그렇게 해줘", "yes, go ahead", "수정해줘", "fix the flaky login test", "로그인 버그 고쳐줘",
    "rewrite the payment service to use the new SDK", "Make the app faster"])("undecided: %s", prompt => {
    expect(pickStrategy(prompt)).toMatchObject({ strategy: "undecided", confidence: "low" });
  });
  it.each(["rename foo to bar in utils.ts", "fix the typo in README", "README 오타 수정"])("high: %s", prompt => {
    expect(pickStrategy(prompt)).toMatchObject({ strategy: "direct", confidence: "high" });
  });
  it("does not split one noun phrase and cleans pipeline pieces", () => {
    expect(pickStrategy("fix the bug in the add and remove buttons").strategy).not.toBe("parallel");
    expect(pickStrategy("Update the README and then commit")).toMatchObject({ strategy: "pipeline", pieces: ["Update the README", "commit"] });
  });
  it("an undecided result never emits a strategy line", () => {
    expect(strategyLine(pickStrategy("Add the cache layer, update the README, and write the changelog entry"))).toBeUndefined();
    expect(strategyLine(pickStrategy(spec))).toBeUndefined();
  });
});

describe("no direct guard", () => {
  it("the strategy module exports no guard, claim or saved verdict", async () => {
    const mod = await import("../src/claude-strategy.ts");
    expect(Object.keys(mod).sort()).toEqual(["pickStrategy", "strategyLine"]);
  });
});

describe("hook", () => {
  it("replaces the generic paragraph with one strategy line within budget", () => {
    const ctx = hook("Do these:\n- add a login form in login.tsx\n- add a logout button in logout.tsx\n- add a profile page in profile.tsx", "h1");
    expect(ctx).toContain('Strategy: parallel via workflow, 3 pieces');
    expect(ctx).toContain('Workflow({name:"jev-fanout"');
    expect(ctx).not.toContain("Probe first");
    expect(ctx.length).toBeLessThanOrEqual(1350);
    expect(ctx).toContain("ask the user before using worktree isolation");
    const two = hook("Do these:\n- add a login form in login.tsx\n- add a logout button in logout.tsx", "h2");
    expect(two).toContain("Strategy: parallel, 2 pieces");
    expect(hook("먼저 스키마를 정리하고 그다음 마이그레이션을 작성해줘", "h3")).toContain("Strategy: pipeline");
    expect(hook("Rename the variable foo to bar in utils.ts", "h4")).toContain("Strategy: direct, do not call agents.");
    expect(hook("What does the retry option do?", "h5").length).toBeLessThanOrEqual(450);
    const rows = readFileSync(join(temp, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
    expect(rows.filter(r => r.event === "route_context" && r.sessionId === "h1").at(-1).strategy).toBe("parallel/high");
  });

  it("keeps one short probe line when undecided", () => {
    const ctx = hook("Implement a retry in the HTTP client", "h6");
    expect(ctx).toContain("Probe first");
    expect(ctx).not.toContain("Strategy:");
    expect(ctx).not.toContain("via workflow");
  });

  it("decides nothing for a pasted spec", () => {
    const ctx = hook(`${spec}\n${spec}`, "h7");
    expect(ctx).not.toContain("Strategy:");
    expect(ctx).not.toMatch(/\d+ pieces/);
    expect(ctx).not.toContain("systematic-debugging");
    expect(ctx.length).toBeLessThanOrEqual(1800);
  });

  it("direct recommends no agent and does not repeat the skill or MCP text", () => {
    const ctx = hook("Rename the variable foo to bar in utils.ts", "h8");
    expect(ctx).not.toMatch(/Plugin subagent|SELF-ROUTING|prefer the installed subagent|jev-explorer|jev-builder/);
    expect(ctx).toContain("Agent: lead");
    const lines = ctx.split("\n");
    expect(new Set(lines).size).toBe(lines.length);
    expect(ctx.match(/MCP servers/g)?.length ?? 0).toBeLessThanOrEqual(1);
    expect(ctx).not.toContain("Installed MCP servers");
    expect(ctx).not.toContain("Required: before other work");
  });

  it("states reviewer need by risk, never by size", () => {
    const ctx = hook("Implement a retry in the HTTP client", "h9");
    expect(ctx).toContain("jev-reviewer only when independent review is needed");
    expect(ctx).toContain("never to repeat tests already run");
    expect(ctx).toContain('"review skipped: <reason>"');
    expect(ctx).not.toMatch(/many files|large diff/);
  });
});

// A sizeable ticket that names its own code and says what to build.
const ticket = (id: string, path: string, extra = "") =>
  `## Ticket ${id}. Module ${id}: feature ${id}\nImplement the ${id} feature. Add \`POST /api/projects/{pid}/${path}\` that validates the body, returns 200 with the saved object and 400 with a detail message otherwise. `
  + `Create the model and the service in \`backend/${path}/api.py\`, and add the page \`frontend/src/${path}/Page.tsx\` with a loading state, an empty state and an error state. `
  + `Every response uses the shared error shape, a user outside the project gets 404, a user without the role gets 403, and the list is ordered by id so that the tests can compare it exactly. `
  + `The page reloads its list after every successful change and shows the server's message when a request fails. ${extra}\n`;
const tail = "## Compatibility\nExisting endpoints keep working and the existing tests keep passing.\n";
const intro = "This repository has several modules. Implement the tickets below.\n\n";

describe("structured specs", () => {
  it("independent areas become a parallel candidate, never a forced split", () => {
    const r = pickStrategy(intro + ticket("A", "edms") + ticket("B", "schedule") + ticket("C", "safety") + tail);
    expect(r).toMatchObject({ strategy: "parallel", confidence: "low", workflow: false });
    expect(r.pieces).toHaveLength(3);
    const line = strategyLine(r) ?? "";
    expect(line).toContain("parallel candidate, 3 areas");
    expect(line).toContain("Read each area's code first");
    expect(line).toContain("do it directly");
    expect(line).toContain("jev-fanout");
    expect(strategyLine(pickStrategy(intro + ticket("A", "edms") + ticket("B", "schedule") + tail))).not.toContain("jev-fanout");
  });

  it("generic sections are not work areas", () => {
    const r = pickStrategy(intro + ticket("A", "edms") + ticket("B", "schedule") + tail);
    expect(r.pieces.join(" ")).not.toContain("Compatibility");
    expect(pickStrategy(intro + ticket("A", "edms") + tail).strategy).toBe("undecided");
  });

  it("an area that names another's label, or says it depends on something, makes a pipeline", () => {
    const cross = pickStrategy(intro + ticket("A", "edms") + ticket("B", "schedule", "Use the export created in Ticket A.") + tail);
    expect(cross).toMatchObject({ strategy: "pipeline", confidence: "high" });
    expect(cross.reason).toContain("after");
    expect(pickStrategy(intro + ticket("A", "edms") + ticket("B", "schedule", "This depends on the first area being done.") + tail).strategy).toBe("pipeline");
  });

  it("areas that edit the same files are direct", () => {
    const shared = "Both change `backend/core/settings.py`.";
    expect(pickStrategy(intro + ticket("A", "edms", shared) + ticket("B", "schedule", shared) + tail)).toMatchObject({ strategy: "direct", confidence: "high" });
  });

  it("small areas are direct", () => {
    const small = (id: string, path: string) => `## Ticket ${id}\nAdd \`backend/${path}/api.py\` with one endpoint that returns the saved object, and a test for it. Add the page \`frontend/src/${path}/Page.tsx\` that lists the objects and shows an error message when the request fails, nothing else is needed here at all. The list is ordered by id and the page reloads it after each change.\n`;
    const text = intro + small("A", "edms") + small("B", "schedule");
    expect(pickStrategy(text)).toMatchObject({ strategy: "direct", confidence: "high", reason: "small areas" });
    expect(strategyLine(pickStrategy(text))).toBe("Strategy: direct, do not call agents.");
  });

  it("reference material and prose-only sections decide nothing", () => {
    expect(pickStrategy("# Notes\nThe retry module backs off exponentially.\n\n## Details\nThe timeout is thirty seconds by default and the jitter is ten percent of the delay for every attempt made so far.\n").reason).toBe("reference material");
    const prose = (id: string) => `## Ticket ${id}\nImplement something useful for the users so that the whole thing becomes nicer and easier to work with over the next few weeks, without naming any code at all, which keeps this section free of paths and files.\n`;
    expect(pickStrategy(intro + prose("A") + prose("B"))).toMatchObject({ strategy: "undecided", pieces: [] });
  });

  it("a pasted spec of directives still decides nothing", () => {
    expect(pickStrategy(spec)).toMatchObject({ strategy: "undecided", confidence: "low", pieces: [] });
  });

  const real = fileURLToPath(new URL("../../eval/local/tasks-pmis/pmis-release-sprint/prompt.md", import.meta.url));
  it.skipIf(!existsSync(real))("the four-ticket PMIS evaluation prompt is a parallel candidate", () => {
    const text = readFileSync(real, "utf8");
    expect(text.length).toBeGreaterThan(10000);
    const r = pickStrategy(text);
    expect(r).toMatchObject({ strategy: "parallel", confidence: "low", shared: [] });
    expect(r.pieces).toHaveLength(4);
  });

  it("the hook injects the candidate line, logs it, and still allows direct work", () => {
    const ctx = hook(intro + ticket("A", "edms") + ticket("B", "schedule") + ticket("C", "safety") + tail, "h10");
    expect(ctx).toContain("Strategy: parallel candidate, 3 areas");
    expect(ctx).not.toContain("Probe first");
    expect(ctx.length).toBeLessThanOrEqual(1800);
    const rows = readFileSync(join(temp, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
    expect(rows.filter(r => r.event === "route_context" && r.sessionId === "h10").at(-1).strategy).toBe("parallel/low");
  });
});

describe("plan tasks and complex", () => {
  const three = intro + ticket("A", "edms") + ticket("B", "schedule", "Use the export created in Ticket A.") + ticket("C", "safety", "Users may delete a record only with the permission check.") + tail;
  it("keeps each area as a structured task", () => {
    const r = pickStrategy(three);
    const [a, b, c] = r.tasks ?? [];
    expect(r.tasks).toHaveLength(3);
    expect(r.pieces).toHaveLength(3);
    expect(a).toMatchObject({ id: "ticket-a", files: [], dependsOn: [], readOnly: false, agent: "jev-builder", owner: "worker", risk: "low" });
    expect(a?.requirement).toBe(three.slice(three.indexOf("## Ticket A"), three.indexOf("## Ticket B")).replace(/^.*\n/, "").trim());
    expect(a?.expectedFiles).toEqual(expect.arrayContaining(["backend/edms/api.py", "frontend/src/edms/Page.tsx"]));
    expect(b?.dependsOn).toEqual(["ticket-a"]);
    expect(c?.risk).toBe("high");
    expect(a?.difficulty).toMatch(/medium|high/);
  });
  it("complex matrix", () => {
    const nl = "Please make the checkout flow better for returning customers. ".repeat(14);
    expect(pickStrategy("Rename foo to bar in utils.ts").complex).toBe(false);
    expect(pickStrategy("How does the retry in the HTTP client work and why add it?").complex).toBe(false);
    expect(pickStrategy(three, { readOnly: true }).complex).toBe(false);
    expect(pickStrategy(three).complex).toBe(true);
    const n = pickStrategy(`Implement ${nl}`);
    expect(n.complex).toBe(true);
    expect(n.tasks).toBeUndefined();
    expect(pickStrategy("Convert 30 files from CommonJS to ESM").complex).toBe(false);
    expect(pickStrategy("Implement a retry in the HTTP client").complex).toBe(false);
  });
  const real = fileURLToPath(new URL("../../eval/local/tasks-pmis/pmis-release-sprint/prompt.md", import.meta.url));
  it.skipIf(!existsSync(real))("the real evaluation prompt gives four tasks", () => {
    const r = pickStrategy(readFileSync(real, "utf8"));
    expect(r.complex).toBe(true);
    expect(r.tasks).toHaveLength(4);
    for (const t of r.tasks ?? []) { expect(t.requirement.length).toBeGreaterThan(500); expect(t.expectedFiles.length).toBeGreaterThan(0); }
  });
});
