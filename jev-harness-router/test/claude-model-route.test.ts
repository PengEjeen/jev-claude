import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { routeModel } from "../src/claude-model-route.ts";

const route = (agent: string, prompt: string, rest: object = {}) => routeModel({ agent, prompt, env: {}, ...rest });

describe("routeModel", () => {
  it.each([
    ["rename a variable in util.ts", "jev-builder", { effort: "low" }],
    ["fix the typo in the README", "jev-builder", { effort: "low" }],
    ["문서 오타 수정", "jev-builder", { effort: "low" }],
    ["Fix the race condition in the queue", "jev-builder", { effort: "high" }],
    ["Fix the race condition and the auth bypass", "jev-builder", { model: "opus", effort: "high" }],
    ["동시성 문제와 보안 취약점 수정", "jev-builder", { model: "opus", effort: "high" }],
    ["Fix the failing parser test", "jev-builder", {}],
    ["find where foo is defined", "jev-explorer", { effort: "low" }],
    ["Where is X? Where is Y? Where is Z?", "jev-explorer", { effort: "high" }],
    ["Map the security-relevant call paths and summarise how each module reads configuration, caches it and invalidates it when the file changes on disk, across all packages in the repository", "jev-explorer", {}],
    ["Compare the auth libraries", "jev-researcher", { effort: "xhigh" }],
    ["Review the migration plan", "jev-architect", { effort: "xhigh" }],
    ["Check the docs wording, simple pass", "jev-reviewer", { effort: "medium" }],
    ["Design the storage layer", "jev-architect", {}],
  ])("%s (%s)", (prompt, agent, expected) => {
    const result = route(agent, prompt);
    expect(result).toMatchObject(expected);
    if (!("model" in expected)) expect(result.model).toBeUndefined();
    if (!("effort" in expected)) expect(result.effort).toBeUndefined();
    expect(result.applied).toBe(Object.keys(expected).length > 0);
    expect(result.reason).toBeTruthy();
  });

  it("never changes the model of researcher, architect or reviewer", () => {
    for (const agent of ["jev-researcher", "jev-architect", "jev-reviewer"]) {
      expect(route(agent, "race condition, auth, migration, root cause", { failStreak: 2 }).model).toBeUndefined();
    }
  });

  it("moves a builder to opus after a QA failure and keeps tiers otherwise", () => {
    expect(route("jev-builder", "Fix the failing parser test", { failStreak: 1 })).toMatchObject({ model: "opus" });
    expect(route("jev-builder", "Fix the failing parser test", { failStreak: 0 }).applied).toBe(false);
  });

  it("does not touch a read-only builder", () => {
    expect(route("jev-builder", "race condition and auth", { readOnly: true }).applied).toBe(false);
  });

  it("respects an explicit model or effort per field", () => {
    const prompt = "Fix the race condition and the auth bypass";
    expect(route("jev-builder", prompt, { explicitModel: "haiku" })).toMatchObject({ effort: "high" });
    expect(route("jev-builder", prompt, { explicitModel: "haiku" }).model).toBeUndefined();
    expect(route("jev-builder", prompt, { explicitEffort: "low" })).toMatchObject({ model: "opus" });
    expect(route("jev-builder", prompt, { explicitEffort: "low" }).effort).toBeUndefined();
  });

  it("skips what the environment fixes", () => {
    const prompt = "Fix the race condition and the auth bypass";
    const forced = routeModel({ agent: "jev-builder", prompt, env: { CLAUDE_CODE_SUBAGENT_MODEL_FORCE: "1" } });
    expect(forced.model).toBeUndefined();
    expect(forced.effort).toBe("high");
    const leveled = routeModel({ agent: "jev-builder", prompt, env: { CLAUDE_CODE_EFFORT_LEVEL: "max" } });
    expect(leveled.effort).toBeUndefined();
    expect(leveled.model).toBe("opus");
  });

  it("skips fork-mode calls and agents that are not jev", () => {
    expect(route("", "race condition and auth").applied).toBe(false);
    expect(route("general-purpose", "race condition and auth").applied).toBe(false);
    expect(route("plugin:reviewer", "rename it").applied).toBe(false);
  });

  it("keeps a long mechanical prompt at the default", () => {
    expect(route("jev-builder", `rename ${"x ".repeat(300)}`).applied).toBe(false);
  });
});

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = realpathSync(mkdtempSync(join(tmpdir(), "jev-route-")));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
const offline = join(temp, "offline.mjs");
writeFileSync(offline, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');

let runs = 0;
let config: string;
let project: string;
beforeEach(() => {
  config = join(temp, `config-${++runs}`);
  project = join(temp, `project-${runs}`);
  mkdirSync(join(config, "agents"), { recursive: true });
  mkdirSync(project, { recursive: true });
  for (const name of ["jev-explorer", "jev-architect", "jev-builder", "jev-researcher", "jev-reviewer"]) {
    const tools = name === "jev-builder" ? "Read, Glob, Grep, Edit, Write, Bash, Skill" : "Read, Glob, Grep, Skill";
    writeFileSync(join(config, "agents", `${name}.md`), `---\nname: ${name}\ntools: ${tools}\n---\n`);
  }
});

let calls = 0;
function hook(script: string, input: object, env: Record<string, string> = {}) {
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(offline).href, script], {
    cwd: repo,
    input: JSON.stringify({ cwd: project, session_id: "s", tool_use_id: `toolu_${++calls}`, ...input }),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "none", CLAUDE_CODE_SUBAGENT_MODEL_FORCE: "", CLAUDE_CODE_EFFORT_LEVEL: "", ...env },
    encoding: "utf8",
    timeout: 15_000,
  });
  expect(result.status).toBe(0);
  return result.stdout.trim() ? JSON.parse(result.stdout).hookSpecificOutput : null;
}
const events = () => readFileSync(join(config, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
const hard = { subagent_type: "jev-builder", description: "d", prompt: "Fix the race condition and the auth bypass", run_in_background: false };

describe("fork hook model routing", () => {
  it("adds model and effort on the fallback route and keeps every field", () => {
    const output = hook("bin/claude-fork.ts", { tool_input: hard });
    expect(output.updatedInput).toEqual({ ...hard, model: "opus", effort: "high" });
    expect(events().find(e => e.event === "fork")).toMatchObject({ source: "fallback", routedModel: "opus", routedEffort: "high", modelApplied: true });
  }, 20_000);

  it("changes only effort for a mechanical builder task", () => {
    const input = { ...hard, prompt: "Fix the typo in the README" };
    expect(hook("bin/claude-fork.ts", { tool_input: input }).updatedInput).toEqual({ ...input, effort: "low" });
  }, 20_000);

  it("routes jev-researcher and jev-reviewer by effort only", () => {
    for (const agent of ["jev-researcher", "jev-reviewer"]) {
      const input = { ...hard, subagent_type: agent, prompt: "Assess the auth migration" };
      expect(hook("bin/claude-fork.ts", { tool_input: input }).updatedInput).toEqual({ ...input, effort: "xhigh" });
    }
  }, 30_000);

  it("leaves a caller's model, env-forced effort and fork-mode calls alone", () => {
    expect(hook("bin/claude-fork.ts", { tool_input: { ...hard, model: "haiku", effort: "low" } })).toBeNull();
    expect(hook("bin/claude-fork.ts", { tool_input: hard }, { CLAUDE_CODE_SUBAGENT_MODEL_FORCE: "1", CLAUDE_CODE_EFFORT_LEVEL: "low" })).toBeNull();
    expect(hook("bin/claude-fork.ts", { tool_input: { description: "d", prompt: hard.prompt } })).toBeNull();
  }, 30_000);

  it("never rewrites in auto mode and records the decision as not applied", () => {
    const output = hook("bin/claude-fork.ts", { tool_input: hard, permission_mode: "auto" });
    expect(output?.updatedInput).toBeUndefined();
    expect(events().find(e => e.event === "fork")).toMatchObject({ routedModel: "opus", routedEffort: "high", modelApplied: false });
  }, 20_000);
});

describe("result hook", () => {
  const post = (response: unknown, extra: object = {}) => hook("bin/claude-result.ts", {
    hook_event_name: "PostToolUse", tool_name: "Agent", tool_input: hard, tool_response: response, ...extra,
  });
  const applied = () => events().filter(e => e.event === "agent_applied");

  it("records the resolved model next to what the fork hook requested", () => {
    hook("bin/claude-fork.ts", { tool_input: hard, tool_use_id: "toolu_x" });
    post({ resolvedModel: "claude-opus", modelsUsed: ["claude-opus"], totalTokens: 12, totalDurationMs: 34, totalToolUseCount: 5, status: "completed", agentId: "a1" }, { tool_use_id: "toolu_x" });
    expect(applied()).toMatchObject([{
      agent: "jev-builder", resolvedModel: "claude-opus", modelsUsed: ["claude-opus"], totalTokens: 12,
      durationMs: 34, toolUses: 5, status: "completed", agentId: "a1", requestedModel: "opus", requestedEffort: "high",
    }]);
    expect(events().filter(e => e.event === "agent_result")).toHaveLength(1);
  }, 30_000);

  it("reads a background launch", () => {
    post({ status: "async_launched", agentId: "b1", resolvedModel: "sonnet" });
    expect(applied()[0]).toMatchObject({ status: "async_launched", resolvedModel: "sonnet" });
  }, 20_000);

  it.each([undefined, null, "text", 5, [], { resolvedModel: 3, modelsUsed: "x", totalTokens: "9" }])("ignores a malformed response: %j", (response) => {
    post(response);
    const [row] = applied();
    expect(row.resolvedModel).toBeUndefined();
    expect(row.totalTokens).toBeUndefined();
    expect(row.modelsUsed).toBeUndefined();
  }, 20_000);
});
