import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ROUTING_MARKER } from "../src/claude-fork-claim.ts";
import { takeDispatch } from "../src/claude-dispatch.ts";

/** Auto mode rejects a call whose input a hook changed, so there the fork hook may only add context or deny. */

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = realpathSync(mkdtempSync(join(tmpdir(), "jev-auto-")));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

const offline = join(temp, "offline.mjs");
writeFileSync(offline, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');

/** A router that answers like Inference.sh and opens every gate. */
const online = join(temp, "online.mjs");
writeFileSync(online, `globalThis.fetch = async (_url, request) => {
  const { input } = JSON.parse(request.body);
  const entries = (list, answer) => Object.fromEntries(list.map(item => [item.id, answer(item)]));
  return Response.json({ data: { status: 10, output: {
    choices: entries(input.choices, ({ options }) => {
      const choice = options.at(-1).name;
      return { choice, confidence: 1, probabilities: { [choice]: 1 } };
    }),
    scores: entries(input.scores, () => ({ score: 1, confidence: 1, probabilities: { 1: 1 } })),
    nouls: entries(input.nouls, ({ id }) => ({ noul: id.startsWith("gate::") && id !== "gate::prose_suffices" ? 0.99 : 0 })),
  } } });
};
`);

const READ = "Read, Glob, Grep, Skill";
const WRITE = "Read, Glob, Grep, Edit, Write, Bash, Skill";

let runs = 0;
let config: string;
let project: string;

function define(agents: Record<string, string> = {}) {
  const definitions = { "jev-explorer": READ, "jev-architect": READ, "jev-builder": WRITE, ...agents };
  for (const [name, tools] of Object.entries(definitions)) {
    writeFileSync(join(config, "agents", `${name}.md`), `---\nname: ${name}\ntools: ${tools}\n---\n`);
  }
}

beforeEach(() => {
  config = join(temp, `config-${++runs}`);
  project = join(temp, `project-${runs}`);
  mkdirSync(join(config, "agents"), { recursive: true });
  mkdirSync(join(config, "jev-router"), { recursive: true });
  mkdirSync(project, { recursive: true });
  define();
});

function failures(count: number) {
  const row = JSON.stringify({ event: "qa_verdict", checkout: project, verdict: "FAIL", timestamp: new Date().toISOString() });
  writeFileSync(join(config, "jev-router", "events.jsonl"), `${row}\n`.repeat(count));
}

const forkEvents = () => readFileSync(join(config, "jev-router", "events.jsonl"), "utf8")
  .trim().split("\n").map(line => JSON.parse(line)).filter(row => row.event === "fork");

let calls = 0;
function fork(toolInput: object, { preload = offline, mode = "auto", userSaid = "구현해줘", extra = {} as object } = {}) {
  const transcript = join(config, "session.jsonl");
  writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: userSaid } }));
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(preload).href, "bin/claude-fork.ts"], {
    cwd: repo,
    input: JSON.stringify({
      tool_input: toolInput, cwd: project, session_id: "test", transcript_path: transcript,
      permission_mode: mode, tool_use_id: `toolu_${++calls}`, ...extra,
    }),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key", JEV_CODEX_DISABLED: "0" },
    encoding: "utf8",
    timeout: 10_000,
  });
  expect(result.status).toBe(0);
  const output = result.stdout.trim() ? JSON.parse(result.stdout).hookSpecificOutput : null;
  if (mode === "auto") {
    expect(output?.updatedInput).toBeUndefined();
    expect(output?.permissionDecision).not.toBe("allow");
  }
  return output;
}

const builder = { subagent_type: "jev-builder", description: "fix parser", prompt: "Fix the failing parser test" };
const marked = { ...builder, prompt: `${builder.prompt}\n${ROUTING_MARKER}` };
const denied = (output: { permissionDecision?: string } | null) => output?.permissionDecision === "deny";

