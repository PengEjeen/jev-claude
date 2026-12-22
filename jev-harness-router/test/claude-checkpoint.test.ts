import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { beginPlanTurn, savePlan } from "../src/claude-plan-state.ts";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-ckpt-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
process.env.CLAUDE_CONFIG_DIR = join(temp, "cfg");
const env = { ...process.env, CLAUDE_CONFIG_DIR: join(temp, "cfg"), HOME: temp };
const cwd = join(temp, "work");

function run(input: unknown, extra: Record<string, string> = {}): string {
  return execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-checkpoint.ts"], {
    cwd: root, env: { ...env, ...extra }, input: typeof input === "string" ? input : JSON.stringify(input), stdio: ["pipe", "pipe", "ignore"],
  }).toString();
}
const edit = (session: string, extra: object = {}, path = join(cwd, "a.ts")) =>
  ({ session_id: session, cwd, tool_name: "Edit", tool_input: { file_path: path }, ...extra });
const plan = { id: "p1", strategy: "direct" as const, reason: "x", tasks: [], createdAt: 1, origin: "lead" as const };

describe("first-edit checkpoint", () => {
  it("denies the first edit of a complex request once, then allows", () => {
    beginPlanTurn("c1", cwd, true);
    const out = JSON.parse(run(edit("c1")));
    expect(out.hookSpecificOutput).toMatchObject({ hookEventName: "PreToolUse", permissionDecision: "deny" });
    expect(out.hookSpecificOutput.permissionDecisionReason).toContain("bin/jev-plan direct");
    expect(out.hookSpecificOutput.permissionDecisionReason).toContain("register --file .jev-plan.json --session c1");
    expect(out.hookSpecificOutput.permissionDecisionReason.length).toBeLessThan(600);
    expect(run(edit("c1"))).toBe("");
  });
  it("lets subagents, outside paths, a disabled JEV and notebooks outside the checkout through without consuming the ask", () => {
    beginPlanTurn("c2", cwd, true);
    expect(run(edit("c2", { agent_id: "a1" }))).toBe("");
    expect(run(edit("c2", {}, join(temp, "memory/x.md")))).toBe("");
    expect(run(edit("c2"), { JEV_DISABLED: "1" })).toBe("");
    expect(run({ session_id: "c2", cwd, tool_name: "NotebookEdit", tool_input: { notebook_path: join(temp, "n.ipynb") } })).toBe("");
    expect(run(edit("c2"))).toContain("deny");
  });
  it("never blocks or counts a write of the plan file", () => {
    beginPlanTurn("c2c", cwd, true);
    expect(run(edit("c2c", {}, join(cwd, ".jev-plan.json")))).toBe("");
    expect(run(edit("c2c", { tool_name: "Write" }, join(cwd, ".jev-plan-x.json")))).toBe("");
    expect(run(edit("c2c"))).toContain("deny");
  });
  it("denies a NotebookEdit inside the checkout", () => {
    beginPlanTurn("c2b", cwd, true);
    expect(run({ session_id: "c2b", cwd, tool_name: "NotebookEdit", tool_input: { notebook_path: join(cwd, "n.ipynb") } })).toContain("deny");
  });
  it("stays silent on garbage, no state, not needed and a saved plan", () => {
    expect(run("not json")).toBe("");
    expect(run(edit("nostate"))).toBe("");
    beginPlanTurn("c3", cwd, false);
    expect(run(edit("c3"))).toBe("");
    beginPlanTurn("c4", cwd, true);
    savePlan("c4", cwd, plan);
    expect(run(edit("c4"))).toBe("");
  });
});
