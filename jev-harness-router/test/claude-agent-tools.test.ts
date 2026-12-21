import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it } from "vitest";
import { agentTools, isReadOnlyAgent } from "../src/claude-agent-tools.ts";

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