describe("auto mode delegation", () => {
  it.each([
    ["routed", online],
    ["fallback", offline],
  ])("lets an unpinned call through: %s", (_name, preload) => {
    for (const agent of ["jev-builder", "jev-explorer", "jev-architect"]) {
      expect(denied(fork({ ...builder, subagent_type: agent }, { preload }))).toBe(false);
    }
  }, 30_000);

  it("records the agent that actually runs", () => {
    fork({ ...builder, subagent_type: "jev-explorer", prompt: "Design the new storage architecture" }, { preload: online });
    expect(forkEvents()).toMatchObject([{ previousAgent: "jev-explorer", selectedAgent: "jev-explorer", escalated: false }]);
  }, 15_000);

  it("tells the lead about a QA opt-out it could not pass on", () => {
    const output = fork(builder, { preload: online, userSaid: "QA 꺼줘" });
    expect(output.additionalContext).toMatch(/skip QA/i);
  }, 15_000);
});

describe("auto mode escalation", () => {
  it.each([
    ["routed", builder, online],
    ["fallback", builder, offline],
    ["marker", marked, offline],
  ])("asks the caller to retry on opus, and lets the retry through: %s", (_name, input, preload) => {
    failures(1);
    const output = fork(input, { preload });
    expect(denied(output)).toBe(true);
    expect(output.permissionDecisionReason).toContain('model: "opus"');
    expect(forkEvents()).toMatchObject([{ escalated: false, escalationRequested: true }]);
    expect(fork({ ...input, model: "opus" }, { preload })).toBeNull();
  }, 30_000);

  it("names the unit when asking for opus, and says other units may proceed", () => {
    const row = JSON.stringify({ event: "qa_verdict", checkout: project, unit: "alpha", verdict: "FAIL", timestamp: new Date().toISOString() });
    writeFileSync(join(config, "jev-router", "events.jsonl"), `${row}\n`);
    const output = fork(builder);
    expect(denied(output)).toBe(true);
    expect(output.permissionDecisionReason).toMatch(/unit "alpha"/);
    expect(output.permissionDecisionReason).toMatch(/applies to unit "alpha" only.*other units may proceed/i);
    expect(output.permissionDecisionReason).toContain('model: "opus"');
  }, 15_000);

  it("keeps the opus request unscoped for runs without --unit", () => {
    failures(1);
    expect(fork(builder).permissionDecisionReason).not.toMatch(/unit|other units/i);
  }, 15_000);

  it("denies the same task only once, so a caller that cannot set a model is not stuck", () => {
    failures(1);
    expect(denied(fork(builder))).toBe(true);
    const second = fork(builder);
    expect(denied(second)).toBe(false);
    expect(forkEvents().at(-1)).toMatchObject({ escalated: false, escalationRequested: false });
  }, 30_000);

  it("asks again after another failure", () => {
    failures(1);
    expect(denied(fork(builder))).toBe(true);
    failures(2);
    expect(denied(fork(builder))).toBe(true);
  }, 30_000);

  it("keeps a model the caller chose", () => {
    failures(1);
    expect(fork({ ...builder, model: "haiku" })).toBeNull();
  }, 15_000);

  it("does not deny a read-only task or another agent", () => {
    failures(1);
    expect(denied(fork({ ...builder, prompt: "What does the retry option do?" }))).toBe(false);
    expect(denied(fork({ ...builder, subagent_type: "jev-explorer" }))).toBe(false);
  }, 30_000);

  it("says to stop after three failures without denying", () => {
    failures(3);
    const output = fork(builder);
    expect(denied(output)).toBe(false);
    expect(output.additionalContext).toMatch(/stop.*open findings/i);
  }, 15_000);
});

describe("auto mode under a hard ban", () => {
  const banned = { userSaid: "No file changes." };

  it.each([
    ["unpinned", builder],
    ["model-pinned", { ...builder, model: "opus" }],
    ["marked", marked],
  ])("denies a writing worker and names one that passes: %s", (_name, input) => {
    for (let attempt = 0; attempt < 2; attempt++) {
      const output = fork(input, banned);
      expect(denied(output)).toBe(true);
      expect(output.permissionDecisionReason).toContain('subagent_type: "jev-architect"');
    }
    expect(denied(fork({ ...input, subagent_type: "jev-architect" }, banned))).toBe(false);
  }, 30_000);

  it("names an agent whose retry passes when jev-architect can write", () => {
    define({ "jev-architect": WRITE });
    const output = fork({ ...builder, subagent_type: "jev-architect" }, banned);
    expect(output.permissionDecisionReason).toContain('subagent_type: "jev-explorer"');
    expect(denied(fork({ ...builder, subagent_type: "jev-explorer" }, banned))).toBe(false);
  }, 30_000);

  it("does not ask a banned retry to escalate", () => {
    failures(1);
    expect(denied(fork({ ...builder, subagent_type: "jev-architect" }, banned))).toBe(false);
  }, 15_000);

  it("still denies a resume, and a ban no agent can honour", () => {
    expect(denied(fork({ ...builder, resume: "abc" }, banned))).toBe(true);
    define({ "jev-architect": WRITE, "jev-explorer": WRITE });
    expect(denied(fork(builder, banned))).toBe(true);
  }, 30_000);
});

