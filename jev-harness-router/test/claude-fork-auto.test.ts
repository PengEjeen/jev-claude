import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { ROUTING_MARKER } from "../src/claude-fork-claim.ts";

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
  const definitions = { "jev-haiku": READ, "jev-opus": READ, "jev-sonnet": WRITE, ...agents };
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
function fork(toolInput: object, { preload = offline, mode = "auto", userSaid = "구현해줘" } = {}) {
  const transcript = join(config, "session.jsonl");
  writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: userSaid } }));
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(preload).href, "bin/claude-fork.ts"], {
    cwd: repo,
    input: JSON.stringify({
      tool_input: toolInput, cwd: project, session_id: "test", transcript_path: transcript,
      permission_mode: mode, tool_use_id: `toolu_${++calls}`,
    }),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key" },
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

const sonnet = { subagent_type: "jev-sonnet", description: "fix parser", prompt: "Fix the failing parser test" };
const marked = { ...sonnet, prompt: `${sonnet.prompt}\n${ROUTING_MARKER}` };
const denied = (output: { permissionDecision?: string } | null) => output?.permissionDecision === "deny";

describe("auto mode delegation", () => {
  it.each([
    ["routed", online],
    ["fallback", offline],
  ])("lets an unpinned call through: %s", (_name, preload) => {
    for (const agent of ["jev-sonnet", "jev-haiku", "jev-opus"]) {
      expect(denied(fork({ ...sonnet, subagent_type: agent }, { preload }))).toBe(false);
    }
  }, 30_000);

  it("records the agent that actually runs", () => {
    fork({ ...sonnet, subagent_type: "jev-haiku", prompt: "Design the new storage architecture" }, { preload: online });
    expect(forkEvents()).toMatchObject([{ previousAgent: "jev-haiku", selectedAgent: "jev-haiku", escalated: false }]);
  }, 15_000);

  it("tells the lead about a QA opt-out it could not pass on", () => {
    const output = fork(sonnet, { preload: online, userSaid: "QA 꺼줘" });
    expect(output.additionalContext).toMatch(/skip QA/i);
  }, 15_000);
});

describe("auto mode escalation", () => {
  it.each([
    ["routed", sonnet, online],
    ["fallback", sonnet, offline],
    ["marker", marked, offline],
  ])("asks the caller to retry on opus, and lets the retry through: %s", (_name, input, preload) => {
    failures(1);
    const output = fork(input, { preload });
    expect(denied(output)).toBe(true);
    expect(output.permissionDecisionReason).toContain('model: "opus"');
    expect(forkEvents()).toMatchObject([{ escalated: false, escalationRequested: true }]);
    expect(fork({ ...input, model: "opus" }, { preload })).toBeNull();
  }, 30_000);

  it("denies the same task only once, so a caller that cannot set a model is not stuck", () => {
    failures(1);
    expect(denied(fork(sonnet))).toBe(true);
    const second = fork(sonnet);
    expect(denied(second)).toBe(false);
    expect(forkEvents().at(-1)).toMatchObject({ escalated: false, escalationRequested: false });
  }, 30_000);

  it("asks again after another failure", () => {
    failures(1);
    expect(denied(fork(sonnet))).toBe(true);
    failures(2);
    expect(denied(fork(sonnet))).toBe(true);
  }, 30_000);

  it("keeps a model the caller chose", () => {
    failures(1);
    expect(fork({ ...sonnet, model: "haiku" })).toBeNull();
  }, 15_000);

  it("does not deny a read-only task or another agent", () => {
    failures(1);
    expect(denied(fork({ ...sonnet, prompt: "What does the retry option do?" }))).toBe(false);
    expect(denied(fork({ ...sonnet, subagent_type: "jev-haiku" }))).toBe(false);
  }, 30_000);

  it("says to stop after three failures without denying", () => {
    failures(3);
    const output = fork(sonnet);
    expect(denied(output)).toBe(false);
    expect(output.additionalContext).toMatch(/stop.*open findings/i);
  }, 15_000);
});

describe("auto mode under a hard ban", () => {
  const banned = { userSaid: "No file changes." };

  it.each([
    ["unpinned", sonnet],
    ["model-pinned", { ...sonnet, model: "opus" }],
    ["marked", marked],
  ])("denies a writing worker and names one that passes: %s", (_name, input) => {
    for (let attempt = 0; attempt < 2; attempt++) {
      const output = fork(input, banned);
      expect(denied(output)).toBe(true);
      expect(output.permissionDecisionReason).toContain('subagent_type: "jev-opus"');
    }
    expect(denied(fork({ ...input, subagent_type: "jev-opus" }, banned))).toBe(false);
  }, 30_000);

  it("names an agent whose retry passes when jev-opus can write", () => {
    define({ "jev-opus": WRITE });
    const output = fork({ ...sonnet, subagent_type: "jev-opus" }, banned);
    expect(output.permissionDecisionReason).toContain('subagent_type: "jev-haiku"');
    expect(denied(fork({ ...sonnet, subagent_type: "jev-haiku" }, banned))).toBe(false);
  }, 30_000);

  it("does not ask a banned retry to escalate", () => {
    failures(1);
    expect(denied(fork({ ...sonnet, subagent_type: "jev-opus" }, banned))).toBe(false);
  }, 15_000);

  it("still denies a resume, and a ban no agent can honour", () => {
    expect(denied(fork({ ...sonnet, resume: "abc" }, banned))).toBe(true);
    define({ "jev-opus": WRITE, "jev-haiku": WRITE });
    expect(denied(fork(sonnet, banned))).toBe(true);
  }, 30_000);
});

describe("other permission modes still rewrite", () => {
  it.each(["default", "acceptEdits", "plan", "bypassPermissions", "dontAsk"])("%s", (mode) => {
    failures(1);
    expect(fork(sonnet, { mode }).updatedInput).toEqual({ ...sonnet, model: "opus" });
    expect(fork(sonnet, { mode, userSaid: "No file changes." }).updatedInput.subagent_type).toBe("jev-opus");
  }, 30_000);
});
