import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { DIRECT_DENY, directGuard, pickStrategy, saveStrategy } from "../src/claude-strategy.ts";

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = realpathSync(mkdtempSync(join(tmpdir(), "jev-guard-")));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
const offline = join(temp, "offline.mjs");
writeFileSync(offline, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');

let n = 0;
let config: string;
const strategyFile = () => join(config, "jev-router", "strategy", "test.json");
const write = (over: object = {}) => {
  mkdirSync(join(config, "jev-router", "strategy"), { recursive: true });
  writeFileSync(strategyFile(), JSON.stringify({ strategy: "direct", pieces: [], confidence: "high", reason: "short and small", workflow: false, explicitDelegation: false, turnId: "t1", savedAt: Date.now(), ...over }));
};
beforeEach(() => {
  config = join(temp, `c${++n}`);
  mkdirSync(join(config, "agents"), { recursive: true });
  for (const a of ["jev-explorer", "jev-builder", "jev-architect"]) writeFileSync(join(config, "agents", `${a}.md`), `---\nname: ${a}\ntools: Read, Glob, Grep${a === "jev-builder" ? ", Edit, Write, Bash" : ""}\n---\n`);
});

let calls = 0;
function fork(tool: object, extra: object = {}, userSaid = "고쳐줘") {
  const transcript = join(config, "s.jsonl");
  writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: userSaid } }));
  const r = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(offline).href, "bin/claude-fork.ts"], {
    cwd: repo, encoding: "utf8", timeout: 10_000,
    input: JSON.stringify({ tool_input: tool, cwd: temp, session_id: "test", transcript_path: transcript, permission_mode: "default", tool_use_id: `toolu_${++calls}`, ...extra }),
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "inference", INFERENCE_API_KEY: "k" },
  });
  expect(r.status).toBe(0);
  return r.stdout.trim() ? JSON.parse(r.stdout).hookSpecificOutput : null;
}
const events = () => readFileSync(join(config, "jev-router", "events.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l)).filter(e => e.event === "fork");
const call = { subagent_type: "jev-builder", description: "d", prompt: "Fix the parser" };

describe("direct guard", () => {
  it("denies the first jev call of a direct turn, then passes", () => {
    write();
    const out = fork(call);
    expect(out.permissionDecision).toBe("deny");
    expect(out.permissionDecisionReason).toBe(DIRECT_DENY("short and small"));
    expect(fork(call)?.permissionDecision).not.toBe("deny");
    expect(events().map(e => e.directGuard)).toEqual(["denied", "passed"]);
  }, 30_000);

  it("denies once per turn: a new turnId is guarded again", () => {
    write();
    fork(call); fork(call);
    write({ turnId: "t2" });
    expect(fork(call).permissionDecision).toBe("deny");
  }, 30_000);

  it.each([
    ["explicit delegation", { explicitDelegation: true }, "skipped:explicit"],
    ["low confidence", { confidence: "low" }, "skipped:not-direct"],
    ["parallel", { strategy: "parallel" }, "skipped:not-direct"],
    ["stale", { savedAt: Date.now() - 11 * 60 * 1000 }, "skipped:stale"],
  ])("skips: %s", (_n, over, why) => {
    write(over);
    expect(fork(call)?.permissionDecision).not.toBe("deny");
    expect(events().at(-1).directGuard).toBe(why);
  }, 15_000);

  it("does not repeat a deny after the claim files are gone", () => {
    write();
    expect(fork(call).permissionDecision).toBe("deny");
    rmSync(join(config, "jev-router", "fork-claims"), { recursive: true, force: true });
    expect(fork(call)?.permissionDecision).not.toBe("deny");
  }, 15_000);

  it("a slash command after a direct/high turn is not guarded", () => {
    write();
    const r = spawnSync(join(repo, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], {
      cwd: repo, encoding: "utf8", timeout: 10_000, input: JSON.stringify({ prompt: "/clear", cwd: temp, session_id: "test" }),
      env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config, JEV_PROVIDER: "none" },
    });
    expect(r.status).toBe(0);
    expect(fork(call)?.permissionDecision).not.toBe("deny");
    expect(events().at(-1).directGuard).toBe("skipped:not-direct");
  }, 30_000);

  it("prunes strategy files older than a day on save", () => {
    process.env.CLAUDE_CONFIG_DIR = config;
    write();
    const old = join(config, "jev-router", "strategy", "old.json");
    writeFileSync(old, "{}");
    utimesSync(old, 1, 1);
    saveStrategy("test", pickStrategy("fix typo"));
    expect(existsSync(old)).toBe(false);
    expect(existsSync(strategyFile())).toBe(true);
  });

  it("skips a resume and a non-jev agent", () => {
    write();
    expect(fork({ ...call, resume: "agent-1" })?.permissionDecision).not.toBe("deny");
    expect(fork({ ...call, subagent_type: "general-purpose" })?.permissionDecision).not.toBe("deny");
    expect(directGuard("test", "x").verdict).toBe("skipped:x");
  }, 15_000);

  it("lets the ban path decide first", () => {
    write();
    const out = fork({ ...call, subagent_type: "jev-reviewer" }, {}, "코드 수정하지 마, 리뷰만");
    expect(out.permissionDecisionReason).toMatch(/Changes are forbidden/);
    expect(existsSync(join(config, "jev-router", "events.jsonl"))).toBe(false);
  }, 15_000);

  it("never throws on a missing or malformed file", () => {
    process.env.CLAUDE_CONFIG_DIR = config;
    expect(directGuard("test").verdict).toBe("skipped:no-strategy");
    mkdirSync(join(config, "jev-router", "strategy"), { recursive: true });
    writeFileSync(strategyFile(), "{not json");
    expect(directGuard("test").verdict).toBe("skipped:no-strategy");
    write({ savedAt: "x" });
    expect(directGuard("test").verdict).toBe("skipped:stale");
  });
});

describe("pickStrategy explicitDelegation and saved turn", () => {
  it("flags delegation words", () => {
    expect(pickStrategy("에이전트로 병렬 처리해줘").explicitDelegation).toBe(true);
    expect(pickStrategy("fix the typo in a.ts").explicitDelegation).toBe(false);
  });
  it("saves a turn id", () => {
    process.env.CLAUDE_CONFIG_DIR = config;
    saveStrategy("test", pickStrategy("fix typo"));
    expect(JSON.parse(readFileSync(strategyFile(), "utf8")).turnId).toBeTruthy();
  });
});
