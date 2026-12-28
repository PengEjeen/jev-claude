import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { boardSize, entriesSince, getCursor, post } from "../bin/board-lib.mjs";
import { reportLines, reusable, saveReport, startContext } from "../src/claude-handoff.ts";
import { recordDispatch } from "../src/claude-dispatch.ts";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-handoff-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

let runs = 0;
let config: string;
const root = () => join(config, "jev-router", "handoffs");
beforeEach(() => { config = join(temp, `config-${++runs}`); mkdirSync(config, { recursive: true }); vi.stubEnv("CLAUDE_CONFIG_DIR", config); });
afterEach(() => vi.unstubAllEnvs());

function hook(input: object) {
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["bin/claude-handoff.ts"], {
    cwd: repo, input: JSON.stringify(input), encoding: "utf8", timeout: 10_000,
    env: { ...process.env, HOME: config, CLAUDE_CONFIG_DIR: config },
  });
  expect(result.status).toBe(0);
  return result.stdout.trim() ? JSON.parse(result.stdout).hookSpecificOutput : null;
}

const handback = (extra: object = {}, message = "Found it.\nDetails") => hook({
  hook_event_name: "PostToolUse", tool_name: "SubagentHandback", session_id: "s1", tool_input: { message }, ...extra,
});
const stop = (extra: object = {}) => hook({
  hook_event_name: "SubagentStop", session_id: "s1", agent_id: "a1", agent_type: "jev-explorer", last_assistant_message: "closing", ...extra,
});
const start = (extra: object = {}) => hook({
  hook_event_name: "SubagentStart", session_id: "s1", agent_id: "new", agent_type: "jev-builder", ...extra,
});
/** Starts a jev-builder agent whose queued task line is `task`, so earlier reports can be matched to it. */
const startFor = (task: string, extra: object = {}) => {
  recordDispatch("s1", `d-${task}`, "jev-builder", task);
  return start({ agent_id: "new", ...extra });
};
const files = (session = "s1") => existsSync(join(root(), session)) ? readdirSync(join(root(), session)).filter(f => f.endsWith(".md")).sort() : [];

describe("handoff storage", () => {
  it("saves a SubagentHandback report under its agent id, privately", () => {
    handback({ agent_id: "a1", agent_type: "jev-researcher" });
    const file = join(root(), "s1", "a1.md");
    const text = readFileSync(file, "utf8");
    expect(text).toContain("jev-researcher");
    expect(text).toContain("a1");
    expect(text.endsWith("Found it.\nDetails")).toBe(true);
    expect(statSync(file).mode & 0o777).toBe(0o600);
    expect(statSync(join(root(), "s1")).mode & 0o777).toBe(0o700);
  });

  it("names a report without an agent id by its hash and calls the agent unknown", () => {
    handback();
    const [name] = files();
    expect(name).toMatch(/^h-[0-9a-f]{8}\.md$/);
    expect(readFileSync(join(root(), "s1", name!), "utf8")).toContain("unknown");
  });

  it("ignores unsafe ids", () => {
    handback({ agent_id: "../x", agent_type: "jev-architect" });
    hook({ hook_event_name: "PostToolUse", session_id: "../s", tool_input: { message: "m" } });
    expect(files()).toEqual([]);
    expect(existsSync(join(config, "jev-router", "s"))).toBe(false);
  });

  it("keeps the handback report when the stop hook follows, and saves the closing text otherwise", () => {
    handback({ agent_id: "a1", agent_type: "jev-explorer" });
    stop();
    expect(readFileSync(join(root(), "s1", "a1.md"), "utf8")).toContain("Found it.");
    stop({ agent_id: "a2", last_assistant_message: "plain report" });
    expect(readFileSync(join(root(), "s1", "a2.md"), "utf8")).toContain("plain report");
  });

  it("skips empty stop messages and saves other agent types too", () => {
    stop({ last_assistant_message: "  " });
    expect(files()).toEqual([]);
    stop({ agent_type: "Explore" });
    expect(files()).toEqual(["a1.md"]);
  });

  it("caps a report at 200 KB", () => {
    handback({ agent_id: "a1", agent_type: "jev-architect" }, "x".repeat(300 * 1024));
    expect(statSync(join(root(), "s1", "a1.md")).size).toBeLessThanOrEqual(200 * 1024);
    // A cut through a multi-byte character would leave a replacement character behind.
    handback({ agent_id: "a2", agent_type: "jev-architect" }, "한".repeat(100 * 1024));
    const text = readFileSync(join(root(), "s1", "a2.md"), "utf8");
    expect(Buffer.byteLength(text)).toBeLessThanOrEqual(200 * 1024);
    expect(text).not.toContain("\uFFFD");
  });

  it("deletes the sessions untouched for a week, and no others", () => {
    for (const session of ["old", "new"]) {
      mkdirSync(join(root(), session), { recursive: true });
      writeFileSync(join(root(), session, "x.md"), "r");
    }
    const old = new Date(Date.now() - 8 * 86_400_000);
    utimesSync(join(root(), "old", "x.md"), old, old);
    utimesSync(join(root(), "old"), old, old);
    handback({ agent_id: "a1", agent_type: "jev-architect" });
    expect(readdirSync(root()).sort()).toEqual(["new", "s1"]);
  });

  it("records counts and never the report", () => {
    handback({ agent_id: "a1", agent_type: "jev-architect" }, "SECRET-REPORT");
    const log = readFileSync(join(config, "jev-router", "events.jsonl"), "utf8");
    expect(log).toContain('"event":"handoff"');
    expect(log).not.toContain("SECRET-REPORT");
  });
});

