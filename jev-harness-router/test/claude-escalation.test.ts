import { execFileSync, spawnSync } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ROUTING_MARKER } from "../src/claude-fork-claim.ts";
import { checkoutOf, qaFailStreak, record, worstQaFail } from "../src/claude-telemetry.ts";

// worstQaFail ignores failures while Codex QA is off, so the suite fixes it on whatever the shell has.
process.env.JEV_CODEX_DISABLED = "0";
const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = realpathSync(mkdtempSync(join(tmpdir(), "jev-escalate-")));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

let runs = 0;
let config: string;
let project: string;

beforeEach(() => {
  config = join(temp, `config-${++runs}`);
  project = join(temp, `project-${runs}`);
  mkdirSync(join(config, "agents"), { recursive: true });
  mkdirSync(project, { recursive: true });
  for (const name of ["jev-explorer", "jev-architect", "jev-builder"]) {
    const tools = name === "jev-builder" ? "Read, Glob, Grep, Edit, Write, Bash, Skill" : "Read, Glob, Grep, Skill";
    writeFileSync(join(config, "agents", `${name}.md`), `---\nname: ${name}\ntools: ${tools}\n---\n`);
  }
  vi.stubEnv("CLAUDE_CONFIG_DIR", config);
});
afterEach(() => vi.unstubAllEnvs());

const NOW = Date.parse("2026-01-01T12:00:00.000Z");
const MINUTE = 60_000;

function verdict(value: string, minutesAgo = 1, checkout = project, now = NOW) {
  return JSON.stringify({ event: "qa_verdict", checkout, verdict: value, timestamp: new Date(now - minutesAgo * MINUTE).toISOString() });
}

function unitVerdict(unit: unknown, value: string, minutesAgo = 1) {
  return JSON.stringify({ event: "qa_verdict", checkout: project, unit, verdict: value, timestamp: new Date(NOW - minutesAgo * MINUTE).toISOString() });
}

function writeEvents(lines: string[]) {
  mkdirSync(join(config, "jev-router"), { recursive: true });
  writeFileSync(join(config, "jev-router", "events.jsonl"), lines.map(line => line + "\n").join(""));
}

const events = () => readFileSync(join(config, "jev-router", "events.jsonl"), "utf8")
  .trim().split("\n").map(line => JSON.parse(line));

describe("telemetry location", () => {
  it("follows CLAUDE_CONFIG_DIR", () => {
    record("probe", { value: 1 });
    expect(events()).toMatchObject([{ event: "probe", value: 1 }]);
  });
});

