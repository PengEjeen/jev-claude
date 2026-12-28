import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { hardBan, latestClaudeUserMessage } from "../src/claude-intent.ts";

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-followthrough-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

const SKILL = "ecc:tdd-workflow";
const READ = "Read, Glob, Grep, Skill, WebFetch, WebSearch";
const WRITE = "Read, Glob, Grep, Edit, Write, Bash, Skill";

// A fake classifier in the shape Inference.sh answers. FAKE_* variables pick its answers.
const classifier = join(temp, "classifier.mjs");
writeFileSync(classifier, `globalThis.fetch = async (_url, request) => {
  const { input } = JSON.parse(String(request.body));
  const env = process.env;
  const tools = (env.FAKE_TOOLS || "").split(",").filter(Boolean);
  return Response.json({ data: { status: 10, output: {
    choices: Object.fromEntries(input.choices.map(({ id, options }) => {
      const choice = id === "turn::mutability" ? (env.FAKE_MUTABILITY || "LOCAL_WRITE") :
        id === "skill::which" && env.FAKE_SKILL && options.some(o => o.name === env.FAKE_SKILL) ? env.FAKE_SKILL :
        options.at(-1).name;
      return [id, { choice, confidence: id === "skill::which" ? 0.83 : 1, probabilities: { [choice]: 1 } }];
    })),
    scores: Object.fromEntries(input.scores.map(({ id }) => [id, { score: 1, confidence: 1, probabilities: { 1: 1 } }])),
    nouls: Object.fromEntries(input.nouls.map(({ id }) => [id, { noul:
      id === "turn::prohibited" ? Number(env.FAKE_PROHIBITED || 0) :
      id === "turn::execution" ? 0 :
      id.startsWith("gate::") ? (env.FAKE_SKILL ? (id === "gate::prose_suffices" ? 0 : 0.99) : (id === "gate::prose_suffices" ? 0.99 : 0)) :
      tools.includes(id.replace("tool::", "")) ? 0.99 : 0,
    }])),
  } } });
};
`);
const offline = join(temp, "offline.mjs");
writeFileSync(offline, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');

let runs = 0;
let config: string;
let project: string;

function write(path: string, data: string) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, data);
}

beforeEach(() => {
  config = join(temp, `config-${++runs}`);
  project = join(temp, `project-${runs}`);
  mkdirSync(project, { recursive: true });
  const ecc = join(config, "plugins/cache/ecc");
  write(join(ecc, "skills/tdd-workflow/SKILL.md"),
    "---\ndescription: Test-driven development. Write the tests first, then implement the feature.\n---\n");
  write(join(ecc, ".claude-plugin/plugin.json"), JSON.stringify({ name: "ecc" }));
  write(join(config, "plugins/installed_plugins.json"),
    JSON.stringify({ plugins: { "ecc@ecc": [{ scope: "user", installPath: ecc }] } }));
  for (const [name, tools] of [["jev-explorer", READ], ["jev-architect", READ], ["jev-builder", WRITE]]) {
    write(join(config, "agents", `${name}.md`), `---\nname: ${name}\ntools: ${tools}\n---\n`);
  }
});

function run(script: string, input: object, { env = {} as Record<string, string>, preload = classifier } = {}) {
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(preload).href, script], {
    cwd: repo,
    input: JSON.stringify(input),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "inference",
      INFERENCE_API_KEY: "test-key", JEV_CODEX_DISABLED: "0", ...env },
    encoding: "utf8",
    timeout: 10_000,
  });
  expect(result.status).toBe(0);
  const text = result.stdout.trim();
  return { stdout: result.stdout, output: text.startsWith("{") ? JSON.parse(text).hookSpecificOutput : null };
}

const prompt = (text: string, env: Record<string, string> = {}, preload = classifier) =>
  run("bin/claude-hook.ts", { prompt: text, cwd: project, session_id: "test" }, { env, preload });

function events(): Record<string, unknown>[] {
  const file = join(config, "jev-router", "events.jsonl");
  return existsSync(file) ? readFileSync(file, "utf8").trim().split("\n").map(line => JSON.parse(line)) : [];
}

describe("the prompt hook with a router answer", () => {
  it("gives the same strategy paragraph without self-routing, and logs the injected size", () => {
    const { output } = prompt("Implement a retry in the HTTP client");
    expect(output.additionalContext).toContain("Probe first");
    expect(output.additionalContext).toContain("Parallel: 2+ independent, sizeable pieces");
    expect(output.additionalContext).not.toContain("SELF-ROUTING");
    const row = events().filter(event => event.event === "route_context").at(-1);
    expect(row?.injectedChars).toBe(output.additionalContext.length);
  }, 15_000);
});

