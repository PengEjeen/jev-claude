import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, describe, expect, it } from "vitest";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-exit-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

// A request that never answers, ignores its abort signal and holds the event loop open.
const preload = join(temp, "hang.mjs");
writeFileSync(preload, "globalThis.fetch = () => new Promise(resolve => setTimeout(resolve, 60_000));\n");

function run(script: string, input: object) {
  return spawnSync(join(root, "node_modules/.bin/tsx"), ["--import", pathToFileURL(preload).href, script], {
    cwd: root,
    input: JSON.stringify(input),
    env: {
      ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, MOCK: "0",
      JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key", HARNESS_ROUTER_DEADLINE_MS: "200",
    },
    timeout: 10_000,
    encoding: "utf8",
  });
}

describe("one-shot hooks do not wait for an abandoned request", () => {
  it("prompt hook exits with its whole output once the deadline passes", () => {
    const result = run("bin/claude-hook.ts", { prompt: "Fix the failing parser test", cwd: temp, session_id: "test" });
    expect(result.signal).toBeNull();
    expect(result.status).toBe(0);
    expect(JSON.parse(result.stdout).hookSpecificOutput.additionalContext).toContain("[END JEV ORCHESTRATION POLICY]");
  }, 15_000);

  it("fork hook exits once the deadline passes", () => {
    const result = run("bin/claude-fork.ts", {
      tool_input: { subagent_type: "jev-builder", prompt: "Fix the failing parser test" },
      cwd: temp, session_id: "test",
    });
    expect(result.signal).toBeNull();
    expect(result.status).toBe(0);
  }, 15_000);
});
