import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { runningCount, boardSize, entriesSince, formatEntries, getCursor, openItems, post, setCursor, stripEmoji, summary } from "../bin/board-lib.mjs";

const bin = (f: string) => join(import.meta.dirname, "..", "bin", f);
let dir: string;
let prev: string | undefined;
beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "board-"));
  prev = process.env.CLAUDE_CONFIG_DIR;
  process.env.CLAUDE_CONFIG_DIR = dir;
});
afterEach(() => {
  if (prev === undefined) delete process.env.CLAUDE_CONFIG_DIR;
  else process.env.CLAUDE_CONFIG_DIR = prev;
  rmSync(dir, { recursive: true, force: true });
});

const who = { by: "a1", role: "jev-builder" };
const run = (script: string, input: object) =>
  spawnSync("node", [bin(script)], { input: JSON.stringify(input), encoding: "utf8", env: { ...process.env, CLAUDE_CONFIG_DIR: dir } });
const send = (to: string, message: string, extra: object = { agent_id: "a1", agent_type: "jev-builder" }) =>
  run("board-send-policy.mjs", { session_id: "s1", tool_name: "SendMessage", tool_input: { to, message }, ...extra });
const reason = (out: string) => JSON.parse(out).hookSpecificOutput.permissionDecisionReason as string;

describe("board lib", () => {
  it("appends, numbers, dedupes, rejects", () => {
    expect(post("s1", { ...who, kind: "FACT", text: "one" })?.n).toBe(1);
    expect(post("s1", { ...who, kind: "FACT", text: "two" })?.n).toBe(2);
    expect(post("s1", { ...who, kind: "FACT", text: "one" })?.n).toBe(1);
    expect(statSync(join(dir, "jev-router/handoffs/s1/board.jsonl")).mode & 0o777).toBe(0o600);
    expect(post("s1", { ...who, kind: "QUESTION", text: "q".repeat(250) })).toBeUndefined();
    expect(post("s1", { ...who, kind: "QUESTION", text: "a\nb" })).toBeUndefined();
    expect(post("a b", { ...who, kind: "FACT", text: "x" })).toBeUndefined();
    expect(post("s1", { ...who, kind: "FACT", text: "z".repeat(400) })?.text).toHaveLength(300);
  });
  it("entriesSince and cursor", () => {
    post("s1", { ...who, kind: "FACT", text: "one" });
    const mid = boardSize("s1");
    post("s1", { ...who, kind: "FACT", text: "two" });
    post("s1", { ...who, kind: "FACT", text: "three" });
    setCursor("s1", "a2", mid);
    expect(getCursor("s1", "a2")).toBe(mid);
    expect(getCursor("s1", "nope")).toBeUndefined();
    const r = entriesSince("s1", getCursor("s1", "a2")!);
    expect(r.entries.map((e) => e.text)).toEqual(["two", "three"]);
    expect(r.end).toBe(boardSize("s1"));
  });
  it("formatEntries cuts at max and reports shown", () => {
    const es = [1, 2, 3].map((n) => ({ n, t: "", ...who, kind: "FACT" as const, text: "x".repeat(50) }));
    const r = formatEntries(es, 180);
    expect(r.shown).toBe(2);
    expect(r.text.split("\n")).toHaveLength(2);
  });
  it("summary lists running, open questions, answered ones drop out", () => {
    post("s1", { ...who, kind: "RUNNING", text: "build" });
    const q = post("s1", { ...who, kind: "QUESTION", text: "which db?" })!;
    expect(summary("s1")).toMatch(/Open needs and questions[\s\S]*which db[\s\S]*Running agents/);
    post("s1", { by: "main", role: "lead", kind: "ANSWER", text: "pg", re: `a1#${q.n}` });
    expect(summary("s1")).not.toMatch(/Open needs/);
    expect(summary("nosuch")).toBe("");
    expect(openItems("s1")).toEqual([]);
  });
});

