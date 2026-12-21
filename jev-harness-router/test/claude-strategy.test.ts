import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { loadStrategy, pickStrategy, saveStrategy, strategyLine } from "../src/claude-strategy.ts";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-strategy-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
process.env.CLAUDE_CONFIG_DIR = temp;
const env = { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "none", JEV_CODEX_DISABLED: "1" };
const hook = (prompt: string, session = "s1"): string => JSON.parse(execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], {
  cwd: root, env, input: JSON.stringify({ prompt, cwd: temp, session_id: session }), stdio: ["pipe", "pipe", "ignore"],
}).toString()).hookSpecificOutput.additionalContext;

const many = Array.from({ length: 12 }, (_, i) => `${i + 1}. convert module m${i}`).join("\n");
const cases: [string, string, "high" | "low", boolean?][] = [
  ["Rename the variable foo to bar in utils.ts", "direct", "high"],
  ["오타 하나 고쳐줘", "direct", "high"],
  ["What does the retry option do?", "direct", "high"],
  ["이 함수는 왜 느려?", "direct", "high"],
  ["Do these:\n1. add a login form\n2. add a logout button\n3. add a profile page", "parallel", "high"],
  ["- API 문서 작성\n- 테스트 추가", "parallel", "high"],
  ["Add the cache layer, update the README, and write the changelog entry", "parallel", "low"],
  ["Convert 30 files from CommonJS to ESM", "parallel", "high", true],
  [many, "parallel", "high", true],
  ["First write the schema, then generate the client from it", "pipeline", "high"],
  ["먼저 스키마를 정리하고 그다음 마이그레이션을 작성해줘", "pipeline", "high"],
  ["Investigate why the build is slow across the monorepo packages", "delegate", "high"],
  ["전체 인증 흐름을 분석해줘", "delegate", "high"],
  ["Implement a retry in the HTTP client", "direct", "low"],
  ["Refactor the billing module so that invoices and refunds share one pricing path while keeping the public API stable for all callers in the repository", "direct", "low"],
];

describe("pickStrategy", () => {
  it.each(cases)("%s", (prompt, strategy, confidence, workflow) => {
    const r = pickStrategy(prompt);
    expect([r.strategy, r.confidence, r.workflow]).toEqual([strategy, confidence, workflow ?? false]);
    if (strategy === "parallel" && confidence === "high" && !workflow) expect(r.pieces.length).toBeGreaterThanOrEqual(2);
  });

  it("read-only is direct with high confidence", () => {
    expect(pickStrategy("1. look at a\n2. look at b", { readOnly: true })).toMatchObject({ strategy: "direct", confidence: "high" });
  });
});

describe("pickStrategy confidence", () => {
  it.each(["ㅇㅇ", "진행해", "계속해", "그렇게 해줘", "yes, go ahead", "수정해줘", "fix the flaky login test", "로그인 버그 고쳐줘",
    "rewrite the payment service to use the new SDK", "Make the app faster"])("low: %s", prompt => {
    expect(pickStrategy(prompt)).toMatchObject({ strategy: "direct", confidence: "low" });
  });
  it.each(["rename foo to bar in utils.ts", "fix the typo in README", "README 오타 수정"])("high: %s", prompt => {
    expect(pickStrategy(prompt)).toMatchObject({ strategy: "direct", confidence: "high" });
  });
  it("does not split one noun phrase and cleans pipeline pieces", () => {
    expect(pickStrategy("fix the bug in the add and remove buttons").strategy).not.toBe("parallel");
    expect(pickStrategy("Update the README and then commit")).toMatchObject({ strategy: "pipeline", pieces: ["Update the README", "commit"] });
  });
  it("low confidence never emits a strategy line", () => {
    expect(strategyLine(pickStrategy("Add the cache layer, update the README, and write the changelog entry"))).toBeUndefined();
    expect(strategyLine(pickStrategy("ㅇㅇ"))).toBeUndefined();
  });
});

