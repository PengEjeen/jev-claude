import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { readPlanState, savePlan } from "../src/claude-plan-state.ts";
import { MARKER } from "../src/claude-gate.ts";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-hookplan-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
process.env.CLAUDE_CONFIG_DIR = temp;
const env = { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "none", JEV_CODEX_DISABLED: "1" };

const hook = (prompt: string, session: string): string => {
  const out = execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], {
    cwd: root, env, input: JSON.stringify({ prompt, cwd: temp, session_id: session }), stdio: ["pipe", "pipe", "ignore"],
  }).toString();
  return out ? JSON.parse(out).hookSpecificOutput.additionalContext : "";
};
const ticket = (id: string, path: string) =>
  `## Ticket ${id}. Module ${id}: feature ${id}\nImplement the ${id} feature. Add \`POST /api/projects/{pid}/${path}\` that validates the body, returns 200 with the saved object and 400 with a detail message otherwise. `
  + `Create the model and the service in \`backend/${path}/api.py\`, and add the page \`frontend/src/${path}/Page.tsx\` with a loading state, an empty state and an error state. `
  + `Every response uses the shared error shape, a user outside the project gets 404, a user without the role gets 403, and the list is ordered by id so that the tests can compare it exactly.\n`;
const spec = "This repository has several modules. Implement the tickets below.\n\n" + ticket("A", "edms") + ticket("B", "schedule") + ticket("C", "safety")
  + "## Compatibility\nExisting endpoints keep working and the existing tests keep passing.\n";
const needs = (s: string) => readPlanState(s)?.needsPlan;
const plan = { id: "p1", strategy: "direct" as const, reason: "x", tasks: [], createdAt: 1, origin: "lead" as const };

describe("prompt hook plan state", () => {
  it("a structured multi-area spec needs a plan, with one compact instruction within budget", () => {
    const ctx = hook(spec, "p1");
    expect(needs("p1")).toBe(true);
    expect(ctx).toContain("bin/jev-plan' direct");
    expect(ctx).toContain("register --file .jev-plan.json --session p1");
    expect(ctx).not.toContain("JEV_PLAN_EOF");
    expect(ctx).toContain("Workers must not share files");
    expect(ctx.length).toBeLessThanOrEqual(1800);
    const rows = readFileSync(join(temp, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
    expect(rows.filter(r => r.event === "route_context" && r.sessionId === "p1").at(-1)).toMatchObject({ complex: true, needsPlan: true });
  });
  it("small requests, questions, read-only turns and a delegation ban need no plan and keep the old policy text", () => {
    const small = hook("Rename foo to bar in utils.ts", "p2");
    expect(needs("p2")).toBe(false);
    expect(small).toContain("Workers must not share files");
    expect(small).not.toContain("jev-plan");
    hook("How does the retry in the HTTP client work and why add it?", "p3");
    expect(needs("p3")).toBe(false);
    hook("Do not modify any files, only review this: " + spec, "p4");
    expect(needs("p4")).toBe(false);
    hook(spec + "\nDo not use subagents or delegate anything, do it yourself.", "p5");
    expect(needs("p5")).toBe(false);
  });
  it("a short continuation keeps the earlier state; a small prompt keeps a saved plan", () => {
    hook(spec, "p6");
    hook("ok go on", "p6");
    expect(needs("p6")).toBe(true);
    savePlan("p6", temp, plan);
    hook("Rename foo to bar in utils.ts", "p6");
    expect(readPlanState("p6")?.plan?.id).toBe("p1");
    hook("ok go on", "p6");
    expect(readPlanState("p6")?.plan?.id).toBe("p1");
  });
  it("a routed prompt (leading marker) needs no plan, injects nothing and records routed:true once", () => {
    const text = `${MARKER} Call the Workflow tool exactly once with name "jev-fanout".`;
    expect(hook(`  \n${text}`, "r1")).toBe("");
    expect(needs("r1")).toBe(false);
    const rows = readFileSync(join(temp, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
    const mine = rows.filter(r => r.event === "route_context" && r.sessionId === "r1");
    expect(mine).toHaveLength(1);
    expect(mine[0]).toMatchObject({ routed: true, needsPlan: false });
  });
  it("a marker in the middle of a prompt does not route; an ordinary complex prompt keeps the old plan path", () => {
    const ctx = hook(`${spec}\n${MARKER}`, "r2");
    expect(needs("r2")).toBe(true);
    expect(ctx).toContain("register --file .jev-plan.json --session r2");
  });
});