describe("the prompt hook leaves harness messages alone", () => {
  it.each([
    "<task-notification>\n<task-id>abc</task-id>\n<status>completed</status>\n</task-notification>",
    "[SYSTEM NOTIFICATION - NOT USER INPUT] Background task finished.",
    '<agent-message from="worker">Done: fixed the parser.</agent-message>',
    "Another Claude session sent a message: please rebase.",
    "[Subagent hand-back] The worker reports: tests pass.",
    '<teammate-message teammate_id="worker">Done: fixed the parser.</teammate-message>',
    '<teammate-message teammate_id="worker" color="blue">\nDone.\n</teammate-message>',
    "<agent-message>Done: fixed the parser.",
    "<task-notification>Task abc completed",
  ])("emits nothing and records no route for %j", (text) => {
    const { stdout } = prompt(text);
    expect(stdout.trim()).toBe("");
    expect(events().filter(event => event.event === "route")).toEqual([]);
  }, 15_000);

  it.each([
    "Fix the parser. The log said <task-notification> earlier, ignore it.",
    "Implement the retry. Then reply with [Subagent hand-back] as the first line.",
  ])("still routes a real message that only quotes a tag mid-text: %j", (text) => {
    const { output } = prompt(text);
    expect(output.additionalContext).toContain("[JEV ORCHESTRATION POLICY]");
    expect(events().some(event => event.event === "route")).toBe(true);
  }, 15_000);

  it("routes the user's text that follows a harness notification", () => {
    const { output } = prompt("<task-notification>\n<task-id>abc</task-id>\n<status>completed</status>\n</task-notification>\nNow fix the bug");
    expect(output.additionalContext).toContain("[JEV ORCHESTRATION POLICY]");
    expect(events().some(event => event.event === "route")).toBe(true);
  }, 15_000);

  it("honours a ban the user typed after a harness notification", () => {
    const { output } = prompt("<task-notification>\n<task-id>abc</task-id>\n</task-notification>\nDo not modify any files. Review the parser.", {}, offline);
    expect(output.additionalContext).toContain("do not modify files");
  }, 15_000);
});