describe("qaFailStreak", () => {
  const streak = () => qaFailStreak(project, NOW);

  it("is zero without a log", () => {
    expect(streak()).toBe(0);
  });

  it("counts failures since the latest pass", () => {
    writeEvents([verdict("FAIL", 9), verdict("FAIL", 8), verdict("PASS", 7), verdict("FAIL", 6), verdict("FAIL", 5)]);
    expect(streak()).toBe(2);
  });

  it("ignores unverified runs, other checkouts, other events and bad lines", () => {
    writeEvents([
      verdict("FAIL", 6),
      verdict("unverified", 5),
      verdict("PASS", 4, "/elsewhere"),
      verdict("FAIL", 3, "/elsewhere"),
      "not json",
      "null",
      "[1]",
      JSON.stringify({ event: "route", checkout: project, verdict: "PASS", timestamp: new Date(NOW).toISOString() }),
      JSON.stringify({ event: "qa_verdict", checkout: project, verdict: "FAIL", timestamp: "yesterday" }),
      verdict("FAIL", 2),
    ]);
    expect(streak()).toBe(2);
  });

  it.each<[unknown]>([[{}], [{ toString: null }], [123], [null], ["yesterday"], [undefined]])(
    "does not let a pass without a valid timestamp reset the streak: %j", (timestamp) => {
      writeEvents([
        verdict("FAIL", 3),
        JSON.stringify({ event: "qa_verdict", checkout: project, verdict: "PASS", timestamp }),
        verdict("FAIL", 2),
      ]);
      expect(streak()).toBe(2);
    });

  it("forgets failures older than 2 hours", () => {
    writeEvents([verdict("FAIL", 121), verdict("FAIL", 119)]);
    expect(streak()).toBe(1);
  });

  it("keeps recent failures that many routing events have pushed far back", () => {
    const filler = (minutesAgo: number) => JSON.stringify({
      timestamp: new Date(NOW - minutesAgo * MINUTE).toISOString(), event: "route", padding: "x".repeat(1000),
    });
    writeEvents([
      verdict("FAIL", 130),
      ...Array.from({ length: 50 }, () => filler(125)),
      verdict("FAIL", 20),
      ...Array.from({ length: 300 }, () => filler(10)),
      verdict("FAIL", 2),
    ]);
    expect(streak()).toBe(2);
  });

  it("stops at a pass that many routing events have pushed far back", () => {
    const filler = JSON.stringify({ timestamp: new Date(NOW - 5 * MINUTE).toISOString(), event: "route", padding: "x".repeat(1000) });
    writeEvents([verdict("FAIL", 9), verdict("PASS", 8), ...Array.from({ length: 300 }, () => filler), verdict("FAIL", 1)]);
    expect(streak()).toBe(1);
  });

  it.each<[unknown]>([
    [{ toString: null }],
    [{ valueOf: null, toString: null }],
    [123],
    [["2026-01-01T12:00:00.000Z"]],
    [null],
  ])("never throws on a timestamp of %j", (timestamp) => {
    writeEvents([
      verdict("FAIL", 2),
      JSON.stringify({ event: "qa_verdict", checkout: project, verdict: "FAIL", timestamp }),
      JSON.stringify({ event: "route", timestamp }),
      JSON.stringify({ event: "qa_verdict", checkout: { toString: null }, verdict: { toString: null }, timestamp }),
      verdict("FAIL", 1),
    ]);
    expect(() => streak()).not.toThrow();
    expect(streak()).toBe(2);
  });

  const worst = () => worstQaFail(project, NOW);

  it("acts on the worst unit, even when another unit has the latest verdict", () => {
    writeEvents([unitVerdict("a", "FAIL", 9), unitVerdict("a", "FAIL", 8), unitVerdict("b", "FAIL", 7)]);
    expect(worst()).toEqual({ streak: 2, unit: "a" });
    expect(streak()).toBe(2);
  });

  it("counts each unit's streak separately, not as a mix", () => {
    writeEvents([unitVerdict("b", "FAIL", 9), unitVerdict("a", "FAIL", 8), unitVerdict("b", "FAIL", 7), unitVerdict("a", "PASS", 6)]);
    expect(worst()).toEqual({ streak: 2, unit: "b" });
  });

  it("does not let one unit's pass clear another unit's streak", () => {
    writeEvents([unitVerdict("a", "FAIL", 9), unitVerdict("a", "FAIL", 8), unitVerdict("b", "PASS", 7)]);
    expect(worst()).toEqual({ streak: 2, unit: "a" });
    writeEvents([unitVerdict("a", "FAIL", 9), unitVerdict("b", "PASS", 8), unitVerdict("a", "FAIL", 7)]);
    expect(worst()).toEqual({ streak: 2, unit: "a" });
  });

  it("is zero once every unit's latest verdict is a pass", () => {
    writeEvents([unitVerdict("a", "FAIL", 9), unitVerdict("b", "FAIL", 8), unitVerdict("a", "PASS", 7), unitVerdict("b", "PASS", 6)]);
    expect(worst()).toEqual({ streak: 0, unit: "" });
  });

  it("names the most recently failed unit on a tie", () => {
    writeEvents([unitVerdict("a", "FAIL", 9), unitVerdict("b", "FAIL", 8)]);
    expect(worst()).toEqual({ streak: 1, unit: "b" });
  });

  it("treats runs without a unit as a unit of their own, with no name", () => {
    writeEvents([verdict("FAIL", 9), unitVerdict("a", "FAIL", 8), verdict("FAIL", 7)]);
    expect(worst()).toEqual({ streak: 2, unit: "" });
    writeEvents([verdict("FAIL", 9), verdict("PASS", 8), unitVerdict("a", "FAIL", 7)]);
    expect(worst()).toEqual({ streak: 1, unit: "a" });
  });

  it("ignores another checkout's verdicts", () => {
    writeEvents([unitVerdict("a", "FAIL", 9), verdict("FAIL", 8, "/elsewhere"), verdict("FAIL", 7, "/elsewhere")]);
    expect(worst()).toEqual({ streak: 1, unit: "a" });
  });

  it.each<[unknown]>([[123], [null], [{ toString: null }], [["a"]], ["bad unit"], ["../x"], ["x".repeat(65)]])(
    "treats a unit of %j as no unit", (unit) => {
      writeEvents([verdict("FAIL", 9), unitVerdict(unit, "FAIL", 8)]);
      expect(() => worst()).not.toThrow();
      expect(worst()).toEqual({ streak: 2, unit: "" });
    });
});

