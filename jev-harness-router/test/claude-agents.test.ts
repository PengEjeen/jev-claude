import { mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agentTools, readOnlyAgent } from "../src/claude-agent-tools.ts";
import { ROLE_SKILLS } from "../src/workflow-core.ts";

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
    expect([...agentTools(cwd, "jev-researcher")].sort()).toEqual(["Glob", "Grep", "Read", "SendMessage", "Skill", "WebFetch", "WebSearch", "mcp__rea"]);
    expect(readOnlyAgent(cwd, ["jev-researcher"])).toBe("jev-researcher");
  });

  it("jev-reviewer can read the diff but cannot edit", () => {
    expect([...agentTools(cwd, "jev-reviewer")].sort()).toEqual(["Bash", "Glob", "Grep", "Read", "SendMessage", "Skill"]);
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
    expect(ROLE_SKILLS).toEqual(["ponytail:ponytail"]); // what the fanout treats as already loaded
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

  it("can message main; the board text comes only from the roster", () => {
    expect(tools).toContain("SendMessage");
    expect(text).not.toContain("Session board:");
    expect(text).not.toContain("QUESTION:");
  });

  it("has the team block", () => {
    expect(text).toMatch(/^Team \(/m);
    expect(text).toContain("Needs:");
    expect(text).toContain("Handoff:");
  });
});

describe("lean rules and unchanged tiers", () => {
  const rules = readFileSync(new URL("../rules/superpowers.md", import.meta.url));
  const text = rules.toString("utf8");
  // Ceiling raised 3700 -> 3900: the risk-based reviewer rule and the trivial-change rule need ~150 bytes.
  it("rules file stays under 3900 bytes", () => {
    expect(rules.length).toBeLessThanOrEqual(3900);
  });

  it("keeps the QA, mapping and forbidden-changes review rules", () => {
    expect(text).toContain("Codex QA only when the policy block shows 'QA GATE'");
    expect(text).toContain("When a skill names general-purpose or another agent, use these jev-* agents instead");
    expect(text).toMatch(/jev-architect if the user forbids changes.*diff/);
  });

  it("asks for TDD only for risky work or on request", () => {
    expect(text).toMatch(/systematic-debugging \(bug\); superpowers:test-driven-development only if mainly about money, auth, security, .*the user asks/);
  });

  it("keeps the safety limits", () => {
    expect(text).toMatch(/Never create a git worktree.*without asking/);
    expect(text).toContain("Do not commit unless asked");
    expect(text).toContain("Never run desktop automation");
    expect(text).toContain("jev-* agents do not delegate further");
  });

  it("lists the strategies and a selective reviewer rule", () => {
    for (const s of ["Direct:", "Delegate", "Parallel:", "Pipeline:"]) expect(text).toContain(s);
    expect(text).toContain("File or diff counts alone never decide");
    expect(text).toContain("review skipped: <reason>");
    expect(text).not.toMatch(/3\+ files|~150/);
  });

  it("treats Needs: as a request, not an automatic dispatch", () => {
    expect(text).toContain("request: act on it when it helps");
    expect(text).not.toContain("dispatch that agent");
  });

  const TIERS: Record<string, [string, string | null]> = {
    "jev-architect": ["opus", null],
    "jev-builder": ["sonnet", null],
    "jev-explorer": ["claude-haiku-5-5", "medium"],
    "jev-researcher": ["sonnet", "high"],
    "jev-reviewer": ["opus", null],
  };
  it.each(Object.entries(TIERS))("%s keeps model and effort", (name, [model, effort]) => {
    const def = readFileSync(new URL(`../.claude/agents/${name}.md`, import.meta.url), "utf8");
    expect(def.match(/^model:[ \t]*(.*)$/m)?.[1]).toBe(model);
    expect(def.match(/^effort:[ \t]*(.*)$/m)?.[1] ?? null).toBe(effort);
  });
});
