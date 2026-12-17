import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { ROUTING_MARKER } from "../src/claude-fork-claim.ts";

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-ban-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
const offline = join(temp, "offline.mjs");
writeFileSync(offline, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');

const READ = "Read, Glob, Grep, Skill, WebFetch, WebSearch";
const WRITE = "Read, Glob, Grep, Edit, Write, Bash, Skill";
let runs = 0;

/** Runs the fork hook with its own agent definitions. Returns the hook output, or null for none. */
function fork(toolInput: object, { userSaid = "No file changes.", agents = {} as Record<string, string> } = {}) {
  const config = join(temp, `config-${++runs}`);
  mkdirSync(join(config, "agents"), { recursive: true });
  const definitions = { "jev-explorer": `tools: ${READ}`, "jev-architect": `tools: ${READ}`, "jev-builder": `tools: ${WRITE}`, ...agents };
  for (const [name, tools] of Object.entries(definitions)) {
    writeFileSync(join(config, "agents", `${name}.md`), `---\nname: ${name}\n${tools}\n---\n`);
  }
  const transcript = join(config, "session.jsonl");
  writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: userSaid } }));
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(offline).href, "bin/claude-fork.ts"], {
    cwd: repo,
    input: JSON.stringify({ tool_input: toolInput, cwd: temp, session_id: "test", transcript_path: transcript }),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key" },
    encoding: "utf8",
    timeout: 10_000,
  });
  expect(result.status).toBe(0);
  return result.stdout.trim() ? JSON.parse(result.stdout).hookSpecificOutput : null;
}

const builder = { subagent_type: "jev-builder", prompt: "Fix the failing parser test" };

describe("a hard ban takes the write tools away", () => {
  it("reroutes a writing worker when the user banned changes", () => {
    expect(fork(builder).updatedInput.subagent_type).toBe("jev-architect");
  }, 15_000);

  it("reroutes when the delegated task itself bans changes", () => {
    const output = fork({ ...builder, prompt: "Investigate the build. Do not edit any files." }, { userSaid: "빌드 봐줘" });
    expect(output.updatedInput.subagent_type).toBe("jev-architect");
  }, 15_000);

  it("keeps a read-only worker where it is", () => {
    expect(fork({ ...builder, subagent_type: "jev-explorer" }).updatedInput.subagent_type).toBe("jev-explorer");
  }, 15_000);

  it("checks the definition instead of trusting the name", () => {
    expect(fork(builder, { agents: { "jev-architect": `tools: ${WRITE}` } }).updatedInput.subagent_type).toBe("jev-explorer");
  }, 15_000);

  it.each([
    ["write tools", `tools: ${WRITE}`],
    ["no tool list, which inherits everything", "description: anything"],
  ])("denies the call when no agent is read-only: %s", (_name, definition) => {
    const output = fork(builder, { agents: { "jev-architect": definition, "jev-explorer": definition } });
    expect(output.permissionDecision).toBe("deny");
    expect(output.updatedInput).toBeUndefined();
  }, 15_000);

  it("reroutes a model-pinned call and keeps the model", () => {
    const output = fork({ ...builder, model: "opus" });
    expect(output.updatedInput).toMatchObject({ subagent_type: "jev-architect", model: "opus", prompt: builder.prompt });
  }, 15_000);

  it("reroutes a task that already carries the routing marker", () => {
    const prompt = `${builder.prompt}\n${ROUTING_MARKER}`;
    expect(fork({ ...builder, prompt }).updatedInput).toMatchObject({ subagent_type: "jev-architect", prompt });
  }, 15_000);

  it("denies resuming a writing worker", () => {
    expect(fork({ ...builder, resume: "abc" }).permissionDecision).toBe("deny");
  }, 15_000);

  it("changes nothing without a ban", () => {
    expect(fork(builder, { userSaid: "구현해줘" })).toBeNull();
    expect(fork({ ...builder, model: "opus" }, { userSaid: "구현해줘" })).toBeNull();
  }, 15_000);

  it("ships read-only definitions for the agents it reroutes to", () => {
    for (const name of ["jev-architect", "jev-explorer"]) {
      const tools = readFileSync(join(repo, ".claude/agents", `${name}.md`), "utf8").match(/^tools:(.*)$/m)![1]!;
      expect(tools).not.toMatch(/Edit|Write(?!r)\b|Bash/);
    }
  });
});

describe("jev-reviewer under a ban on changes", () => {
  const review = { subagent_type: "jev-reviewer", prompt: "Review the uncommitted changes." };
  const agents = { "jev-reviewer": "tools: Read, Glob, Grep, Bash, Skill" };

  it("is refused when the user banned changes, and points at jev-architect", () => {
    const output = fork(review, { agents });
    expect(output.permissionDecision).toBe("deny");
    expect(output.permissionDecisionReason).toContain('subagent_type: "jev-architect"');
    expect(output.permissionDecisionReason).toMatch(/git diff.*outside the repository/);
  }, 15_000);

  it("runs untouched when the user banned nothing", () => {
    expect(fork(review, { agents, userSaid: "방금 변경 리뷰해줘" })).toBeNull();
  }, 15_000);

  it("is not refused because the lead told it not to edit", () => {
    expect(fork({ ...review, prompt: "Review the diff. Do not edit any files." }, { agents, userSaid: "방금 변경 리뷰해줘" })).toBeNull();
  }, 15_000);
});
