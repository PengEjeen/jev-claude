import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-budget-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
const env = { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "none", JEV_CODEX_DISABLED: "1" };

function hook(prompt: string, session = "b1"): string {
  const out = execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], {
    cwd: root, env, input: JSON.stringify({ prompt, cwd: temp, session_id: session }), stdio: ["pipe", "pipe", "ignore"],
  }).toString();
  return JSON.parse(out).hookSpecificOutput.additionalContext;
}

describe("policy context budget", () => {
  it("keeps a write turn within ~1400 characters and a question within 450", () => {
    expect(hook("Implement a retry in the HTTP client").length).toBeLessThanOrEqual(1350);
    const question = hook("What does the retry option do?");
    expect(question.length).toBeLessThanOrEqual(450);
    expect(question).toContain("[JEV ORCHESTRATION POLICY]");
    expect(question).toContain("[END JEV ORCHESTRATION POLICY]");
  });

  it("gives the adaptive strategy, verification and selective reviewer wording, and never tells the lead to create a worktree", () => {
    const ctx = hook("Implement a retry in the HTTP client");
    expect(ctx).toContain("Probe first");
    for (const word of ["Direct:", "One worker:", "Parallel:", "Pipeline:", "built-in Workflow tool"]) expect(ctx).toContain(word);
    expect(ctx).not.toContain("whole test collection");
    expect(ctx).toContain("existing tests of touched modules");
    expect(ctx).toContain("widen to the whole suite only for shared/public interfaces or high risk");
    expect(ctx).toContain("many same-kind items (roughly 10+)".replace("many","Many"));
    expect(ctx).toContain("starting heuristics");
    expect(ctx).not.toMatch(/3\+ files|~150 lines/);
    expect(ctx).toContain("rerun at most twice");
    expect(ctx).toContain("jev-reviewer when risk is high");
    expect(ctx).toContain('"review skipped: <reason>"');
    expect(ctx).toContain("ask the user before using worktree isolation");
    expect(ctx).not.toMatch(/create (a )?(git )?worktree/i);
    expect(ctx).not.toContain("Verify implementations with actual tests");
    expect(ctx).not.toContain("Escalate unresolved failures");
  });

  it("logs the injected size in a route_context event", () => {
    const ctx = hook("Implement a retry in the HTTP client", "b2");
    const rows = readFileSync(join(temp, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
    const row = rows.filter(r => r.event === "route_context" && r.sessionId === "b2").at(-1);
    expect(row.injectedChars).toBe(ctx.length);
  });
});
