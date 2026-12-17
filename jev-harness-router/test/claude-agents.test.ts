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
    expect([...agentTools(cwd, "jev-researcher")].sort()).toEqual(["Glob", "Grep", "Read", "Skill", "WebFetch", "WebSearch", "mcp__rea"]);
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

  it("jev-builder preloads the Ponytail coding skill and keeps its tools", () => {
    const text = readFileSync(new URL("../.claude/agents/jev-builder.md", import.meta.url), "utf8");
    expect(text).toMatch(/^skills:\n {2}- ponytail:ponytail$/m);
    expect(text).toMatch(/not installed/i);
    expect(agentTools(cwd, "jev-builder").has("Edit")).toBe(true);
  });
});

describe.each(["jev-explorer", "jev-architect", "jev-researcher", "jev-reviewer", "jev-builder"])("shipped definition %s", name => {
  const text = readFileSync(new URL(`../.claude/agents/${name}.md`, import.meta.url), "utf8");
  const header = (key: string) => text.match(new RegExp(`^${key}:[ \\t]*(.*)$`, "m"))?.[1]?.trim() ?? "";
  const tools = header("tools").split(/\s*,\s*/);
  const lacks = (...banned: string[]) => expect(tools.filter(tool => banned.includes(tool))).toEqual([]);

  it("is named like its file and has a valid model", () => {
    expect(header("name")).toBe(name);
    expect(header("model")).toMatch(/^(haiku|sonnet|opus|claude-[\w.-]+)$/);
  });

  it("cannot delegate and has only the tools of its role", () => {
    lacks("Agent", "Task");
    if (name !== "jev-builder") lacks("Edit", "Write", "NotebookEdit");
    if (!["jev-builder", "jev-reviewer"].includes(name)) lacks("Bash");
  });

  it("has the team block", () => {
    expect(text).toMatch(/^Team \(/m);
    expect(text).toContain("Needs:");
    expect(text).toContain("Handoff:");
  });
});
