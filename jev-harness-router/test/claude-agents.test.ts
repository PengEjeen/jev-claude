import { mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agentTools, readOnlyAgent } from "../src/claude-agent-tools.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-agents-"));
const cwd = join(temp, "work"); // no .claude/agents above it, so the packaged definitions are read
const config = join(temp, "config"); // empty, so installed copies do not shadow them
mkdirSync(cwd, { recursive: true });
mkdirSync(config, { recursive: true });

beforeEach(() => vi.stubEnv("CLAUDE_CONFIG_DIR", config));
afterEach(() => vi.unstubAllEnvs());
afterAll(() => rmSync(temp, { recursive: true, force: true }));

describe("packaged agent definitions", () => {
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
    expect(text).toContain("forbids changes");
  });
});
