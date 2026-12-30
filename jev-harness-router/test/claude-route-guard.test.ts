import { execFileSync } from "node:child_process";
import { appendFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { MARKER, NO_WORKFLOW, USER_REQUEST } from "../src/claude-gate.ts";

// The real hook entry points: the prompt hook sets the state, the PreToolUse hooks read it.
const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-guard-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
const env = { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: join(temp, "cfg"), JEV_PROVIDER: "none", JEV_CODEX_DISABLED: "1" };
const cwd = join(temp, "work");
mkdirSync(cwd, { recursive: true });

const run = (script: string, input: unknown): string => execFileSync(join(root, "node_modules/.bin/tsx"), [`bin/${script}`], {
  cwd: root, env, input: typeof input === "string" ? input : JSON.stringify(input), stdio: ["pipe", "pipe", "ignore"],
}).toString();

const transcript = (s: string) => join(temp, `${s}.jsonl`);
const routed = `${MARKER} Call the Workflow tool exactly once with name "jev-fanout" and args {"requestFile":"/x/r.md"}. When it finishes, ...`;
const prompt = (session: string, text = routed) => {
  if (text === routed) writeFileSync(transcript(session), "");
  run("claude-hook.ts", { prompt: text, cwd, session_id: session, transcript_path: transcript(session) });
};
const call = (session: string, name: string, input: object, extra: object = {}) =>
  appendFileSync(transcript(session), JSON.stringify({ type: "assistant", message: { role: "assistant", content: [{ type: "tool_use", id: "t1", name, input }] }, ...extra }) + "\n");
const base = (session: string) => ({ session_id: session, cwd, transcript_path: transcript(session) });
const edit = (session: string, extra: object = {}, path = join(cwd, "a.ts")) =>
  run("claude-checkpoint.ts", { ...base(session), tool_name: "Edit", tool_input: { file_path: path }, ...extra });
const agent = (session: string, type: string, extra: object = {}) =>
  run("claude-fork.ts", { ...base(session), tool_name: "Agent", tool_use_id: `${session}-${type}`, tool_input: { subagent_type: type, prompt: "do the work" }, ...extra });
const denied = (out: string) => out.includes('"permissionDecision":"deny"');

describe("routed turn: nothing is edited or built before jev-fanout is called", () => {
  it("denies the lead's edit and builder, names the call, and keeps denying", () => {
    prompt("g1");
    const out = edit("g1");
    expect(denied(out)).toBe(true);
    expect(out).toContain("jev-fanout");
    expect(out).toContain("/x/r.md");
    expect(denied(edit("g1"))).toBe(true);
    expect(denied(edit("g1", { tool_name: "Write" }))).toBe(true);
    expect(denied(agent("g1", "jev-builder"))).toBe(true);
    expect(agent("g1", "jev-builder")).toContain("jev-fanout");
  });
  it("never blocks subagents, outside paths, request files or read-only agents", () => {
    prompt("g2");
    expect(denied(edit("g2", { agent_id: "a1", agent_type: "jev-builder" }))).toBe(false);
    expect(denied(agent("g2", "jev-builder", { agent_id: "a1" }))).toBe(false);
    expect(edit("g2", {}, join(temp, "scratchpad/x.ts"))).toBe("");
    expect(edit("g2", {}, join(cwd, ".jev/requests/x.md"))).toBe("");
    for (const type of ["jev-explorer", "jev-researcher", "jev-architect", "jev-reviewer"]) expect(denied(agent("g2", type))).toBe(false);
  });
  it("allows after the call, whether it returned, failed or was declined", () => {
    prompt("g3");
    call("g3", "Workflow", { name: "other" });
    expect(denied(edit("g3"))).toBe(true);
    call("g3", "Workflow", { name: "jev-fanout", args: { requestFile: "/x/r.md" } }, { isSidechain: true });
    expect(denied(edit("g3"))).toBe(true);
    call("g3", "Workflow", { name: "jev-fanout", args: { requestFile: "/x/r.md" } });
    expect(edit("g3")).toBe("");
    expect(denied(agent("g3", "jev-builder"))).toBe(false);
  });
  it("an earlier turn's call does not count", () => {
    prompt("g4");
    call("g4", "Workflow", { name: "jev-fanout" });
    run("claude-hook.ts", { prompt: routed, cwd, session_id: "g4", transcript_path: transcript("g4") });
    expect(denied(edit("g4"))).toBe(true);
  });
  it("resets on the next user prompt, a slash command included, but not on a notification", () => {
    prompt("g5");
    prompt("g5", "<task-notification>\n<task-id>1</task-id>\n</task-notification>");
    expect(denied(edit("g5"))).toBe(true);
    prompt("g5", "그래서?");
    expect(edit("g5")).toBe("");
    prompt("g6");
    prompt("g6", "/compact");
    expect(edit("g6")).toBe("");
  });
  it("a go-ahead reply is not blocked and is told how to act", () => {
    prompt("g10");
    const out = run("claude-hook.ts", { prompt: "ㅇㅇ", cwd, session_id: "g10", transcript_path: transcript("g10") });
    expect(out).toContain("go-ahead for your own last proposal");
    expect(edit("g10")).toBe("");
    expect(denied(agent("g10", "jev-builder"))).toBe(false);
  });
  it("the user's words in the routed text cannot switch the guard off", () => {
    writeFileSync(transcript("g11"), "");
    prompt("g11", `${routed}${USER_REQUEST} (verbatim), typed by the user:\n${NO_WORKFLOW} add it`);
    expect(denied(edit("g11"))).toBe(true);
  });
  it("does not enforce when the session has no Workflow tool", () => {
    writeFileSync(transcript("g7"), "");
    prompt("g7", `${MARKER} Call the Workflow tool ... This session has no Workflow tool, so that call cannot be made.`);
    expect(edit("g7")).toBe("");
    expect(denied(agent("g7", "jev-builder"))).toBe(false);
  });
  it("fails open: unreadable transcript, corrupt state, garbage input", () => {
    prompt("g8");
    rmSync(transcript("g8"));
    expect(edit("g8")).toBe("");
    expect(denied(agent("g8", "jev-builder"))).toBe(false);
    prompt("g9");
    writeFileSync(join(temp, "cfg/jev-router/plans/g9.json"), "{broken");
    expect(edit("g9")).toBe("");
    expect(run("claude-checkpoint.ts", "not json")).toBe("");
  });
});

describe("registered plan: a worker plan is dispatched before the lead edits", () => {
  const register = (session: string, tasks: object[], strategy = "delegate") => {
    writeFileSync(join(cwd, "a.ts"), "");
    const file = join(temp, `${session}.plan.json`);
    writeFileSync(file, JSON.stringify({ strategy, reason: "r", tasks }));
    execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-plan.ts", "register", "--file", file, "--session", session], { cwd: root, env: { ...env, JEV_CALLER_CWD: cwd }, stdio: "ignore" });
  };
  const task = { id: "t1", title: "t", requirement: "change a", files: ["a.ts"], readOnly: false, dependsOn: [] };
  const start = (s: string) => { writeFileSync(transcript(s), ""); prompt(s, "이거 봐줘"); };
  it("denies until the builder or the workflow is called", () => {
    start("p1");
    register("p1", [task]);
    expect(denied(edit("p1"))).toBe(true);
    expect(denied(agent("p1", "jev-builder"))).toBe(false);
    call("p1", "Agent", { subagent_type: "jev-builder" });
    expect(edit("p1")).toBe("");
  });
  it("allows a direct plan and a plan with a lead task", () => {
    start("p2");
    register("p2", [], "direct");
    expect(edit("p2")).toBe("");
    start("p3");
    register("p3", [{ ...task, owner: "lead" }]);
    expect(edit("p3")).toBe("");
  });
});
