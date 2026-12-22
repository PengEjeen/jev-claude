import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { planMarker, type Plan } from "../src/claude-plan-types.ts";

/** The fork and result hooks against a stored plan. Real subprocesses, no classifier (fetch always fails). */
const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = realpathSync(mkdtempSync(join(tmpdir(), "jev-plan-link-")));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
const offline = join(temp, "offline.mjs");
writeFileSync(offline, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');

let n = 0;
let config: string;
let project: string;
const WRITE = "Read, Glob, Grep, Edit, Write, Bash, Skill";

beforeEach(() => {
  config = join(temp, `config-${++n}`);
  project = join(temp, `project-${n}`);
  mkdirSync(join(config, "agents"), { recursive: true });
  mkdirSync(join(config, "jev-router"), { recursive: true });
  mkdirSync(join(config, "skills", "zebra-widget"), { recursive: true });
  mkdirSync(project, { recursive: true });
  writeFileSync(join(config, "agents", "jev-builder.md"), `---\nname: jev-builder\ntools: ${WRITE}\n---\n`);
  writeFileSync(join(config, "skills", "zebra-widget", "SKILL.md"), "---\nname: zebra-widget\ndescription: Build the zebra widget\n---\nbody\n");
});

const plan = (): Plan => ({
  id: "p1", strategy: "parallel", reason: "independent", origin: "lead", createdAt: 1,
  tasks: [
    { id: "a", title: "A", requirement: "do a", expectedFiles: [], files: ["a.ts"], readOnly: false, dependsOn: [], agent: "jev-builder", model: "opus", effort: "high", skills: ["planned-skill", "other-skill"], mcp: ["maps (mcp__maps)"] },
  ],
});
const store = () => {
  mkdirSync(join(config, "jev-router", "plans"), { recursive: true });
  writeFileSync(join(config, "jev-router", "plans", "S1.json"), JSON.stringify({ sessionId: "S1", cwd: project, needsPlan: false, denials: 0, plan: plan(), updatedAt: Date.now() }));
};
const events = (name: string) => readFileSync(join(config, "jev-router", "events.jsonl"), "utf8")
  .trim().split("\n").map(line => JSON.parse(line)).filter(row => row.event === name);

let calls = 0;
function run(script: string, input: object, mode = "default") {
  const transcript = join(config, "session.jsonl");
  writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "S1", message: { content: "구현해줘" } }));
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(offline).href, script], {
    cwd: repo,
    input: JSON.stringify({ cwd: project, session_id: "S1", transcript_path: transcript, permission_mode: mode, tool_use_id: `toolu_${++calls}`, ...input }),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key", JEV_CODEX_DISABLED: "0" },
    encoding: "utf8", timeout: 15_000,
  });
  expect(result.status).toBe(0);
  return result.stdout.trim() ? JSON.parse(result.stdout).hookSpecificOutput : null;
}
const fork = (tool_input: object, mode?: string) => run("bin/claude-fork.ts", { tool_input }, mode);
const builder = (prompt: string, extra: object = {}) => ({ subagent_type: "jev-builder", description: "d", prompt, ...extra });

describe("classifier-off recommendation", () => {
  it("names a keyword-matched skill in the worker prompt", () => {
    const out = fork(builder("Fix the failing zebra-widget parser"));
    expect(out.updatedInput.prompt).toContain("Recommended skill: zebra-widget");
    expect(out.updatedInput.prompt).toContain("Required: before other work, call the Skill tool with zebra-widget");
    expect(out.updatedInput.subagent_type).toBe("jev-builder");
  }, 20_000);

  it("never rewrites the input in auto mode", () => {
    const out = fork(builder("Fix the failing zebra-widget parser"), "auto");
    expect(out?.updatedInput).toBeUndefined();
  }, 20_000);

  it("leaves a call with nothing to recommend alone", () => {
    const out = fork(builder("Fix the failing parser test"));
    expect(out?.updatedInput?.prompt ?? "Fix the failing parser test").toBe("Fix the failing parser test");
  }, 20_000);
});