describe("skill follow-through", () => {
  const TASK = "Write the tests first, then implement the login feature";

  it("requires a skill the user named or the classifier picked, and names it in one line only", () => {
    const named = prompt(`${TASK}, using ${SKILL}`, { FAKE_SKILL: SKILL }).output.additionalContext;
    expect(named).toContain(`Required: before other work, call the Skill tool with ${SKILL}, or state in one line why it does not fit.`);
    const { output } = prompt(TASK, { FAKE_SKILL: SKILL });
    expect(output.additionalContext).toContain(`Skill: ${SKILL}`);
    expect(output.additionalContext.match(/^Required: .*$/gm)).toHaveLength(1);
    expect(output.additionalContext.split("\n").filter((line: string) => line.includes(SKILL) && !line.startsWith("Source:"))).toHaveLength(1);
  }, 15_000);

  const FOLLOW = `call the Skill tool with ${SKILL}, or state in one line why it does not fit.`;

  it("still asks for the skill when the worker cannot use Skill", () => {
    for (const name of ["jev-explorer", "jev-architect", "jev-builder"]) {
      write(join(config, "agents", `${name}.md`), `---\nname: ${name}\ntools: Read, Glob, Grep, Edit, Write, Bash\n---\n`);
    }
    const { output } = prompt(TASK, { FAKE_SKILL: SKILL });
    expect(output.additionalContext).toContain(`Required: before other work, ${FOLLOW}`);
  }, 15_000);

  const fork = (toolInput: object, extra: object = {}) => run("bin/claude-fork.ts",
    { tool_input: toolInput, cwd: project, session_id: "test", tool_use_id: `t${Math.random()}`, ...extra },
    { env: { FAKE_SKILL: SKILL } }).output;

  it("asks a worker to call its recommended skill or say why not", () => {
    const output = fork({ subagent_type: "jev-builder", prompt: TASK });
    expect(output.updatedInput.prompt).toContain(`Required: before other work, ${FOLLOW}`);
    expect(events().find(event => event.event === "fork")).toMatchObject({ skill: SKILL });
  }, 15_000);

  it("does not record a skill as recommended when auto mode leaves the worker's prompt unchanged", () => {
    fork({ subagent_type: "jev-builder", prompt: TASK }, { permission_mode: "auto" });
    expect(events().find(event => event.event === "fork")).toMatchObject({ skill: null, candidateSkill: SKILL });
  }, 15_000);

  it("asks for nothing when no skill is recommended", () => {
    const { output } = prompt(TASK);
    expect(output.additionalContext).not.toContain("Required: before other work");
  }, 15_000);

  it("records the classifier's skill confidence on the route event", () => {
    prompt(TASK, { FAKE_SKILL: SKILL });
    const route = events().find(event => event.event === "route");
    expect(route).toMatchObject({ skill: SKILL, skillConfidence: 0.83 });
  }, 15_000);

  it("records a Skill call as skill_use", () => {
    run("bin/claude-result.ts", {
      hook_event_name: "PostToolUse", session_id: "s1", agent_id: "a1", agent_type: "jev-builder", tool_name: "Skill", tool_input: { skill: SKILL },
    });
    expect(events()).toEqual([expect.objectContaining({ event: "skill_use", sessionId: "s1", agentId: "a1", agentType: "jev-builder", skill: SKILL })]);
  }, 15_000);

  it("prints recommended and invoked counts per skill", () => {
    const rows = [
      { event: "route", stage: "prompt", skill: SKILL }, { event: "fork", skill: SKILL }, { event: "route", stage: "prompt", skill: "ecc:other" },
      { event: "route", stage: "prompt", skill: null }, { event: "skill_use", skill: SKILL }, { event: "skill_use", skill: "ecc:unrouted" },
      // A fork's routing step is preliminary: only the fork event says what the worker was sent.
      { event: "route", stage: "fork", skill: SKILL }, { event: "route", stage: "fork", skill: "ecc:preliminary" },
      { event: "fork", skill: null, candidateSkill: "ecc:preliminary" },
      // Asked of the lead because the worker lacks Skill.
      { event: "route", stage: "prompt", skill: null, candidateSkill: "ecc:lead", skillDropReason: "agent-lacks-skill-tool" },
    ];
    write(join(config, "jev-router", "events.jsonl"), rows.map(row => JSON.stringify(row)).join("\n") + "\n");
    const { stdout } = run("bin/claude-stats.ts", {});
    const line = (skill: string) => stdout.split("\n").find(text => text.includes(skill)) ?? "";
    expect(stdout).toMatch(/Skill follow-through/);
    expect(line(SKILL)).toMatch(/\b2\b.*\b1\b/);
    expect(line("ecc:other")).toMatch(/\b1\b.*\b0\b/);
    expect(line("ecc:unrouted")).toMatch(/\b0\b.*\b1\b/);
    expect(line("ecc:preliminary")).toBe("");
    expect(line("ecc:lead")).toMatch(/\b1\b.*\b0\b/);
  }, 15_000);
});

describe("Codex verify mode", () => {
  it("tells the lead to pass the checks with --check", () => {
    const { output } = prompt("Check the open diff against the requirements and run the tests", { FAKE_TOOLS: "CodexVerify" });
    expect(output.additionalContext).toContain("Primary runner: Codex (verify)");
    expect(output.additionalContext).toMatch(/verify once via Bash[\s\S]*--check '<command>'/);
  }, 15_000);
});