describe("saved strategy", () => {
  it("round-trips and rejects bad session ids", () => {
    const r = pickStrategy("- one task\n- two task");
    saveStrategy("sess-1", r);
    expect(loadStrategy("sess-1")).toMatchObject(r);
    saveStrategy("../evil", r);
    saveStrategy("unknown", r);
    expect(loadStrategy("../evil")).toBeUndefined();
    expect(loadStrategy("unknown")).toBeUndefined();
    expect(loadStrategy("nobody")).toBeUndefined();
  });
});

describe("hook", () => {
  it("replaces the generic paragraph with one strategy line within budget", () => {
    const ctx = hook("Do these:\n- add a login form\n- add a logout button\n- add a profile page", "h1");
    expect(ctx).toContain('Strategy: parallel via workflow, 3 pieces');
    expect(ctx).toContain('Workflow({name:"jev-fanout"');
    expect(ctx).not.toContain("Probe first");
    expect(ctx.length).toBeLessThanOrEqual(1350);
    expect(ctx).toContain("ask the user before using worktree isolation");
    const two = hook("Do these:\n- add a login form\n- add a logout button", "h2");
    expect(two).toContain("Strategy: parallel, 2 pieces");
    expect(hook("먼저 스키마를 정리하고 그다음 마이그레이션을 작성해줘", "h3")).toContain("Strategy: pipeline");
    expect(hook("Rename the variable foo to bar in utils.ts", "h4")).toContain("Strategy: direct, do not call agents.");
    expect(hook("What does the retry option do?", "h5").length).toBeLessThanOrEqual(450);
    const rows = readFileSync(join(temp, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
    expect(rows.filter(r => r.event === "route_context" && r.sessionId === "h1").at(-1).strategy).toBe("parallel/high");
    expect(loadStrategy("h1")?.strategy).toBe("parallel");
  });

  it("keeps the generic paragraph when unsure", () => {
    const ctx = hook("Implement a retry in the HTTP client", "h6");
    expect(ctx).toContain("Probe first");
    expect(ctx).not.toContain("Strategy:");
  });
});

describe("jev-fanout workflow", () => {
  const src = readFileSync(join(root, "workflows", "jev-fanout.js"), "utf8");
  it("has pure meta first and no forbidden APIs", () => {
    expect(src.startsWith("export const meta = {")).toBe(true);
    expect(src).toContain("name: 'jev-fanout'");
    expect(src).toContain("description:");
    expect(src).toContain("phases:");
    expect(src).not.toMatch(/Date\.now|Math\.random|new Date\(\)/);
    for (const api of ["agent(", "parallel(", "args"]) expect(src).toContain(api);
  });
  it("parses as an async function body", () => {
    // meta export is a plain statement once `export ` is dropped; the body awaits and returns at top level.
    const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
    expect(() => new AsyncFunction("args", "agent", "parallel", "log", src.replace("export const", "const"))).not.toThrow();
  });
  it("validates args and runs pieces", async () => {
    const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
    const body = src.replace("export const", "const");
    const run = (args: unknown, order: string[] = []) => new AsyncFunction("args", "agent", "parallel", "log", body)(
      args, async (p: string, o: { label: string }) => { order.push(o.label); return `r:${o.label}:${p.includes("previous") ? "chained" : "alone"}`; },
      (thunks: (() => Promise<unknown>)[]) => Promise.all(thunks.map(t => t())), () => {});
    await expect(run({ mode: "pipeline", pieces: [] })).rejects.toThrow("non-empty");
    await expect(run({ mode: "x", pieces: [{ title: "a", prompt: "p" }] })).rejects.toThrow("mode");
    const piece = (t: string) => ({ title: t, prompt: "do " + t, files: ["f.ts"] });
    expect(await run({ mode: "parallel", pieces: [piece("a"), piece("b")] })).toEqual([{ title: "a", result: "r:a:alone" }, { title: "b", result: "r:b:alone" }]);
    expect((await run({ mode: "pipeline", pieces: [piece("a"), piece("b")] }))[1].result).toBe("r:b:chained");
  });
});