describe("checkoutOf", () => {
  it("is the git toplevel inside a repository and the directory itself outside", () => {
    expect(checkoutOf(project)).toBe(project);
    execFileSync("git", ["init", "-q", project]);
    mkdirSync(join(project, "a/b"), { recursive: true });
    expect(checkoutOf(join(project, "a/b"))).toBe(project);
  });
});

describe("codex-task.sh records the verdict", () => {
  function run(reply: string, { mode = "verify", cwd = project, env = {} as Record<string, string>, args = [] as string[] } = {}) {
    const bin = join(temp, "fake-bin");
    mkdirSync(bin, { recursive: true });
    writeFileSync(join(bin, "codex"), `#!/usr/bin/env bash
cat >/dev/null
sleep "\${FAKE_SLEEP:-0}"
while [[ $# -gt 0 ]]; do
  if [[ $1 == --output-last-message ]]; then printf '%s\\n' "$FAKE_REPLY" > "$2"; fi
  shift
done
exit "\${FAKE_STATUS:-0}"
`);
    chmodSync(join(bin, "codex"), 0o755);
    return spawnSync("bash", [join(repo, "bin/codex-task.sh"), mode, ...args], {
      cwd,
      input: "secret task text",
      env: { ...process.env, CLAUDE_CONFIG_DIR: config, JEV_CODEX_DISABLED: "0", FAKE_REPLY: reply, PATH: bin + delimiter + process.env.PATH, ...env },
    }).status;
  }

  it.each([
    ["VERDICT: PASS", {}, 0, "PASS"],
    ["VERDICT: FAIL", {}, 3, "FAIL"],
    ["No idea.", {}, 4, "unverified"],
    ["VERDICT: PASS", { FAKE_SLEEP: "5", JEV_CODEX_TIMEOUT: "1" }, 124, "unverified"],
    ["VERDICT: FAIL", { FAKE_STATUS: "3" }, 1, "unverified"],
  ] as const)("logs %j with %j", (reply, env, status, logged) => {
    expect(run(reply, { env: { ...env } })).toBe(status);
    const rows = events();
    expect(rows).toHaveLength(1);
    expect(Object.keys(rows[0]).sort()).toEqual(["checkout", "event", "timestamp", "verdict"]);
    expect(rows[0]).toMatchObject({ event: "qa_verdict", checkout: project, verdict: logged });
    expect(Number.isNaN(Date.parse(rows[0].timestamp))).toBe(false);
  });

  it("logs the git toplevel, which the hooks then match", () => {
    execFileSync("git", ["init", "-q", project]);
    const nested = join(project, "src");
    mkdirSync(nested);
    expect(run("VERDICT: FAIL", { cwd: nested })).toBe(3);
    expect(events()[0].checkout).toBe(project);
    expect(qaFailStreak(checkoutOf(nested), Date.now())).toBe(1);
  });

  it("logs the unit, and the hooks then follow the worst unit's streak", () => {
    expect(run("VERDICT: FAIL", { args: ["--unit", "alpha"] })).toBe(3);
    expect(run("VERDICT: FAIL", { args: ["--unit", "alpha"] })).toBe(3);
    expect(events()).toMatchObject([{ unit: "alpha", verdict: "FAIL" }, { unit: "alpha", verdict: "FAIL" }]);
    expect(qaFailStreak(project, Date.now())).toBe(2);
    expect(run("VERDICT: FAIL", { args: ["--unit", "beta"] })).toBe(3);
    expect(events()[2]).toMatchObject({ event: "qa_verdict", checkout: project, unit: "beta", verdict: "FAIL" });
    expect(worstQaFail(project, Date.now())).toEqual({ streak: 2, unit: "alpha" });
  });

  it("stays valid JSON for a path with quotes and backslashes", () => {
    const odd = join(temp, `it's "quoted" \\ ${runs}`);
    mkdirSync(odd);
    expect(run("VERDICT: FAIL", { cwd: odd })).toBe(3);
    expect(events()[0].checkout).toBe(odd);
  });

  it.each([
    ["VERDICT: PASS", 0],
    ["VERDICT: FAIL", 3],
    ["No idea.", 4],
  ])("keeps the exit code when logging fails: %j", (reply, status) => {
    const file = join(temp, "not-a-directory");
    writeFileSync(file, "");
    expect(run(reply, { env: { CLAUDE_CONFIG_DIR: file } })).toBe(status);
  });

  it("keeps the exit code when neither CLAUDE_CONFIG_DIR nor HOME is set", () => {
    const env = { ...process.env, CLAUDE_CONFIG_DIR: "", HOME: undefined, JEV_CODEX_DISABLED: "1" };
    expect(spawnSync("bash", [join(repo, "bin/codex-task.sh"), "verify"], { cwd: project, env }).status).toBe(1);
  });

  it("logs nothing in fix mode", () => {
    expect(run("Fixed.", { mode: "fix" })).toBe(0);
    expect(existsSync(join(config, "jev-router", "events.jsonl"))).toBe(false);
  });
});

