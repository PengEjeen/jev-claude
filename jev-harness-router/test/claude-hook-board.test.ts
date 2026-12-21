import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { readTurn, writeTurn } from "../src/claude-turn.ts";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-hookboard-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
const env = { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "none", JEV_CODEX_DISABLED: "1" };

function hook(prompt: string, session = "s1"): string {
  const out = execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], {
    cwd: root, env, input: JSON.stringify({ prompt, cwd: temp, session_id: session }), stdio: ["pipe", "pipe", "ignore"],
  }).toString();
  return out ? JSON.parse(out).hookSpecificOutput.additionalContext : "";
}
// From the board header to the end: a missing header fails here instead of slicing from -1.
const boardPart = (ctx: string) => { const i = ctx.indexOf("Session board ("); expect(i).toBeGreaterThan(-1); return ctx.slice(i); };
const lib = (code: string) => execFileSync("node", ["--input-type=module", "-e", `import {post} from "./bin/board-lib.mjs";${code}`], { cwd: root, env });

describe("prompt hook session board block", () => {
  it("shows an open question with the answer command, then drops it once answered", () => {
    lib(`post("s1",{by:"a0",role:"x",kind:"FACT",text:"f"});post("s1",{by:"a1",role:"jev-builder",kind:"QUESTION",text:"which db?"});`);
    const ctx = hook("Implement a retry in the HTTP client");
    expect(ctx).toContain("Session board (");
    expect(ctx).toMatch(/1 open question\/need\./);
    expect(ctx).toContain("which db?");
    expect(ctx).toMatch(/node '[^']*bin\/board\.mjs' post --session s1 --kind ANSWER --re <by>#<n>/);
    expect(boardPart(ctx).length).toBeLessThanOrEqual(600);
    lib(`post("s1",{by:"main",role:"lead",kind:"ANSWER",text:"pg",re:"a1#2"});`);
    expect(hook("Implement a retry in the HTTP client")).not.toContain("Session board (");
  });

  it("keeps the block within 600 characters for many long items, stating the total", () => {
    for (let i = 0; i < 15; i++) lib(`post("s3",{by:"a${i}",role:"jev-builder",kind:"NEED",text:"n${i} "+"z".repeat(250)});`);
    const ctx = hook("Implement a retry in the HTTP client", "s3");
    expect(boardPart(ctx).length).toBeLessThanOrEqual(600);
    expect(ctx).toMatch(/15 open/);
    expect(ctx).toContain("[END JEV ORCHESTRATION POLICY]");
  });

  it("prints no board for empty needs such as 'NEED: none.' or '없음.'", () => {
    lib(`post("s5",{by:"a1",role:"x",kind:"NEED",text:"none."});post("s5",{by:"a2",role:"x",kind:"NEED",text:"없음."});post("s5",{by:"a3",role:"x",kind:"NEED",text:"none"});`);
    expect(hook("Implement a retry in the HTTP client", "s5")).not.toContain("Session board (");
  });

  it("adds no board for a running agent alone", () => {
    lib(`post("s6",{by:"a1",role:"jev-builder",kind:"RUNNING",text:"go"});`);
    const ctx = hook("Implement a retry in the HTTP client", "s6");
    expect(ctx).not.toContain("Session board (");
    expect(ctx).not.toMatch(/agents? running/);
  });

  it("adds no block when JEV_BOARD_DISABLED=1", () => {
    lib(`post("s9",{by:"a1",role:"jev-builder",kind:"QUESTION",text:"which db?"});`);
    const out = execFileSync(join(root, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], {
      cwd: root, env: { ...env, JEV_BOARD_DISABLED: "1" }, input: JSON.stringify({ prompt: "Implement a retry in the HTTP client", cwd: temp, session_id: "s9" }), stdio: ["pipe", "pipe", "ignore"],
    }).toString();
    expect(out ? JSON.parse(out).hookSpecificOutput.additionalContext : "").not.toContain("Session board (");
  });

  it("ignores the literal unknown session", () => {
    mkdirSync(join(temp, "jev-router/handoffs/unknown"), { recursive: true });
    writeFileSync(join(temp, "jev-router/handoffs/unknown/board.jsonl"), JSON.stringify({ n: 1, t: "", by: "a1", role: "x", kind: "QUESTION", text: "leak?" }) + "\n");
    expect(hook("Implement a retry in the HTTP client", "unknown")).not.toContain("Session board (");
  });

  it("adds no block for an invalid or missing session id", () => {
    expect(hook("Implement a retry in the HTTP client", "../x")).not.toContain("Session board (");
    expect(hook("Implement a retry in the HTTP client", "")).not.toContain("Session board (");
  });
});

describe("slash hook turn ordering", () => {
  it("a delayed slash hook does not overwrite a turn from a later-started hook", async () => {
    const prev = process.env.CLAUDE_CONFIG_DIR;
    process.env.CLAUDE_CONFIG_DIR = temp;
    try {
      const child = spawn(join(root, "node_modules/.bin/tsx"), ["bin/claude-hook.ts"], { cwd: root, env, stdio: ["pipe", "ignore", "ignore"] });
      const closed = new Promise((r) => child.on("close", r));
      const t0 = Date.now();
      await new Promise((r) => setTimeout(r, 2500)); // the hook is up and waiting for stdin
      writeTurn("slash1", { banKey: "k", prohibited: null, userMessage: "newer", transcriptSize: 0, startedAt: t0 + 2000 });
      child.stdin.end(JSON.stringify({ prompt: "/older thing", cwd: temp, session_id: "slash1" }));
      await closed;
      expect(readTurn("slash1")?.userMessage).toBe("newer");
    } finally {
      if (prev === undefined) delete process.env.CLAUDE_CONFIG_DIR; else process.env.CLAUDE_CONFIG_DIR = prev;
    }
  }, 30_000);
});
