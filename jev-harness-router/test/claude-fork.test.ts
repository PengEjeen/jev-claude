import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import { claimFork } from "../src/claude-fork-claim.ts";

afterEach(() => vi.unstubAllEnvs());

it("only claims the same tool invocation once across hook calls", () => {
  const root = mkdtempSync(join(tmpdir(), "jev-fork-"));
  try {
    vi.stubEnv("CLAUDE_CONFIG_DIR", root);
    expect(claimFork("session-a", "tool-1")).toBe(true);
    expect(claimFork("session-a", "tool-1")).toBe(false);
    expect(claimFork("session-a", "tool-2")).toBe(true);
    expect(claimFork("session-b", "tool-1")).toBe(true);
  } finally { rmSync(root, { recursive: true, force: true }); }
});