/** A router that cannot be reached, so the hooks take their fallback path. */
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

function hook(script: string, input: object, preload: string) {
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(preload).href, script], {
    cwd: repo,
    input: JSON.stringify({ cwd: project, session_id: "test", ...input }),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key", JEV_CODEX_DISABLED: "0" },
    encoding: "utf8",
    timeout: 10_000,
  });
  expect(result.status).toBe(0);
  return result.stdout.trim() ? JSON.parse(result.stdout).hookSpecificOutput : null;
}

const builder = { subagent_type: "jev-builder", description: "fix parser", prompt: "Fix the failing parser test" };
const marked = { ...builder, prompt: `${builder.prompt}\n${ROUTING_MARKER}` };
const failures = (count: number) => writeEvents(Array.from({ length: count }, () => verdict("FAIL", 1, project, Date.now())));
const fork = (toolInput: object, preload = offline) => hook("bin/claude-fork.ts", { tool_input: toolInput }, preload);
const forkEvent = () => events().find(row => row.event === "fork");

describe("fork hook escalation", () => {
  it.each([1, 2])("moves jev-builder to opus on the routed path after %i failure(s)", (count) => {
    failures(count);
    const output = fork(builder, online);
    expect(output.updatedInput).toMatchObject({ subagent_type: "jev-builder", description: "fix parser", model: "opus" });
    expect(output.updatedInput.prompt).toContain(ROUTING_MARKER);
    expect(forkEvent()).toMatchObject({ source: "jev", escalated: true, qaFailStreak: count });
  }, 15_000);

  it("escalates when routing fell back, changing nothing but the model", () => {
    failures(1);
    expect(fork(builder).updatedInput).toEqual({ ...builder, model: "opus" });
    expect(forkEvent()).toMatchObject({ source: "fallback", escalated: true, qaFailStreak: 1 });
  }, 15_000);

  it("escalates a task that already carries the routing marker", () => {
    failures(2);
    expect(fork(marked).updatedInput).toEqual({ ...marked, model: "opus" });
    expect(forkEvent()).toMatchObject({ escalated: true, qaFailStreak: 2 });
  }, 15_000);

  it("leaves the call alone without a failure", () => {
    expect(fork(builder)).toBeNull();
    expect(fork(marked)).toBeNull();
    const output = fork(builder, online);
    expect(output.updatedInput.model).toBeUndefined();
    expect(forkEvent()).toMatchObject({ escalated: false, qaFailStreak: 0 });
  }, 15_000);

  it("keeps a model the caller chose", () => {
    failures(1);
    expect(fork({ ...builder, model: "haiku" }, online)).toBeNull();
    expect(forkEvent()).toMatchObject({ escalated: false, qaFailStreak: 1 });
  }, 15_000);

  it("does not touch a resumed agent", () => {
    failures(1);
    expect(fork({ ...builder, resume: "abc" })).toBeNull();
  }, 15_000);

  it.each(["jev-explorer", "jev-architect"])("does not escalate %s", (agent) => {
    failures(1);
    expect(fork({ ...builder, subagent_type: agent }, online).updatedInput.model).toBeUndefined();
  }, 15_000);

  it.each([
    ["banned", "Investigate the build. Do not edit any files."],
    ["read-only", "What does the retry option do?"],
  ])("does not escalate a %s task", (_name, prompt) => {
    failures(1);
    for (const input of [{ ...builder, prompt }, { ...builder, prompt: `${prompt}\n${ROUTING_MARKER}` }]) {
      expect(fork(input)?.updatedInput?.model).toBeUndefined();
    }
  }, 15_000);

  it("does not escalate a task that was routed as read-only", () => {
    failures(1);
    const prompt = `${marked.prompt}\nThis task is read-only: do not modify files, make other changes or delegate.`;
    const output = fork({ ...builder, prompt });
    expect(output.updatedInput.subagent_type).toBe("jev-architect");
    expect(output.updatedInput.model).toBeUndefined();
  }, 15_000);

  it.each([
    ["routed", builder, online],
    ["fallback", builder, offline],
    ["marker", marked, offline],
  ])("stops escalating after three failures and tells the lead: %s", (_name, input, preload) => {
    failures(3);
    const output = fork(input, preload);
    expect(output.updatedInput?.model).toBeUndefined();
    expect(output.additionalContext).toMatch(/stop/i);
    expect(output.additionalContext).toMatch(/open findings/i);
    expect(forkEvent()).toMatchObject({ escalated: false, qaFailStreak: 3 });
  }, 15_000);

  it("keeps the stop message unscoped for runs without --unit", () => {
    failures(3);
    expect(fork(builder).additionalContext).not.toMatch(/unit|other units/i);
  }, 15_000);

  it("names the unit in the stop message and lets other units proceed", () => {
    writeEvents(Array.from({ length: 3 }, () => JSON.stringify({
      event: "qa_verdict", checkout: project, unit: "alpha", verdict: "FAIL", timestamp: new Date().toISOString(),
    })));
    const text = fork(builder).additionalContext;
    expect(text).toMatch(/unit "alpha"/);
    expect(text).toMatch(/applies to unit "alpha" only/i);
    expect(text).toMatch(/other units may proceed/i);
    expect(forkEvent()).toMatchObject({ qaFailStreak: 3 });
  }, 15_000);
});