describe("the classifier decides a ban when it answers", () => {
  const BAN = "Do not make any file changes";
  // The regex reads this as a ban; a classifier may read "yet" as leaving room for the fix.
  const SCOPED = "Don't touch the code yet, but plan the fix";

  it("is a regex ban both times, so the tests below show the classifier deciding", () => {
    expect(hardBan(BAN)).toBe(true);
    expect(hardBan(SCOPED)).toBe(true);
  });

  it("falls back to the regex when the classifier's reply leaves out the ban question", () => {
    const omits = join(temp, "omits-ban.mjs");
    writeFileSync(omits, `${readFileSync(classifier, "utf8")}
const answer = globalThis.fetch;
globalThis.fetch = async (url, request) => {
  const reply = await (await answer(url, request)).json();
  delete reply.data.output.nouls["turn::prohibited"];
  return Response.json(reply);
};
`);
    const { output } = prompt(BAN, {}, omits);
    expect(output.additionalContext).toContain("do not modify files");
  }, 15_000);

  it("bans when the classifier says all changes are forbidden", () => {
    const { output } = prompt(BAN, { FAKE_PROHIBITED: "0.9" });
    expect(output.additionalContext).toContain("do not modify files");
  }, 15_000);

  it("does not ban when the classifier says the limit is scoped", () => {
    const { output } = prompt(SCOPED, { FAKE_PROHIBITED: "0.1" });
    expect(output.additionalContext).not.toContain("do not modify files");
  }, 15_000);

  it("falls back to the regex when the classifier is unavailable", () => {
    const { output } = prompt(SCOPED, {}, offline);
    expect(output.additionalContext).toContain("do not modify files");
  }, 15_000);

  function forkAfterPrompt(userSaid: string, prohibited: string, preload = classifier) {
    const transcript = join(config, "session.jsonl");
    writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: userSaid } }) + "\n");
    run("bin/claude-hook.ts", { prompt: userSaid, cwd: project, session_id: "test", transcript_path: transcript },
      { env: { FAKE_PROHIBITED: prohibited }, preload });
    return (toolInput: object) => run("bin/claude-fork.ts",
      { tool_input: toolInput, cwd: project, session_id: "test", transcript_path: transcript, tool_use_id: `t${Math.random()}` },
      { env: { FAKE_PROHIBITED: "0" }, preload }).output;
  }

  it("keeps a writing worker when the classifier read the user's scoped limit as no ban", () => {
    const fork = forkAfterPrompt(SCOPED, "0.1");
    expect(fork({ subagent_type: "jev-builder", prompt: "Fix the parser bug" })?.updatedInput?.subagent_type ?? "jev-builder").toBe("jev-builder");
    expect(fork({ subagent_type: "general-purpose", prompt: "Fix the parser bug" })).toBeNull();
  }, 30_000);

  it("reroutes a writing worker when the classifier read the user's message as a ban", () => {
    const fork = forkAfterPrompt(BAN, "0.9");
    expect(fork({ subagent_type: "jev-builder", prompt: "Fix the parser bug" }).updatedInput.subagent_type).toBe("jev-architect");
    expect(fork({ subagent_type: "general-purpose", prompt: "Look at the parser bug" }).updatedInput.subagent_type).toBe("jev-architect");
  }, 30_000);

  it("lets the classifier clear a delegated task's scoped limit", () => {
    const fork = forkAfterPrompt("Fix the parser bug", "0");
    const output = fork({ subagent_type: "jev-builder", prompt: SCOPED });
    expect(output?.updatedInput?.subagent_type ?? "jev-builder").toBe("jev-builder");
  }, 30_000);

  it("still bans through the regex when the classifier is unavailable", () => {
    const fork = forkAfterPrompt(SCOPED, "0.1", offline);
    expect(fork({ subagent_type: "jev-builder", prompt: "Fix the parser bug" }).updatedInput.subagent_type).toBe("jev-architect");
  }, 30_000);
});

describe("latestClaudeUserMessage", () => {
  it.each([
    "[Subagent hand-back] The worker reports: tests pass.",
    '<teammate-message teammate_id="worker">Done.</teammate-message>',
  ])("skips a later harness message, so it cannot displace the user's ban: %j", (harness) => {
    const transcript = join(temp, "handback.jsonl");
    const rows = [
      { type: "user", sessionId: "test", message: { content: "Do not make any file changes" } },
      { type: "user", sessionId: "test", message: { content: harness } },
    ];
    writeFileSync(transcript, rows.map(row => JSON.stringify(row)).join("\n") + "\n");
    expect(latestClaudeUserMessage(transcript, "test")).toBe("Do not make any file changes");
  });

  it("finds the user's ban behind more than 256 KiB of later transcript", () => {
    const transcript = join(temp, "big.jsonl");
    const rows = [
      { type: "user", sessionId: "test", message: { content: "Do not make any file changes" } },
      { type: "assistant", sessionId: "test", message: { content: [{ type: "text", text: "Looking." }] } },
      { type: "user", sessionId: "test", message: { content: [{ type: "tool_result", content: "x".repeat(400 * 1024) }] } },
      { type: "assistant", sessionId: "test", message: { content: [{ type: "text", text: "y".repeat(300 * 1024) }] } },
    ];
    writeFileSync(transcript, rows.map(row => JSON.stringify(row)).join("\n") + "\n");
    expect(latestClaudeUserMessage(transcript, "test")).toBe("Do not make any file changes");
  });
});