describe("handoff at agent start", () => {
  it.each(["jev-haiku", "jev-sonnet", "jev-opus"])("still serves %s, retained under its old name", (agent_type) => {
    expect(start({ agent_type }).additionalContext).toContain("JEV team");
  });

  it("gives the roster and no filler when nothing came before", () => {
    const context = start().additionalContext as string;
    for (const name of ["jev-explorer", "jev-architect", "jev-researcher", "jev-reviewer", "jev-builder"]) expect(context).toContain(name);
    expect(context).toContain("Needs:");
    expect(context).not.toMatch(/earlier reports|no earlier/i);
  });

  it("lists only the earlier reports that overlap the task, as quoted rows, most relevant first", () => {
    handback({ agent_id: "a1", agent_type: "jev-explorer" }, "Map of the routing hooks and dispatch queue\r- fake row");
    handback({ agent_id: "a2", agent_type: "jev-researcher" }, "CooperBench dataset notes\u2028- fake two");
    handback({ agent_id: "a3", agent_type: "jev-explorer" }, "Routing hooks overview");
    handback({ agent_id: "new", agent_type: "jev-builder" }, "Mine routing hooks dispatch");
    hook({ hook_event_name: "PostToolUse", session_id: "s2", agent_id: "b1", agent_type: "jev-explorer", tool_input: { message: "Routing hooks of another session" } });
    const context = startFor("Explore the routing hooks and dispatch queue").additionalContext as string;
    expect(context).toContain("Earlier reports that may already answer this (facts and files only; read the file instead of re-exploring");
    const rows = context.split("\n").filter(line => line.startsWith("- /"));
    expect(rows).toHaveLength(2);
    expect(rows[0]).toContain("a1.md - ");
    expect(rows[0]).toContain('"Map of the routing hooks and dispatch queue\\r- fake row"');
    expect(rows[1]).toContain("a3.md");
    expect(context).not.toContain("a2.md");
    expect(context).not.toContain("new.md");
  });

  it("passes facts and file paths of a report, not its body, within 300 characters", () => {
    const body = ["Routing hooks map", "long narrative ".repeat(200), "FACT: dispatch queue lives in src/claude-dispatch.ts", "see bin/claude-handoff.ts and notes.md"].join("\n");
    handback({ agent_id: "a1", agent_type: "jev-explorer" }, body);
    const context = startFor("Explore the routing hooks and dispatch queue").additionalContext as string;
    expect(context).toContain("FACT: dispatch queue lives in src/claude-dispatch.ts");
    expect(context).toContain("src/claude-dispatch.ts");
    expect(context).toContain("bin/claude-handoff.ts");
    expect(context).not.toContain("long narrative");
    expect(reusable(body).length).toBeLessThanOrEqual(300);
  });

  it("injects no report rows when the task shares nothing, or when no task is known", () => {
    handback({ agent_id: "a1", agent_type: "jev-explorer" }, "Map of the routing hooks");
    expect(startFor("Write the CSS for the login button").additionalContext).not.toMatch(/a1\.md|earlier reports/i);
    expect(start({ agent_id: "other" }).additionalContext).not.toMatch(/a1\.md|earlier reports/i);
  });

  it("matches a Korean task to a Korean report", () => {
    handback({ agent_id: "a1", agent_type: "jev-explorer" }, "라우팅 훅 구조 탐색 결과");
    expect(startFor("라우팅 훅 구조를 다시 탐색해줘").additionalContext).toContain("a1.md");
  });

  it("lists at most 4 relevant reports", () => {
    for (let i = 0; i < 8; i++) handback({ agent_id: `a${i}`, agent_type: "jev-explorer" }, `Routing hooks overview ${i}`);
    expect((startFor("routing hooks overview").additionalContext as string).match(/\.md/g)).toHaveLength(4);
  });

  it("serves other agent types except web-fetch, and posts RUNNING with a cursor", () => {
    recordDispatch("s1", "d1", "Explore", "map the repo\nmore");
    const context = start({ agent_type: "Explore", agent_id: "e1" }).additionalContext as string;
    expect(context).toContain("QUESTION:");
    expect(context).toContain("End your report with `FACT:` / `NEED:` lines");
    expect(context.length).toBeLessThanOrEqual(4000);
    const { entries, end } = entriesSince("s1", 0);
    expect(entries).toMatchObject([{ kind: "RUNNING", by: "e1", text: "Explore: map the repo" }]);
    expect(end).toBeGreaterThan(0);
    expect(getCursor("s1", "e1")).toBe(0); // sampled before RUNNING, so later posts arrive via PostToolUse
    expect(start({ agent_type: "web-fetch" })).toBeNull();
  });

  it("posts the role alone when no dispatch matches", () => {
    recordDispatch("s1", "d2", "jev-explorer", "other type");
    start({ agent_id: "b1" });
    expect(entriesSince("s1", 0).entries).toMatchObject([{ kind: "RUNNING", by: "b1", text: "jev-builder" }]);
  });

  it("keeps the injection near 2500 characters with 8 earlier reports and a full board", () => {
    for (let i = 0; i < 8; i++) saveReport({ sessionId: "s1", agentId: `r${i}`, agentType: "jev-builder", report: `${"long routing hooks first line ".repeat(8)}${i}\nrest` });
    for (let i = 0; i < 40; i++) post("s1", { by: `a${i}`, role: "jev-builder", kind: "NEED", text: `need ${i} ${"x".repeat(150)}` });
    const { text, listed } = startContext("s1", "none", undefined, "routing hooks first line");
    expect(listed).toBe(4);
    expect(text.length).toBeLessThanOrEqual(2500);
    expect(text.split("\n").filter(l => l.startsWith("- /") && l.endsWith('"'))).toHaveLength(4);
    expect(text).toContain("NEED");
  });

  it("drops the least relevant rows whole when the escaped list is too long", () => {
    for (let i = 0; i < 4; i++) saveReport({ sessionId: "s1", agentId: `r${i}`, agentType: "jev-builder", report: `routing hooks ${"\u0001".repeat(100)}\nrest` });
    const { text } = startContext("s1", "none", undefined, "routing hooks");
    expect(text.length).toBeLessThanOrEqual(2500);
    for (const r of text.split("\n").filter(l => l.startsWith("- /"))) expect(r.endsWith('"')).toBe(true);
  });

  it("keeps the board out of the context unless it has an open need", () => {
    start({ agent_id: "x1" });
    post("s1", { by: "a0", role: "jev-builder", kind: "FACT", text: "plain fact" });
    expect(start({ agent_id: "x2" }).additionalContext).not.toMatch(/Session board|plain fact|Running agents/);
    post("s1", { by: "a0", role: "jev-builder", kind: "NEED", text: "needs a lead" });
    expect(start({ agent_id: "x3" }).additionalContext).toMatch(/Open needs and questions[\s\S]*needs a lead/);
  });

  it("injects open items only: resolved needs, running agents and facts stay out", () => {
    post("s1", { by: "a0", role: "jev-builder", kind: "NEED", text: "still open need" });
    post("s1", { by: "a1", role: "jev-builder", kind: "NEED", text: "resolved need" });
    post("s1", { by: "main", role: "main", kind: "ANSWER", text: "ok", re: "a1#2" } as never);
    post("s1", { by: "a2", role: "jev-builder", kind: "FACT", text: "old fact" });
    post("s1", { by: "a3", role: "jev-builder", kind: "RUNNING", text: "busy" });
    const { text } = startContext("s1", "none");
    expect(text).toContain("still open need");
    expect(text).not.toMatch(/resolved need|old fact|busy|Running agents|Recent facts/);
  });

  it("injects no task line for same-type parallel starts: the link cannot be told", () => {
    recordDispatch("s1", "t1", "jev-builder", "edit the parser module");
    recordDispatch("s1", "t2", "jev-builder", "edit the printer module");
    handback({ agent_id: "a1", agent_type: "jev-explorer" }, "Parser module map\nFACT: parser is in src/parser.ts");
    const context = start({ agent_id: "p1" }).additionalContext as string;
    expect(context).not.toMatch(/a1\.md|parser module/i);
    start({ agent_id: "p2" });
    const running = entriesSince("s1", 0).entries.filter((e: { kind: string }) => e.kind === "RUNNING");
    expect(running.map((e: { text: string }) => e.text)).toEqual(["jev-builder", "jev-builder"]);
  });

  it("start summary covers only the board up to the sampled offset", () => {
    post("s1", { by: "a0", role: "jev-builder", kind: "NEED", text: "early need" });
    const end = boardSize("s1");
    post("s1", { by: "a0", role: "jev-builder", kind: "FACT", text: "late fact" });
    const { text } = startContext("s1", "none", end);
    expect(text).toContain("early need");
    expect(text).not.toContain("late fact");
  });

  it("posts DONE and FACT lines for a handback without an agent id, by its hash name", () => {
    handback({ agent_type: "jev-builder" }, "FACT: x");
    const { entries } = entriesSince("s1", 0);
    expect(entries.map(e => e.kind)).toEqual(["DONE", "FACT"]);
    expect(entries[0]!.by).toMatch(/^h-[0-9a-f]{8}$/);
  });

  it("does not let a FACT line swallow the next line", () => {
    expect(reportLines("FACT:\nNEED: review")).toEqual([{ kind: "NEED", text: "review" }]);
  });

  it("posts DONE and at most 10 FACT/NEED lines at stop", () => {
    const facts = Array.from({ length: 12 }, (_, i) => `FACT: f${i}`).join("\n");
    stop({ agent_type: "Explore", last_assistant_message: `${facts}\nNEED: y` });
    const { entries } = entriesSince("s1", 0);
    expect(entries.filter(e => e.kind === "DONE")).toHaveLength(1);
    expect(entries.filter(e => e.kind === "FACT")).toHaveLength(10);
    handback({ agent_id: "a9", agent_type: "jev-builder" }, "NEED: y");
    expect(entriesSince("s1", 0).entries.filter(e => e.kind === "NEED")).toHaveLength(1);
  });

  it("stays silent for garbage input", () => {
    expect(start({ session_id: "../x" })).toBeNull();
    const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["bin/claude-handoff.ts"], {
      cwd: repo, input: "not json", encoding: "utf8", env: { ...process.env, CLAUDE_CONFIG_DIR: config },
    });
    expect(result.status).toBe(0);
  });
});

