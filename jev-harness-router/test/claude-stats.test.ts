import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it } from "vitest";

const lines = [
  { event: "fork", sessionId: "s", toolUseId: "t1", routedModel: "haiku", modelApplied: true, direction: "down" },
  { event: "fork", sessionId: "s", toolUseId: "t2", routedModel: "opus" },
  { event: "agent_applied", sessionId: "s", toolUseId: "t1", agent: "jev-explorer", resolvedModel: "claude-haiku-5-5", status: "completed" },
  { event: "agent_applied", sessionId: "s", toolUseId: "t2", agent: "jev-builder", resolvedModel: "claude-sonnet-5-5", status: "completed" },
  { event: "agent_applied", sessionId: "s", toolUseId: "t3", agent: "jev-builder", resolvedModel: "claude-sonnet-5-5", status: "completed" },
  { event: "agent_applied", sessionId: "s", toolUseId: "t4", agent: "jev-builder", resolvedModel: "claude-opus-5-6", applied: true },
  { event: "fork", sessionId: "s", toolUseId: "t5", routedModel: "opus", modelApplied: false },
  { event: "agent_applied", sessionId: "s", toolUseId: "t5", agent: "jev-reviewer", resolvedModel: "claude-opus-5-6" },
];

it("prints recommended vs actual with unknown counted separately, skipping malformed lines", () => {
  const root = mkdtempSync(join(tmpdir(), "jev-stats-"));
  try {
    mkdirSync(join(root, "jev-router"));
    writeFileSync(join(root, "jev-router", "events.jsonl"), "{broken\n" + lines.map(l => JSON.stringify(l)).join("\n") + "\n");
    const out = execFileSync("npx", ["tsx", "bin/claude-stats.ts"], { env: { ...process.env, CLAUDE_CONFIG_DIR: root }, encoding: "utf8" });
    expect(out).toContain("Model per agent (requested -> resolved):");
    const tail = out.slice(out.indexOf("Recommended vs actual"));
    const row = (agent: string) => tail.split("\n").find(l => l.includes(agent))!.split("│").map(c => c.trim().replace(/'/g, ""));
    // cells: "", agent, recommended, actual, true, false, unknown
    expect(row("jev-explorer").slice(2, 7)).toEqual(["haiku", "claude-haiku-5-5", "1", "0", "0"]);
    expect(row("jev-builder").slice(4, 7)).toEqual(["1", "1", "1"]); // t4 true (event field), t2 false, t3 unknown (no recommendation)
    expect(row("jev-reviewer").slice(4, 7)).toEqual(["0", "0", "1"]); // t5: family matches but the fork did not apply it
  } finally { rmSync(root, { recursive: true, force: true }); }
}, 30000);
