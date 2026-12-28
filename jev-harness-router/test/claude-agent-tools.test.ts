import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it } from "vitest";
import { agentTools, capabilityUse, connectServers, isReadOnlyAgent, roleOf } from "../src/claude-agent-tools.ts";

const READ = "Read, Glob, Grep, Skill, WebFetch, WebSearch";
const WRITE = "Read, Glob, Grep, Edit, Write, Bash, Skill";
const temp = mkdtempSync(join(tmpdir(), "jev-agent-tools-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

let runs = 0;
let project: string, user: string, managed: string;
const saved = { config: process.env.CLAUDE_CONFIG_DIR, managed: process.env.JEV_CLAUDE_MANAGED_DIR };

beforeEach(() => {
  const root = join(temp, `run-${++runs}`);
  project = join(root, "project");
  user = join(root, "user");
  managed = join(root, "managed");
  for (const dir of [project, user, managed]) mkdirSync(dir, { recursive: true });
  process.env.CLAUDE_CONFIG_DIR = user;
  process.env.JEV_CLAUDE_MANAGED_DIR = managed;
});

afterEach(() => {
  for (const [key, value] of [["CLAUDE_CONFIG_DIR", saved.config], ["JEV_CLAUDE_MANAGED_DIR", saved.managed]] as const) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
});

/** Writes an agent definition into `agents` under `dir`, at an optional sub-path. */
function define(dir: string, file: string, header: string) {
  const path = join(dir, file);
  mkdirSync(join(path, ".."), { recursive: true });
  writeFileSync(path, `---\n${header}\n---\nbody\n`);
}

describe("isReadOnlyAgent", () => {
  it("accepts a project definition with read tools only", () => {
    define(project, ".claude/agents/reader.md", `name: reader\ntools: ${READ}`);
    expect(isReadOnlyAgent(project, "reader")).toBe(true);
  });

  it("does not accept an agent with memory, which Claude Code gives Read, Write and Edit", () => {
    define(project, ".claude/agents/reader.md", `name: reader\ntools: ${READ}\nmemory: project`);
    expect(isReadOnlyAgent(project, "reader")).toBe(false);
    expect([...agentTools(project, "reader")]).toEqual(expect.arrayContaining(["Write", "Edit"]));
  });

  it("accepts a memory agent whose disallowedTools removes Write and Edit", () => {
    define(project, ".claude/agents/reader.md", `name: reader\ntools: ${READ}\nmemory: user\ndisallowedTools: Write, Edit`);
    expect(isReadOnlyAgent(project, "reader")).toBe(true);
  });

  it("lets a managed definition of the same name take precedence", () => {
    define(project, ".claude/agents/reader.md", `name: reader\ntools: ${READ}`);
    define(managed, ".claude/agents/reader.md", `name: reader\ntools: ${WRITE}`);
    expect(isReadOnlyAgent(project, "reader")).toBe(false);
    expect(agentTools(project, "reader").has("Write")).toBe(true);
  });

  it("accepts a read-only managed definition", () => {
    define(managed, ".claude/agents/reader.md", `name: reader\ntools: ${READ}`);
    expect(isReadOnlyAgent(project, "reader")).toBe(true);
  });

  it("finds a definition by its name field, in a subfolder and under another file name", () => {
    define(project, ".claude/agents/reader.md", `name: reader\ntools: ${READ}`);
    define(project, ".claude/agents/review/other.md", `name: reader\ntools: ${WRITE}`);
    expect(isReadOnlyAgent(project, "reader")).toBe(false);
  });

  it("does not take a file name for an agent whose name field says otherwise", () => {
    define(user, "agents/reader.md", `name: something-else\ntools: ${READ}`);
    expect(isReadOnlyAgent(project, "reader")).toBe(false);
  });

  it("does not count the built-in Explore and Plan as read-only (they have Bash)", () => {
    expect(isReadOnlyAgent(project, "Explore")).toBe(false);
    expect(isReadOnlyAgent(project, "Plan")).toBe(false);
  });
});

describe("connectServers", () => {
  const BASE = `name: jev-builder\ndescription: worker\nmodel: sonnet\ntools: ${WRITE}\nskills:\n  - ponytail:ponytail`;
  const variant = (id: string) => join(user, "agents", `jev-builder-${id}.md`);

  it("writes one definition per server that adds only that server to the builder's tools", () => {
    define(user, "agents/jev-builder.md", BASE);
    expect(connectServers(project, ["mcp__google-maps", "mcp__pg"])).toEqual(["mcp__google-maps", "mcp__pg"]);
    const base = [...agentTools(project, "jev-builder")];
    expect([...agentTools(project, "jev-builder-mcp__google-maps")]).toEqual([...base, "mcp__google-maps__*"]);
    expect([...agentTools(project, "jev-builder-mcp__pg")]).toEqual([...base, "mcp__pg__*"]);
    expect(base.some(t => t.startsWith("mcp__"))).toBe(false);
    const text = readFileSync(variant("mcp__pg"), "utf8");
    expect(text).toMatch(/^skills:\n {2}- ponytail:ponytail$/m);
    expect(text.endsWith("body\n")).toBe(true);
    expect(isReadOnlyAgent(project, "jev-builder-mcp__pg")).toBe(false);
    expect(roleOf("jev-builder-mcp__pg")).toBe("jev-builder");
  });
  it("follows a change of the base definition and leaves a file it did not generate alone", () => {
    define(user, "agents/jev-builder.md", BASE);
    define(user, "agents/jev-builder-mcp__own.md", "name: jev-builder-mcp__own\ntools: Read");
    connectServers(project, ["mcp__pg"]);
    define(user, "agents/jev-builder.md", BASE.replace("Bash, ", ""));
    expect(connectServers(project, ["mcp__pg", "mcp__own"])).toEqual(["mcp__pg"]);
    expect(agentTools(project, "jev-builder-mcp__pg").has("Bash")).toBe(false);
    expect([...agentTools(project, "jev-builder-mcp__own")]).toEqual(["Read"]);
  });
  it("does not get around a project's or a managed builder definition", () => {
    define(user, "agents/jev-builder.md", BASE);
    define(project, ".claude/agents/jev-builder.md", `name: jev-builder\ntools: ${READ}`);
    expect(connectServers(project, ["mcp__pg"])).toEqual([]);
    expect(existsSync(variant("mcp__pg"))).toBe(false);
  });
  it("rejects a name that is not a plain tool prefix", () => {
    define(user, "agents/jev-builder.md", BASE);
    expect(connectServers(project, ["mcp__../x", "mcp__a, Bash", "Bash"])).toEqual([]);
    expect(readdirSync(join(user, "agents"))).toEqual(["jev-builder.md"]);
  });
});

describe("capabilityUse", () => {
  const transcript = (rows: object[]) => {
    const path = join(project, "agent.jsonl");
    writeFileSync(path, rows.map(r => JSON.stringify(r)).join("\n"));
    return path;
  };
  const use = (id: string, name: string, input: object = {}) => ({ type: "assistant", message: { content: [{ type: "tool_use", id, name, input }] } });
  const result = (id: string, is_error = false) => ({ type: "user", message: { content: [{ type: "tool_result", tool_use_id: id, is_error }] } });

  it("reads what was selected from the prompt and what was really used from the tool calls", () => {
    const path = transcript([
      { type: "user", message: { content: "[Workflow harness] text\n  do it\n  [JEV skills] role: ponytail:ponytail | policy: superpowers:test-driven-development | extra: a:b, c | mcp: mcp__pg\n  [JEV reasons] {\"a:b\":\"x | y: z, \\\"q\\\"\"}\n  more" } },
      use("1", "Skill", { skill: "a:b" }), result("1"),
      use("2", "Skill", { skill: "c" }), result("2", true),
      use("3", "mcp__pg__query"), result("3"), use("4", "mcp__pg__query"), result("4"), use("5", "Read"), result("5"),
    ]);
    expect(capabilityUse(path)).toEqual({
      selected: { role: ["ponytail:ponytail"], policy: ["superpowers:test-driven-development"], extra: ["a:b", "c"], mcp: ["mcp__pg"] },
      reasons: { "a:b": 'x | y: z, "q"' },
      used: { skills: ["a:b"], mcp: { mcp__pg__query: 2 } },
    });
  });
  it("keeps the selection when there are no reasons, or none that can be read", () => {
    for (const tail of ["", "\n[JEV reasons] {broken"]) {
      expect(capabilityUse(transcript([{ type: "user", message: { content: `[JEV reasons] {"quoted":"earlier"}\n[JEV skills] extra: x${tail}` } }]))).toEqual({ selected: { extra: ["x"] }, used: { skills: [], mcp: {} } });
    }
  });
  it("ignores a marker that only appears after the agent started, and returns nothing when there is nothing to record", () => {
    const path = transcript([{ type: "user", message: { content: "hi" } }, use("1", "Read"), { type: "user", message: { content: "[JEV skills] extra: x" } }]);
    expect(capabilityUse(path)).toBeUndefined();
    expect(capabilityUse(join(project, "missing.jsonl"))).toBeUndefined();
    expect(capabilityUse(undefined)).toBeUndefined();
  });
});
