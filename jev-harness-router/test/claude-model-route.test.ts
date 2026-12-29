import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { classifyFailure, routeModel } from "../src/claude-model-route.ts";

const route = (agent: string, prompt: string, rest: object = {}) => routeModel({ agent, prompt, env: {}, ...rest });

describe("routeModel", () => {
  it.each([
    ["rename a variable in util.ts", "jev-builder", { effort: "low" }],
    ["fix the typo in the README", "jev-builder", { effort: "low" }],
    ["문서 오타 수정", "jev-builder", { effort: "low" }],
    ["Fix the race condition in the queue", "jev-builder", {}],
    ["Fix the race condition and the auth bypass", "jev-builder", {}],
    ["동시성 문제와 보안 취약점 수정", "jev-builder", {}],
    [`Fix the race condition, auth bypass and data migration? Why? How? ${"x ".repeat(1000)}`, "jev-builder", {}],
    ["Fix the failing parser test", "jev-builder", {}],
    ["find where foo is defined", "jev-explorer", { effort: "low" }],
    ["Where is X? Where is Y? Where is Z?", "jev-explorer", { effort: "high" }],
    ["Map the security-relevant call paths and summarise how each module reads configuration, caches it and invalidates it when the file changes on disk, across all packages in the repository", "jev-explorer", {}],
    ["Compare the auth libraries", "jev-researcher", { effort: "xhigh" }],
    ["Review the migration plan", "jev-architect", { effort: "xhigh" }],
    ["Check the docs wording, simple pass", "jev-reviewer", { model: "sonnet", effort: "medium", direction: "down" }],
    ["find where foo is defined", "jev-researcher", { model: "haiku", effort: "low", direction: "down" }],
    ["Fix the race condition, auth bypass and migration across modules? Why? How? What?", "jev-explorer", { model: "sonnet", effort: "high", direction: "up" }],
    ["Compare auth and migration and crypto options? Which? Why? How?", "jev-researcher", { model: "opus", effort: "xhigh", direction: "up" }],
    ["Design the storage layer", "jev-architect", {}],
  ])("%s (%s)", (prompt, agent, expected) => {
    const result = route(agent, prompt);
    expect(result).toMatchObject(expected);
    if (!("model" in expected)) expect(result.model).toBeUndefined();
    if (!("effort" in expected)) expect(result.effort).toBeUndefined();
    expect(result.applied).toBe(Object.keys(expected).length > 0);
    expect(result.reason).toBeTruthy();
    if (!("direction" in expected)) expect(result.direction).toBe("none");
  });

  it("never moves researcher, architect or reviewer up, and never down on high-stakes work", () => {
    for (const agent of ["jev-architect", "jev-reviewer"]) {
      expect(route(agent, "race condition, auth, migration, root cause", { failStreak: 2 }).model).toBeUndefined();
    }
    expect(route("jev-researcher", "race condition, auth, migration, root cause", { failStreak: 2 }).model).toBeUndefined();
  });

  it.each([
    ["Review the uncommitted diff; it is a simple change to the payment rounding in src/money.ts", "jev-reviewer"],
    ["Review the change to src/format.ts for correctness", "jev-reviewer"],
    ["Simple check of the billing price update", "jev-architect"],
    ["Simple review of the delete endpoint", "jev-reviewer"],
  ])("never routes %s down", (prompt, agent) => {
    expect(route(agent, prompt).model).toBeUndefined();
  });

  it("still routes a docs-wording review down", () => {
    expect(route("jev-reviewer", "Review the README wording, simple pass")).toMatchObject({ model: "sonnet", direction: "down" });
  });

  it("a single hard signal changes effort, never the model", () => {
    for (const agent of ["jev-explorer", "jev-researcher", "jev-architect"]) {
      expect(route(agent, "Look into the race condition").model).toBeUndefined();
    }
  });

  it("keeps a mechanical builder on sonnet and never goes to haiku", () => {
    expect(route("jev-builder", "fix the typo in the README").model).toBeUndefined();
  });

  it("moves a builder to opus after a QA failure and keeps tiers otherwise", () => {
    expect(route("jev-builder", "Fix the failing parser test", { failStreak: 1 })).toMatchObject({ model: "opus", direction: "up" });
    expect(route("jev-builder", "Fix the failing parser test", { failStreak: 0 }).applied).toBe(false);
  });

  it("does not touch a read-only builder", () => {
    expect(route("jev-builder", "race condition and auth", { readOnly: true }).applied).toBe(false);
  });

  it("respects an explicit model or effort per field", () => {
    expect(route("jev-researcher", research.prompt, { explicitModel: "haiku" })).toMatchObject({ effort: "xhigh" });
    expect(route("jev-researcher", research.prompt, { explicitModel: "haiku" }).model).toBeUndefined();
    expect(route("jev-researcher", research.prompt, { explicitEffort: "low" })).toMatchObject({ model: "opus" });
    expect(route("jev-researcher", research.prompt, { explicitEffort: "low" }).effort).toBeUndefined();
    expect(route("jev-builder", hard.prompt, { failStreak: 1, explicitModel: "sonnet" }).model).toBeUndefined();
  });

  it("skips what the environment fixes", () => {
    const { prompt } = research;
    const forced = routeModel({ agent: "jev-researcher", prompt, env: { CLAUDE_CODE_SUBAGENT_MODEL_FORCE: "1" } });
    expect(forced.model).toBeUndefined();
    expect(forced.effort).toBe("xhigh");
    const leveled = routeModel({ agent: "jev-researcher", prompt, env: { CLAUDE_CODE_EFFORT_LEVEL: "max" } });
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
// Roles still routed by the prompt: these two get a stronger model and more effort.
const explore = { ...hard, subagent_type: "jev-explorer", prompt: "Where is the auth check? Where is the race condition? Where is the lock?" };
const research = { ...hard, subagent_type: "jev-researcher", prompt: "Compare auth and migration and crypto options? Which? Why? How?" };

describe("fork hook model routing", () => {
  it("adds model and effort on the fallback route and keeps every field", () => {
    const output = hook("bin/claude-fork.ts", { tool_input: explore });
    expect(output.updatedInput).toEqual({ ...explore, model: "sonnet", effort: "high" });
    expect(events().find(e => e.event === "fork")).toMatchObject({ source: "fallback", routedModel: "sonnet", routedEffort: "high", modelApplied: true });
  }, 20_000);

  it("leaves a builder on its default model and effort whatever the words", () => {
    expect(hook("bin/claude-fork.ts", { tool_input: hard })).toBeNull();
    expect(events().find(e => e.event === "fork")).toMatchObject({ source: "fallback", modelApplied: false });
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
    expect(hook("bin/claude-fork.ts", { tool_input: { ...explore, model: "haiku", effort: "low" } })).toBeNull();
    expect(hook("bin/claude-fork.ts", { tool_input: explore }, { CLAUDE_CODE_SUBAGENT_MODEL_FORCE: "1", CLAUDE_CODE_EFFORT_LEVEL: "low" })).toBeNull();
    expect(hook("bin/claude-fork.ts", { tool_input: { description: "d", prompt: explore.prompt } })).toBeNull();
  }, 30_000);

  it("never rewrites in auto mode and records the decision as not applied", () => {
    const output = hook("bin/claude-fork.ts", { tool_input: explore, permission_mode: "auto" });
    expect(output?.updatedInput).toBeUndefined();
    expect(events().find(e => e.event === "fork")).toMatchObject({ routedModel: "sonnet", routedEffort: "high", direction: "up", modelApplied: false, appliedReason: "auto-mode" });
  }, 20_000);
});

describe("result hook", () => {
  const post = (response: unknown, extra: object = {}) => hook("bin/claude-result.ts", {
    hook_event_name: "PostToolUse", tool_name: "Agent", tool_input: research, tool_response: response, ...extra,
  });
  const applied = () => events().filter(e => e.event === "agent_applied");

  it("records the resolved model next to what the fork hook requested", () => {
    hook("bin/claude-fork.ts", { tool_input: research, tool_use_id: "toolu_x" });
    post({ resolvedModel: "claude-opus", modelsUsed: ["claude-opus"], totalTokens: 12, totalDurationMs: 34, totalToolUseCount: 5, status: "completed", agentId: "a1" }, { tool_use_id: "toolu_x" });
    expect(applied()).toMatchObject([{
      agent: "jev-researcher", resolvedModel: "claude-opus", modelsUsed: ["claude-opus"], totalTokens: 12,
      durationMs: 34, toolUses: 5, status: "completed", agentId: "a1", requestedModel: "opus", requestedEffort: "xhigh",
    }]);
    expect(events().filter(e => e.event === "agent_result")).toHaveLength(1);
  }, 30_000);

  it.each([
    [{ resolvedModel: "claude-opus-5-1", modelsUsed: ["claude-opus-5-1"] }, true],
    [{ resolvedModel: "claude-sonnet-5-5" }, false],
    [{ modelsUsed: ["claude-opus-5-1"] }, true],
    [{ status: "async_launched" }, "unknown"],
  ])("marks applied from the model that ran: %j", (response, expected) => {
    hook("bin/claude-fork.ts", { tool_input: research, tool_use_id: "toolu_a" });
    post(response, { tool_use_id: "toolu_a" });
    expect(applied()[0].applied).toBe(expected);
  }, 30_000);

  it("is unknown when no model was requested", () => {
    post({ resolvedModel: "claude-sonnet-5-5" });
    expect(applied()[0].applied).toBe("unknown");
  }, 20_000);

  it("is unknown for a request made in auto mode, as nothing was applied", () => {
    hook("bin/claude-fork.ts", { tool_input: research, tool_use_id: "toolu_b", permission_mode: "auto" });
    post({ resolvedModel: "claude-opus-5-1" }, { tool_use_id: "toolu_b" });
    expect(applied()[0].applied).toBe("unknown");
  }, 30_000);

  it("records the failure kind and does not push escalation for an env failure", () => {
    const out = hook("bin/claude-result.ts", { hook_event_name: "PostToolUseFailure", tool_name: "Agent", tool_input: hard, error: "EACCES: permission denied" });
    expect(events().find(e => e.event === "agent_result")).toMatchObject({ failed: true, failureKind: "env" });
    expect(out.additionalContext).toContain("do not escalate");
    expect(out.additionalContext).not.toContain("Consider escalation");
  }, 20_000);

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

describe("classifyFailure", () => {
  it.each([
    ["EACCES: permission denied, open 'x'", "env"],
    ["bash: foo: command not found", "env"],
    ["request timed out", "env"],
    ["Cannot find module 'x'", "env"],
    ["the requirement is unclear and ambiguous", "spec"],
    ["AssertionError: expected 3 but received 4", "capability"],
    ["tests still fail after the fix", "capability"],
    ["TypeError: x is not a function", "implementation"],
    ["error TS2345", "implementation"],
    ["something odd", "unknown"],
  ])("%s -> %s", (text, kind) => expect(classifyFailure(text)).toBe(kind));
});