describe("other permission modes still rewrite", () => {
  it.each(["default", "acceptEdits", "plan", "bypassPermissions", "dontAsk"])("%s", (mode) => {
    failures(1);
    expect(fork(builder, { mode }).updatedInput).toEqual({ ...builder, model: "opus" });
    expect(fork(builder, { mode, userSaid: "No file changes." }).updatedInput.subagent_type).toBe("jev-architect");
  }, 30_000);
});

// install.sh keeps a customised agent under its old name, so the hook must still guard it.
describe("agents retained under their old names", () => {
  const banned = { userSaid: "No file changes." };
  const retained = ["jev-haiku", "jev-sonnet", "jev-opus"];
  beforeEach(() => define(Object.fromEntries(retained.map(name => [name, WRITE]))));

  it.each(retained)("denies a writing %s under a ban", (name) => {
    expect(denied(fork({ ...builder, subagent_type: name }, banned))).toBe(true);
  }, 15_000);

  it.each(retained)("moves a writing %s to a read-only agent outside auto mode", (name) => {
    const output = fork({ ...builder, subagent_type: name }, { ...banned, mode: "default" });
    expect(["jev-explorer", "jev-architect"]).toContain(output.updatedInput.subagent_type);
  }, 15_000);

  it("keeps a retained read-only agent", () => {
    define({ "jev-opus": READ });
    expect(denied(fork({ ...builder, subagent_type: "jev-opus" }, banned))).toBe(false);
  }, 15_000);

  it("escalates jev-sonnet like jev-builder, without renaming it", () => {
    failures(1);
    expect(fork({ ...builder, subagent_type: "jev-sonnet" }, { mode: "default" }).updatedInput)
      .toEqual({ ...builder, subagent_type: "jev-sonnet", model: "opus" });
  }, 15_000);

  it.each([["jev-haiku", "jev-builder"], ["jev-sonnet", "jev-architect"]])("suggests the next agent after %s fails", (name, next) => {
    const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["bin/claude-result.ts"], {
      cwd: repo,
      input: JSON.stringify({ hook_event_name: "PostToolUseFailure", tool_input: { subagent_type: name } }),
      env: { ...process.env, CLAUDE_CONFIG_DIR: config }, encoding: "utf8", timeout: 10_000,
    });
    expect(result.stdout).toContain(`escalation to ${next}`);
  }, 15_000);
});

describe("the dispatch queue from the fork hook", () => {
  afterEach(() => vi.unstubAllEnvs());
  const take = (session: string, type = "jev-builder") => { vi.stubEnv("CLAUDE_CONFIG_DIR", config); return takeDispatch(session, type); };

  it("queues a repeated delivery of one call once", () => {
    fork(builder, { extra: { tool_use_id: "toolu_same" } });
    fork(builder, { extra: { tool_use_id: "toolu_same" } });
    expect([take("test"), take("test")]).toEqual([builder.prompt, undefined]);
  }, 30_000);

  it("leaves a denied call's task line unclaimable", () => {
    failures(1);
    expect(denied(fork(builder))).toBe(true);
    expect(take("test")).toBeUndefined();
  }, 15_000);

  it.each([123, "unknown", undefined])("queues nothing under the session id %j", (id) => {
    fork(builder, { extra: { session_id: id } });
    expect(existsSync(join(config, "jev-router", "handoffs"))).toBe(false);
  }, 15_000);
});