describe("prompt hook after a failed QA run", () => {
  const context = (prompt = "Implement a retry in the HTTP client"): string =>
    hook("bin/claude-hook.ts", { prompt }, offline).additionalContext;

  it("sends the fix to jev-builder on opus", () => {
    failures(1);
    expect(context()).toMatch(/last Codex QA .*failed.*jev-builder.*opus/i);
  }, 15_000);

  it("says to stop after three failures", () => {
    failures(3);
    expect(context()).toMatch(/Codex QA .*failed 3 times.*stop.*open findings/i);
    expect(context()).not.toContain("run on opus");
  }, 15_000);

  it("says nothing without a failure", () => {
    expect(context()).not.toMatch(/last Codex QA/i);
  }, 15_000);

  it("names no unit for runs without --unit", () => {
    failures(1);
    expect(context()).not.toMatch(/unit "|other units/);
  }, 15_000);

  it("names the worst unit, which a later failure of another unit does not hide", () => {
    const at = (unit: string, minutesAgo: number) => JSON.stringify({
      event: "qa_verdict", checkout: project, unit, verdict: "FAIL", timestamp: new Date(Date.now() - minutesAgo * MINUTE).toISOString(),
    });
    writeEvents([at("alpha", 4), at("alpha", 3), at("alpha", 2), at("beta", 1)]);
    const text = context();
    expect(text).toMatch(/Codex QA for unit "alpha" .*failed 3 times.*stop/i);
    expect(text).toMatch(/applies to unit "alpha" only.*other units may proceed/i);
    expect(text).not.toContain("beta");
  }, 15_000);

  it("names the unit when sending the fix to opus", () => {
    writeEvents([JSON.stringify({ event: "qa_verdict", checkout: project, unit: "alpha", verdict: "FAIL", timestamp: new Date().toISOString() })]);
    expect(context()).toMatch(/last Codex QA for unit "alpha" .*failed.*jev-builder.*opus/i);
    expect(context()).toMatch(/applies to unit "alpha" only.*other units may proceed/i);
  }, 15_000);
});

describe("failure records that must not escalate", () => {
  const row = (extra: object) => JSON.stringify({ event: "qa_verdict", checkout: project, verdict: "FAIL", timestamp: new Date().toISOString(), ...extra });

  it("ignores every failure while Codex QA is disabled", () => {
    writeEvents([row({})]);
    process.env.JEV_CODEX_DISABLED = "1";
    try { expect(worstQaFail(project, Date.now())).toEqual({ streak: 0, unit: "" }); }
    finally { process.env.JEV_CODEX_DISABLED = "0"; }
    expect(worstQaFail(project, Date.now()).streak).toBe(1);
  });

  it("ignores another session's record but keeps its own and unscoped ones", () => {
    writeEvents([row({ sessionId: "other" }), row({ sessionId: "me" }), row({})]);
    expect(worstQaFail(project, Date.now(), "me").streak).toBe(2);
  });

  it.each(["EACCES: permission denied", "command not found: pytest", "request timed out", "requirement is unclear"])(
    "does not count an env or spec failure: %s", (text) => {
      writeEvents([row({ text })]);
      expect(worstQaFail(project, Date.now()).streak).toBe(0);
    });

  it("counts a capability failure", () => {
    writeEvents([row({ text: "AssertionError: expected 1 but received 2" })]);
    expect(worstQaFail(project, Date.now()).streak).toBe(1);
  });

  it("does not escalate the fork when the failure was an env one", () => {
    writeEvents([row({ text: "EACCES: permission denied" })]);
    expect(fork(builder)).toBeNull();
    expect(forkEvent()).toMatchObject({ escalated: false, qaFailStreak: 0 });
  }, 15_000);

  it("does not escalate the fork when the user switched QA off", () => {
    failures(1);
    const transcript = join(temp, "skip-qa.jsonl");
    writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: "QA는 하지 마. 파서 테스트 고쳐줘" } }));
    const output = hook("bin/claude-fork.ts", { tool_input: builder, transcript_path: transcript }, offline);
    expect(output?.updatedInput?.model).toBeUndefined();
    expect(forkEvent()).toMatchObject({ escalated: false, qaFailStreak: 0 });
  }, 15_000);
});