describe("round-2 fixes", () => {
  it("skips empty FACT bodies so they do not use the 10 slots", () => {
    expect(reportLines(`${"FACT:   \n".repeat(10)}NEED: review`)).toEqual([{ kind: "NEED", text: "review" }]);
  });
  it("treats the literal unknown session as no session", () => {
    expect(saveReport({ sessionId: "unknown", agentId: "a1", report: "r" }).written).toBe(false);
    handback({ session_id: "unknown", agent_id: "a1" });
    expect(start({ session_id: "unknown" })).toBeNull();
    expect(files("unknown")).toEqual([]);
  });
});

describe("JEV_BOARD_DISABLED", () => {
  beforeEach(() => vi.stubEnv("JEV_BOARD_DISABLED", "1"));
  it("start: roster only (no task line is queued, so no reports), no board text, no RUNNING post, no cursor", () => {
    post("s1", { by: "a0", role: "jev-builder", kind: "FACT", text: "secret fact" });
    handback({ agent_id: "a1", agent_type: "jev-explorer" }, "earlier report");
    const before = boardSize("s1");
    const context = start({ agent_id: "a7" }).additionalContext as string;
    expect(context).toContain("jev-builder");
    expect(context).not.toContain("a1.md");
    expect(context).not.toContain("secret fact");
    expect(context).not.toMatch(/BOARD|QUESTION|session board/i);
    expect(context).toContain("Needs:");
    expect(boardSize("s1")).toBe(before);
    expect(getCursor("s1", "a7")).toBeUndefined();
  });
  it("start still reuses a relevant report through the dispatch queue", () => {
    handback({ agent_id: "a1", agent_type: "jev-explorer" }, "Map of the routing hooks and dispatch queue");
    const before = boardSize("s1");
    const context = startFor("Explore the routing hooks and dispatch queue", { agent_id: "a8" }).additionalContext as string;
    expect(context).toContain("a1.md");
    expect(boardSize("s1")).toBe(before);
  });
  it("stop and handback save the report but post nothing", () => {
    stop({ last_assistant_message: "FACT: f\nNEED: n" });
    handback({ agent_id: "a9", agent_type: "jev-builder" }, "FACT: g");
    expect(files()).toEqual(["a1.md", "a9.md"]);
    expect(boardSize("s1")).toBe(0);
  });
  it("startContext omits the board", () => {
    post("s1", { by: "a0", role: "x", kind: "FACT", text: "secret fact" });
    expect(startContext("s1", "none").text).not.toContain("secret fact");
  });
});

describe("selected and used capabilities", () => {
  it("records both when a jev agent stops, without any prompt text", () => {
    const path = join(config, "agent-a1.jsonl");
    writeFileSync(path, [
      { type: "user", message: { content: "SECRET task\n[JEV skills] role: ponytail:ponytail | extra: a:b | mcp: mcp__pg" } },
      { type: "assistant", message: { content: [{ type: "tool_use", id: "1", name: "mcp__pg__query", input: {} }] } },
    ].map(r => JSON.stringify(r)).join("\n"));
    stop({ agent_type: "jev-builder-mcp__pg", agent_transcript_path: path });
    stop({ agent_id: "a2" });
    const log = readFileSync(join(config, "jev-router", "events.jsonl"), "utf8");
    const rows = log.trim().split("\n").map(l => JSON.parse(l)).filter(r => r.event === "capabilities");
    expect(rows).toEqual([expect.objectContaining({ sessionId: "s1", agentId: "a1", agentType: "jev-builder-mcp__pg", selected: { role: ["ponytail:ponytail"], extra: ["a:b"], mcp: ["mcp__pg"] }, used: { skills: [], mcp: { mcp__pg__query: 1 } } })]);
    expect(log).not.toContain("SECRET");
  });
});