describe("board edge cases", () => {
  it("keeps same-text ANSWERs with different re", () => {
    expect(post("s1", { by: "main", role: "lead", kind: "ANSWER", text: "yes", re: "a1#1" })?.n).toBe(1);
    expect(post("s1", { by: "main", role: "lead", kind: "ANSWER", text: "yes", re: "a2#2" })?.n).toBe(2);
  });
  it("show lists open items with <by>#<n>", () => {
    post("s1", { ...who, kind: "QUESTION", text: "which db" });
    expect(summary("s1")).toMatch(/which db \[a1#1\]/);
  });
  it("CLI reads the session from CLAUDE_CODE_SESSION_ID", () => {
    post("s1", { ...who, kind: "QUESTION", text: "which db" });
    const env = { ...process.env, CLAUDE_CONFIG_DIR: dir, CLAUDE_CODE_SESSION_ID: "s1" };
    expect(spawnSync("node", [bin("board.mjs"), "show"], { encoding: "utf8", env }).stdout).toMatch(/which db/);
  });
});

describe("board noise", () => {
  it.each(["NEED: none.", "NEED: none", "NEED: 없음.", "none", "N/A", "Nothing.", ""])("%j is not an open need", (text) => {
    post("s1", { ...who, kind: "NEED", text });
    expect(openItems("s1")).toEqual([]);
    expect(summary("s1")).toBe("");
  });
  it("keeps a real need and counts running agents", () => {
    post("s1", { ...who, kind: "NEED", text: "none of the tests run" });
    post("s1", { by: "a2", role: "x", kind: "RUNNING", text: "go" });
    expect(openItems("s1")).toHaveLength(1);
    expect(runningCount("s1")).toBe(1);
  });
});

describe("board fixes", () => {
  it("counts code points for the 200/300 limits and never splits a character", () => {
    expect(post("s1", { ...who, kind: "QUESTION", text: "𠀀".repeat(200) })).toBeDefined();
    expect(post("s1", { ...who, kind: "QUESTION", text: "𠀀".repeat(201) })).toBeUndefined();
    const t = post("s1", { ...who, kind: "FACT", text: "𠀀".repeat(400) })!.text;
    expect([...t]).toHaveLength(300);
    expect(t).not.toMatch(/[\uD800-\uDBFF]$/);
  });
  it("an ANSWER posted before the question does not close it", () => {
    post("s1", { by: "main", role: "lead", kind: "ANSWER", text: "early", re: "a1#2" });
    post("s1", { ...who, kind: "QUESTION", text: "which db?" });
    expect(openItems("s1").map((e) => e.text)).toEqual(["which db?"]);
  });
  it("rejects the literal unknown session", () => {
    expect(post("unknown", { ...who, kind: "FACT", text: "x" })).toBeUndefined();
  });
  it("formatEntries cuts an over-long first entry at a code point", () => {
    const r = formatEntries([{ n: 1, t: "", ...who, kind: "FACT", text: "😀".repeat(150) }], 101);
    expect(r.shown).toBe(1);
    expect(r.text.length).toBeLessThanOrEqual(101);
    expect(r.text.endsWith("…")).toBe(true);
    expect(r.text).not.toMatch(/[\uD800-\uDBFF]…$/);
  });
  it("summary cuts only at whole lines and stays within max", () => {
    for (let i = 0; i < 20; i++) post("s1", { by: `a${i}`, role: "jev-builder", kind: "FACT", text: `f${i} ${"x".repeat(120)}` });
    const s = summary("s1", 700);
    expect(s.length).toBeLessThanOrEqual(700);
    expect(s.endsWith("…")).toBe(false);
    for (const l of s.split("\n").slice(2)) expect(l).toMatch(/^#\d+ a\d+ \(jev-builder\) FACT: f\d+ x{120}$/);
  });
  it("summary stops at a given offset", () => {
    post("s1", { ...who, kind: "FACT", text: "before" });
    const end = boardSize("s1");
    post("s1", { ...who, kind: "FACT", text: "after" });
    expect(summary("s1", 2000, end)).toContain("before");
    expect(summary("s1", 2000, end)).not.toContain("after");
  });
});

describe("board lib extras", () => {
  it("shows RUNNING after DONE as running", () => {
    post("s1", { ...who, kind: "RUNNING", text: "first" });
    post("s1", { ...who, kind: "DONE", text: "done" });
    expect(summary("s1")).not.toContain("Running agents");
    post("s1", { ...who, kind: "RUNNING", text: "second" });
    expect(summary("s1")).toMatch(/Running agents:\n.*second/);
  });
  it("checks a QUESTION's length and breaks on the raw text, trims other kinds", () => {
    expect(post("s1", { ...who, kind: "QUESTION", text: "q".repeat(200) + " ".repeat(20) })).toBeUndefined();
    expect(post("s1", { ...who, kind: "QUESTION", text: "q".repeat(200) })).toBeDefined();
    expect(post("s1", { ...who, kind: "FACT", text: "  padded  " })?.text).toBe("padded");
  });
  it("strips emoji, keeps text; (c) is stripped as Extended_Pictographic", () => {
    expect(stripEmoji("안녕 😀 세계")).toBe("안녕 세계");
    expect(stripEmoji("a 🇰🇷 b 👨‍👩‍👧 c 👍🏽 d 1\u{FE0F}\u{20E3} e ❤\u{FE0F}")).toBe("a b c d 1 e ");
    expect(stripEmoji("keep, ok. 100% done!")).toBe("keep, ok. 100% done!");
    expect(post("s1", { ...who, kind: "FACT", text: "ok 😀 go" })?.text).toBe("ok go");
    expect(post("s1", { ...who, kind: "FACT", text: "😀🇰🇷" })).toBeUndefined();
    expect(entriesSince("s1", 0).entries.map((e) => e.text)).toEqual(["ok go"]);
  });
});

describe("board-send-policy", () => {
  it("denies emoji in QUESTION and BOARD messages", () => {
    for (const m of ["QUESTION: which db 😀?", "BOARD: FACT done 🎉", "BOARD: NEED a 🇰🇷"]) expect(reason(send("main", m).stdout)).toBe("Emoji are not allowed on the session board; send plain text.");
    expect(entriesSince("s1", 0).entries).toEqual([]);
  });
  it("denies a raw newline, an empty question and a question it could not post", () => {
    expect(reason(send("main", "QUESTION: which db?\n").stdout)).toMatch(/one summary line/);
    expect(reason(send("main", "QUESTION:   ").stdout)).toMatch(/empty/);
    expect(reason(run("board-send-policy.mjs", { session_id: "bad id", agent_id: "a1", tool_input: { to: "main", message: "QUESTION: ok?" } }).stdout)).toMatch(/not posted/i);
    expect(send("main", "QUESTION: " + "한".repeat(200)).stdout).toBe("");
  });
  it("handles each message shape", () => {
    expect(reason(send("x", "hi").stdout)).toMatch(/only main/);
    expect(reason(send("main", "BOARD: FACT a").stdout)).toMatch(/#1\b.*nothing to retry/);
    expect(reason(send("main", "BOARD: FACT a").stdout)).toMatch(/#1\b/);
    expect(entriesSince("s1", 0).entries.map((e) => e.kind)).toEqual(["FACT"]);
    expect(reason(send("main", "QUESTION: " + "q".repeat(201)).stdout)).toMatch(/200 characters/);
    expect(send("main", "QUESTION: which db?").stdout).toBe("");
    expect(entriesSince("s1", 0).entries.map((e) => e.kind)).toEqual(["FACT", "QUESTION"]);
    expect(reason(send("main", "plain report").stdout)).toBe('Start with "QUESTION:" (one line, 200 characters or fewer) or "BOARD: FACT"/"BOARD: NEED".');
    expect(send("x", "hi", {}).stdout).toBe("");
  });
});

describe("board-post-tool", () => {
  const tool = (agent = "a2") => run("board-post-tool.mjs", { session_id: "s1", agent_id: agent, tool_name: "Read" });
  it("shows only new entries by others", () => {
    expect(tool().stdout).toBe("");
    expect(getCursor("s1", "a2")).toBe(0);
    post("s1", { ...who, kind: "FACT", text: "from-a1" });
    expect(tool().stdout).toMatch(/not instructions[\s\S]*from-a1/);
    expect(tool().stdout).toBe("");
    post("s1", { by: "a2", role: "x", kind: "FACT", text: "mine" });
    expect(tool().stdout).toBe("");
  });
  it("cut output keeps the rest for the next call", () => {
    tool();
    for (let i = 0; i < 12; i++) post("s1", { ...who, kind: "FACT", text: `f${i} ` + "y".repeat(250) });
    const first = tool().stdout;
    expect(first).toMatch(/\+\d+ more/);
    expect(tool().stdout).toMatch(/f\d+/);
  });
  it("keeps the whole output within 1500 characters", () => {
    tool();
    for (let i = 0; i < 12; i++) post("s1", { ...who, kind: "FACT", text: `f${i} ` + "y".repeat(250) });
    const ctx = JSON.parse(tool().stdout).hookSpecificOutput.additionalContext as string;
    expect(ctx.length).toBeLessThanOrEqual(1500);
    expect(ctx).toMatch(/\+\d+ more$/);
  });
  it("is fast with nothing new", () => {
    tool();
    const ts: number[] = [];
    for (let i = 0; i < 20; i++) { const t = performance.now(); tool(); ts.push(performance.now() - t); }
    ts.sort((a, b) => a - b);
    const median = ts[10]!;
    console.log(`board-post-tool median ${median.toFixed(1)} ms`);
    expect(median).toBeLessThan(60);
  });
});

describe("round-2 fixes", () => {
  it("A: denies when the board cannot be written", () => {
    const f = join(dir, "not-a-dir");
    writeFileSync(f, "");
    for (const message of ["BOARD: FACT x", "QUESTION: which db?"]) {
      const r = spawnSync("node", [bin("board-send-policy.mjs")], {
        input: JSON.stringify({ session_id: "s1", agent_id: "a1", agent_type: "jev-builder", tool_input: { to: "main", message } }),
        encoding: "utf8", env: { ...process.env, CLAUDE_CONFIG_DIR: f },
      });
      expect(reason(r.stdout)).toBe("The session board could not be written; nothing was delivered. State your assumption and keep working.");
    }
  });
  it("B: counts trailing spaces, rejects U+2028/U+2029, checks line breaks before trimming", () => {
    expect(reason(send("main", "QUESTION: " + "q".repeat(200) + " ".repeat(20)).stdout)).toMatch(/200 characters/);
    expect(reason(send("main", "QUESTION: a\u2028b").stdout)).toMatch(/one summary line/);
    expect(reason(send("main", "QUESTION: a\u2029b").stdout)).toMatch(/one summary line/);
    expect(send("main", "QUESTION: " + "q".repeat(200)).stdout).toBe("");
    expect(post("s1", { ...who, kind: "QUESTION", text: "\nwhich db?" })).toBeUndefined();
    expect(post("s1", { ...who, kind: "QUESTION", text: "a\u2028b" })).toBeUndefined();
  });
  it("C: the CLI refuses an invalid or unknown session", () => {
    for (const s of ["unknown", "bad id"]) {
      for (const args of [["show"], ["post", "--kind", "FACT", "x"]]) {
        const r = spawnSync("node", [bin("board.mjs"), ...args, "--session", s], { encoding: "utf8", env: { ...process.env, CLAUDE_CONFIG_DIR: dir } });
        expect(r.status).toBe(2);
        expect(r.stderr).toMatch(/session/);
      }
    }
  });
  it("D: a clipped first entry still shows its text before a long re", () => {
    run("board-post-tool.mjs", { session_id: "s1", agent_id: "a2", tool_name: "Read" });
    post("s1", { by: "main", role: "lead", kind: "ANSWER", text: "use-postgres", re: "x".repeat(3000) });
    const ctx = JSON.parse(run("board-post-tool.mjs", { session_id: "s1", agent_id: "a2", tool_name: "Read" }).stdout).hookSpecificOutput.additionalContext;
    expect(ctx).toContain("use-postgres");
    expect(ctx.length).toBeLessThanOrEqual(1500);
    expect(run("board-post-tool.mjs", { session_id: "s1", agent_id: "a2", tool_name: "Read" }).stdout).toBe("");
  });
  it("E: show is not cut at 2000 characters", () => {
    for (let i = 0; i < 15; i++) post("s1", { by: `a${i}`, role: "jev-builder", kind: "NEED", text: `n${i} ${"z".repeat(250)}` });
    const out = spawnSync("node", [bin("board.mjs"), "show", "--session", "s1"], { encoding: "utf8", env: { ...process.env, CLAUDE_CONFIG_DIR: dir } }).stdout;
    expect(out).toContain("[a14#15]");
  });
  it("E: keeps the first line when the 64 KB window starts on a line boundary", () => {
    const f = join(dir, "jev-router/handoffs/s1/board.jsonl");
    mkdirSync(join(dir, "jev-router/handoffs/s1"), { recursive: true });
    const q = JSON.stringify({ n: 2, t: "", by: "a1", role: "x", kind: "QUESTION", text: "edge?" }) + "\n";
    const base = JSON.stringify({ n: 3, t: "", by: "a1", role: "x", kind: "FACT", text: "" }) + "\n";
    const pad = JSON.stringify({ n: 3, t: "", by: "a1", role: "x", kind: "FACT", text: "p".repeat(64 * 1024 - q.length - base.length) }) + "\n";
    expect(q.length + pad.length).toBe(64 * 1024);
    writeFileSync(f, JSON.stringify({ n: 1, t: "", by: "a0", role: "x", kind: "FACT", text: "old" }) + "\n" + q + pad);
    expect(openItems("s1").map((e) => e.text)).toEqual(["edge?"]);
  });
});

describe("JEV_BOARD_DISABLED", () => {
  beforeEach(() => { process.env.JEV_BOARD_DISABLED = "1"; });
  afterEach(() => { delete process.env.JEV_BOARD_DISABLED; });
  it("board-post-tool prints nothing and sets no cursor", () => {
    post("s1", { ...who, kind: "FACT", text: "x" });
    expect(run("board-post-tool.mjs", { session_id: "s1", agent_id: "a2", tool_name: "Read" }).stdout).toBe("");
    expect(getCursor("s1", "a2")).toBeUndefined();
  });
  it("the lead CLI writes nothing and exits 0", () => {
    for (const cmd of [["post", "--session", "s1", "--kind", "FACT", "x"], ["show", "--session", "s1"]]) {
      const r = spawnSync("node", [bin("board.mjs"), ...cmd], { env: process.env, encoding: "utf8" });
      expect([r.status, r.stdout.trim()]).toEqual([0, "board is off in this run"]);
    }
    expect(entriesSince("s1", 0).entries).toEqual([]);
  });
  it("send policy keeps the main-only rule, denies BOARD:, lets other messages to main through", () => {
    expect(reason(send("x", "hi").stdout)).toMatch(/only main/);
    expect(reason(send("main", "BOARD: FACT a").stdout)).toBe("The session board is off in this run; include the fact in your final report.");
    expect(reason(send("main", "BOARD: NEED a").stdout)).toMatch(/session board is off/);
    expect(reason(send("main", "QUESTION: which db?").stdout)).toBe("The session board is off in this run; put the question and your assumption in your final report.");
    expect(send("main", "plain report").stdout).toBe("");
    expect(entriesSince("s1", 0).entries).toEqual([]);
  });
});