describe("plan link", () => {
  it("records plan_dispatch matched and applies the plan's model, effort, skills and MCP", () => {
    store();
    const out = fork(builder(`${planMarker("p1", "a")}\nImplement a`));
    expect(out.updatedInput).toMatchObject({ model: "opus", effort: "high" });
    expect(out.updatedInput.prompt).toContain("Recommended skill: planned-skill");
    expect(out.updatedInput.prompt).toMatch(/skills: other-skill\./);
    expect(out.updatedInput.prompt).toContain("MCP servers: maps (mcp__maps)");
    expect(events("plan_dispatch")).toMatchObject([{ planId: "p1", taskId: "a", matched: true, plannedModel: "opus", plannedEffort: "high", routedModel: "opus", routedEffort: "high", modelApplicable: true }]);
    expect(events("fork")).toMatchObject([{ planId: "p1", taskId: "a", modelApplied: true }]);
  }, 20_000);

  it("an explicit model or effort in the call wins", () => {
    store();
    fork(builder(`${planMarker("p1", "a")}\nImplement a`, { model: "haiku" }));
    expect(events("plan_dispatch")[0]).toMatchObject({ matched: true, plannedModel: "opus", modelApplicable: false });
    expect(events("plan_dispatch")[0]).not.toHaveProperty("routedModel");
    const out = fork(builder(`${planMarker("p1", "a")}\nImplement a again`, { effort: "low" }));
    expect(out.updatedInput.effort).toBe("low"); // the call's own value, not the plan's high
    expect(out.updatedInput.model).toBe("opus");
  }, 30_000);

  it("a missing task records matched:false and changes nothing", () => {
    store();
    const out = fork(builder(`${planMarker("p1", "zz")}\nrename this variable`));
    expect(out?.updatedInput?.model).toBeUndefined(); // the plan's opus is not applied
    expect(events("plan_dispatch")).toMatchObject([{ planId: "p1", taskId: "zz", matched: false, modelApplicable: false }]);
    fork(builder(`${planMarker("nope", "a")}\nrename this variable`));
    expect(events("plan_dispatch")[1]).toMatchObject({ matched: false });
  }, 30_000);

  it("auto mode never claims the model applied", () => {
    store();
    const out = fork(builder(`${planMarker("p1", "a")}\nImplement a`), "auto");
    expect(out?.updatedInput).toBeUndefined();
    expect(events("plan_dispatch")[0]).toMatchObject({ matched: true, modelApplicable: false });
  }, 20_000);
});

describe("result hook", () => {
  const post = (tool_input: object, tool_response: unknown, tool_name = "Agent") =>
    run("bin/claude-result.ts", { hook_event_name: "PostToolUse", tool_name, tool_input, tool_response });

  it("puts planId and taskId on agent_applied", () => {
    post(builder(`${planMarker("p1", "a")}\nx`, { subagent_type: "jev-builder" }), { resolvedModel: "claude-opus-5-6", status: "completed" });
    expect(events("agent_applied")).toMatchObject([{ planId: "p1", taskId: "a", resolvedModel: "claude-opus-5-6" }]);
  }, 20_000);

  it("logs statuses only when per-piece statuses are parseable; a launch message omits them", () => {
    const args = { planId: "p1", pieces: [{}, {}, {}] };
    post({ args }, JSON.stringify([{ status: "completed" }, { status: "completed" }, { status: "failed" }]), "Workflow");
    post({ args }, { results: [{ status: "completed" }, {}] }, "Workflow");
    post({ args }, "Workflow launched in background. Task ID: t1 Run ID: r1", "Workflow");
    post({ args: "garbage" }, null, "Workflow");
    const rows = events("plan_workflow");
    expect(rows.map(e => [e.planId, e.pieceCount, e.launched, e.statusKnown, e.statuses])).toEqual([
      ["p1", 3, true, true, { completed: 2, failed: 1 }],
      ["p1", 3, true, true, { completed: 1, unknown: 1 }],
      ["p1", 3, true, false, undefined],
      [undefined, 0, true, false, undefined],
    ]);
    expect("statuses" in rows[2]!).toBe(false);
  }, 40_000);
});
