import { execFileSync, spawnSync } from "node:child_process";
import { appendFileSync, chmodSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

const hook = join(dirname(fileURLToPath(import.meta.url)), "..", "bin", "test-guard.mjs");
const SESSION = "s1";
let temp: string, repo: string, config: string, calls: number;

const git = (...args: string[]) => execFileSync("git", ["-C", repo, "-c", "user.email=t@t", "-c", "user.name=t", ...args], { stdio: "pipe" });

beforeEach(() => {
  temp = mkdtempSync(join(tmpdir(), "jev-guard-"));
  repo = join(temp, "repo");
  config = join(temp, "config");
  calls = 0;
  mkdirSync(repo);
  writeFileSync(join(repo, "a.ts"), "a\n");
  writeFileSync(join(repo, ".gitignore"), ".env\ndist/\n");
  git("init", "-q");
  git("add", ".");
  git("commit", "-qm", "c");
  turn(0);
});
afterEach(() => rmSync(temp, { recursive: true, force: true }));

/** The lead's plan state: a turn routed to the workflow. */
function turn(since: number) {
  mkdirSync(join(config, "jev-router/plans"), { recursive: true });
  writeFileSync(join(config, `jev-router/plans/${SESSION}.json`), JSON.stringify({ turn: { transcript: "t.jsonl", since, await: "workflow" } }));
}

type Agent = { agent_id?: string; agent_type?: string };
const LEAD: Agent = {};
/** A workflow jev-builder whose first prompt carries the guard line. */
function builder(id: string, suite: object[] = [], extra: object = {}): Agent {
  const dir = join(temp, "project", SESSION, "subagents/workflows/wf_1");
  mkdirSync(dir, { recursive: true });
  const prompt = `  do it\n  [JEV guard] {"suite":[],"runFullSuite":true}\n  [JEV guard] ${JSON.stringify({ suite, ...extra })}`;
  writeFileSync(join(dir, `agent-${id}.jsonl`), [{ type: "user", message: { content: prompt } }, { type: "assistant", message: { content: [] } }].map(r => JSON.stringify(r)).join("\n"));
  return { agent_id: id, agent_type: "jev-builder" };
}

function send(event: "PreToolUse" | "PostToolUse", agent: Agent, tool: string, extra: object, env: Record<string, string> = {}) {
  const { JEV_DISABLED: _, ...base } = process.env;
  const result = spawnSync("node", [hook], {
    input: JSON.stringify({ session_id: SESSION, transcript_path: join(temp, "project", `${SESSION}.jsonl`), cwd: repo, hook_event_name: event, tool_name: tool, ...agent, ...extra }),
    env: { ...base, CLAUDE_CONFIG_DIR: config, ...env },
    encoding: "utf8",
  });
  expect(result.status).toBe(0);
  expect(result.stderr).toBe("");
  return result.stdout ? JSON.parse(result.stdout).hookSpecificOutput as { permissionDecision: string; permissionDecisionReason: string } : undefined;
}

/** PreToolUse; returns the refusal, and a `finish` that reports the run as done. */
function start(agent: Agent, command: string, input: object = {}) {
  const tool = { tool_input: { command, ...input }, tool_use_id: `toolu_${++calls}` };
  const denied = send("PreToolUse", agent, "Bash", tool);
  return { denied, finish: (response: unknown = { stdout: "", stderr: "", interrupted: false }) => send("PostToolUse", agent, "Bash", { ...tool, tool_response: response }) };
}
/** A whole Bash call; a refused one never runs. Returns the refusal reason. */
function bash(agent: Agent, command: string, input: object = {}) {
  const run = start(agent, command, input);
  if (!run.denied) run.finish();
  return run.denied?.permissionDecisionReason;
}
const edit = (agent: Agent) => send("PostToolUse", agent, "Edit", { tool_input: { file_path: join(repo, "a.ts") }, tool_response: {} });
/** True when a fresh pass is followed by a refusal of the same command after `between`. */
function refusedAfter(between: () => void, agent = builder("a1")) {
  expect(bash(agent, "npm test")).toBeUndefined();
  between();
  return bash(agent, "npm test") !== undefined;
}

describe("repeat rule", () => {
  it("refuses an unchanged tree once, naming who passed it, and allows the second attempt", () => {
    const a = builder("a1");
    expect(bash(a, "npm test")).toBeUndefined();
    expect(bash(a, "npm test")).toMatch(/already passed \(run by jev-builder a1, 0 min ago\).*run the same command once more/);
    expect(bash(a, "npm test")).toBeUndefined();
  });
  it("counts a single worker's pass for the lead, comparing the resolved directory and the exact command", () => {
    expect(bash(builder("a1"), "npm test")).toBeUndefined();
    expect(bash(LEAD, "cd '.' && npm test -- x")).toBeUndefined();
    expect(bash(LEAD, `cd '${repo}' && npm test`)).toContain("jev-builder a1");
  });
  it("still refuses after read-only commands and ignored build output", () => {
    expect(refusedAfter(() => {
      bash(LEAD, `cd ${repo} && git status --porcelain`);
      bash(LEAD, "ls -a");
      mkdirSync(join(repo, "dist"));
      writeFileSync(join(repo, "dist/out.js"), "x");
    })).toBe(true);
  });
  it.each([
    ["an Edit", () => edit({ agent_id: "r1", agent_type: "jev-reviewer" })],
    ["sed by another worker", () => bash(builder("a2"), "sed -i s/a/b/ a.ts")],
    ["an install", () => bash(LEAD, "npm ci")],
    ["a migration between the runs", () => bash(LEAD, "npm run db:migrate")],
    ["a failing command that only reaches PreToolUse", () => { start(LEAD, "npm run seed"); }],
    ["a piped command", () => bash(LEAD, "cat a.ts | tee b.ts")],
    ["a change the hooks did not see", () => appendFileSync(join(repo, "a.ts"), "b\n")],
    ["an ignored .env edit", () => writeFileSync(join(repo, ".env"), "X=1\n")],
    ["a new user turn", () => turn(100)],
  ])("allows after %s", (_, between) => expect(refusedAfter(between)).toBe(false));
  it("allows 30 minutes later", () => {
    expect(refusedAfter(() => {
      const dir = join(config, "jev-router/handoffs", SESSION, "guard");
      const file = join(dir, readdirSync(dir).find(f => f.startsWith("pass-"))!);
      const pass = JSON.parse(readFileSync(file, "utf8"));
      writeFileSync(file, JSON.stringify({ ...pass, at: pass.at - 31 * 60_000 }));
    })).toBe(false);
  });
  it("does not count a run another worker edited under", () => {
    const run = start(builder("a1"), "npm test");
    edit(builder("a2"));
    run.finish();
    expect(bash(builder("a1"), "npm test")).toBeUndefined();
  });
  it("does not count a failed, interrupted or background run, and a failed rerun leaves no pass", () => {
    const a = builder("a1");
    start(a, "npm test"); // PostToolUse never fires for a non-zero exit
    expect(bash(a, "npm test")).toBeUndefined();
    start(a, "npm run lint").finish({ interrupted: true });
    start(a, "npm run build").finish({ interrupted: false, backgroundTaskId: "b1" });
    start(a, "npm run typecheck", { run_in_background: true }).finish();
    for (const c of ["npm run lint", "npm run build", "npm run typecheck"]) expect(bash(a, c), c).toBeUndefined();
    expect(bash(a, "npm test")).toBeDefined();
    expect(start(a, "npm test").denied).toBeUndefined(); // the escape runs it, and it fails
    expect(bash(builder("a2"), "npm test")).toBeUndefined();
  });
  it("never counts a pipe, a chain or a redirection", () => {
    const a = builder("a1");
    for (const c of ["npm test | tail -5", "npm test; true", "npm test || true", "npm test > log", "npm test 2>&1"]) {
      expect(bash(a, c), c).toBeUndefined();
      expect(bash(a, c), c).toBeUndefined();
    }
  });
  it("allows without git", () => {
    rmSync(join(repo, ".git"), { recursive: true, force: true });
    expect(refusedAfter(() => {})).toBe(false);
  });
  it("allows with an untracked nested repository", () => {
    execFileSync("git", ["init", "-q", join(repo, "nested")]);
    writeFileSync(join(repo, "nested/x"), "x");
    expect(refusedAfter(() => {})).toBe(false);
  });
});

describe("full run", () => {
  const suite = [
    { cmd: "cd '.' && npm test", kind: "test", scoped: "npx vitest run <file>" },
    { cmd: "cd '.' && ./check.sh", kind: "build" },
    { cmd: "cd '.' && npm run typecheck", kind: "typecheck" },
    { cmd: "cd '.' && npm run lint" },
    { cmd: "cd '.' && pytest", kind: "test", scoped: "cd '.' && pytest" },
  ];
  it("refuses a builder the full test run and build once, with the scoped alternative", () => {
    const a = builder("a1", suite);
    expect(bash(a, "npm test")).toMatch(/belong to the lead.*npx vitest run <file>.*type check/);
    expect(bash(a, "npm test")).toBeUndefined();
    expect(bash(a, "./check.sh")).toMatch(/Run a type check instead/);
  });
  it.each([
    "npm test | tail -20",
    "npm test 2>&1 | tail -20",
    "npm test > out.log 2>&1",
    "npm test &>/dev/null; echo $?",
    "npm run typecheck && npm test",
    "cd . && npm run lint; npm test || true",
    "echo start\nnpm test",
  ])("refuses it inside %j, then allows the second attempt", (command) => {
    const a = builder("a1", suite);
    expect(bash(a, command)).toContain("belong to the lead");
    expect(bash(a, command)).toBeUndefined();
  });
  it.each([
    "npm test -- a.test.ts 2>&1 | tail",
    "npx vitest run a.test.ts && npm run typecheck",
    "npm run typecheck | tail",
    "npm run lint; pytest",
    "cd sub && npm test | tail",
    "cd $DIR && npm test | tail",
    "echo 'npm test' | cat",
    "echo \"$(npm test)\"",
    "true # ; npm test",
    "cat <<EOF\nnpm test\nEOF",
  ])("allows %j", (command) => expect(bash(builder("a1", suite), command)).toBeUndefined());
  it("allows the full run when the guard line carries the exception flag", () => {
    const a = builder("a1", suite, { runFullSuite: true });
    for (const c of ["npm test", "./check.sh | tail"]) expect(bash(a, c), c).toBeUndefined();
  });
  it("leaves the lead free and counts a builder's pass for it", () => {
    expect(bash(LEAD, "npm test | tail")).toBeUndefined();
    const a = builder("a1", suite, { runFullSuite: true });
    expect(bash(a, "./check.sh")).toBeUndefined();
    expect(bash(LEAD, `cd '${repo}' && ./check.sh`)).toContain("already passed");
  });
});

describe("guard line of the real workflow", () => {
  it("is read back from the indented prompt a workflow builder gets", async () => {
    const src = readFileSync(join(dirname(hook), "..", "workflows/jev-fanout.js"), "utf8").replace("export const", "const");
    const prompts: string[] = [];
    const plan = { fullSuite: [{ cmd: "./check.sh", kind: "test" }], tasks: ["a", "b"].map(id => ({ id, title: id, requirement: id, writes: [`${id}/`], size: "large" })) };
    await new (Object.getPrototypeOf(async () => {}).constructor)("args", "agent", "parallel", "log", src)({ request: "x" }, async (prompt: string, opts: { label: string }) => {
      prompts.push(prompt);
      return opts.label === "plan" ? plan : { ok: true };
    }, undefined, () => {});
    const a = builder("a1");
    writeFileSync(join(temp, "project", SESSION, "subagents/workflows/wf_1/agent-a1.jsonl"), JSON.stringify({ type: "user", message: { content: prompts[1]!.replaceAll("\n", "\n  ") } }));
    expect(bash(a, "./check.sh")).toContain("belong to the lead");
  });
});

describe("scope and errors", () => {
  it("leaves other agents, builders without a guard line, unrouted leads and JEV_DISABLED alone", () => {
    const none: Agent = { agent_id: "zz", agent_type: "jev-builder" };
    for (const agent of [{ agent_id: "a1", agent_type: "jev-reviewer" }, none]) expect(refusedAfter(() => {}, agent)).toBe(false);
    writeFileSync(join(config, `jev-router/plans/${SESSION}.json`), "{}");
    expect(refusedAfter(() => {}, LEAD)).toBe(false);
    turn(0);
    expect(bash(LEAD, "npm test")).toBeUndefined();
    expect(send("PreToolUse", LEAD, "Bash", { tool_input: { command: "npm test" } }, { JEV_DISABLED: "1" })).toBeUndefined();
  });
  it("finds the builder by its own transcript path too", () => {
    const a = builder("a1");
    const path = { ...a, transcript_path: join(temp, "project", SESSION, "subagents/workflows/wf_1/agent-a1.jsonl") };
    expect(refusedAfter(() => {}, path as Agent)).toBe(true);
  });
  it("allows when the state cannot be written", () => {
    const a = builder("a1");
    expect(bash(a, "npm test")).toBeUndefined();
    const dir = join(config, "jev-router/handoffs", SESSION, "guard");
    chmodSync(dir, 0o500);
    try { expect(bash(a, "npm test")).toBeUndefined(); } finally { chmodSync(dir, 0o700); }
  });
  it("allows and says nothing on broken input or state", () => {
    expect(spawnSync("node", [hook], { input: "not json", env: { ...process.env, CLAUDE_CONFIG_DIR: config }, encoding: "utf8" })).toMatchObject({ status: 0, stdout: "", stderr: "" });
    expect(refusedAfter(() => {
      const dir = join(config, "jev-router/handoffs", SESSION, "guard");
      for (const f of readdirSync(dir)) writeFileSync(join(dir, f), "{broken");
    })).toBe(false);
  });
  it("stores no command text", () => {
    bash(builder("a1"), "npm test -- SECRETNAME");
    bash(builder("a1"), "npm test -- SECRETNAME");
    const dir = join(config, "jev-router/handoffs", SESSION, "guard");
    expect(readdirSync(dir).map(f => f + readFileSync(join(dir, f), "utf8")).join()).not.toContain("SECRETNAME");
  });
});
