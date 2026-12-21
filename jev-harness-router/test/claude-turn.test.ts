import { appendFileSync, truncateSync, utimesSync, mkdirSync, mkdtempSync, rmSync, statSync, writeFileSync, existsSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { newerUserMessage, readTurn, writeTurn } from "../src/claude-turn.ts";
import { banKey, recordedBan, userBan } from "../src/claude-ban.ts";
import { latestClaudeUserMessage } from "../src/claude-intent.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-turn-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
let runs = 0;
let config = "";
beforeEach(() => {
  config = join(temp, `config-${++runs}`);
  mkdirSync(config, { recursive: true });
  vi.stubEnv("CLAUDE_CONFIG_DIR", config);
});
afterEach(() => vi.unstubAllEnvs());

const A = "Please review the parser.";
const B = "Now fix the lexer.";
const turn = (userMessage: string, transcriptSize = 0, prohibited: boolean | null = null) =>
  ({ banKey: banKey("s", userMessage), prohibited, userMessage, transcriptSize });
const userRow = (text: string) => JSON.stringify({ type: "user", sessionId: "s", message: { content: text } }) + "\n";
const toolRow = () => JSON.stringify({ type: "user", message: { content: [{ type: "tool_result", tool_use_id: "t1", content: "x".repeat(900) }] } }) + "\n";
const transcript = (...parts: string[]) => {
  const path = join(config, "t.jsonl");
  writeFileSync(path, parts.join(""));
  return path;
};

describe("the turn file", () => {
  it("round-trips with mode 0600", () => {
    writeTurn("s", turn(A, 5, true));
    expect(readTurn("s")).toMatchObject({ userMessage: A, prohibited: true, transcriptSize: 5 });
    expect(statSync(join(config, "jev-router", "turn", "s.json")).mode & 0o777).toBe(0o600);
  });

  it("refuses an invalid session id", () => {
    expect(readTurn("unknown/../x")).toBeUndefined();
    expect(readTurn("")).toBeUndefined();
    writeTurn("a b", turn(A));
    expect(existsSync(join(config, "jev-router", "turn"))).toBe(false);
  });

  it.each(["unknown", 123, undefined])("shares no turn under the session id %j", (id) => {
    writeTurn(id as string, turn(A, 0, true));
    expect(existsSync(join(config, "jev-router", "turn"))).toBe(false);
    mkdirSync(join(config, "jev-router", "turn"), { recursive: true });
    writeFileSync(join(config, "jev-router", "turn", `${id}.json`), JSON.stringify({ ...turn(A, 0, true), writtenAt: "" }));
    expect(readTurn(id as string)).toBeUndefined();
    expect(recordedBan(id as string, A)).toBeUndefined();
  });

  it("gives recordedBan its answer, for that message only", () => {
    writeTurn("s", turn(A, 0, true));
    expect(recordedBan("s", A)).toBe(true);
    expect(recordedBan("s", B)).toBeUndefined();
  });
});

describe("latestClaudeUserMessage with a turn", () => {
  it("returns the turn's message without reading the transcript", () => {
    writeTurn("s", turn(A));
    expect(latestClaudeUserMessage(join(config, "none.jsonl"), "s")).toBe(A);
  });

  it("returns a newer typed row after the recorded size", () => {
    const head = userRow(A) + toolRow();
    const path = transcript(head, toolRow(), userRow(B));
    writeTurn("s", turn(A, Buffer.byteLength(head)));
    expect(latestClaudeUserMessage(path, "s")).toBe(B);
  });

  it("does not take the prompt row itself, written after the hook ran, as newer", () => {
    const path = transcript(userRow(A), toolRow());
    writeTurn("s", turn(A, 0));
    expect(newerUserMessage(path, readTurn("s")!, "s")).toBeUndefined();
  });

  it("falls back to the backward scan when the forward scan hits its cap", () => {
    const head = userRow(A);
    const path = transcript(head);
    truncateSync(path, 65 * 1024 * 1024);
    appendFileSync(path, "\n" + userRow(B));
    writeTurn("s", turn(A, Buffer.byteLength(head)));
    expect(latestClaudeUserMessage(path, "s")).toBe(B);
  });

  it("never takes an empty transcript path as the latest message", () => {
    const ban = "코드는 수정하지 마";
    writeTurn("s", turn(ban, 0, true));
    expect(latestClaudeUserMessage("", "s")).toBe(ban);
    expect(userBan("s", latestClaudeUserMessage("", "s"))).toBe(true);
  });

  it("skips 5 MB of tool results without finding anything", () => {
    const path = transcript(userRow(A), ...Array.from({ length: 5500 }, toolRow));
    writeTurn("s", turn(A, 0));
    expect(newerUserMessage(path, readTurn("s")!, "s")).toBeUndefined();
  });
});

describe("the prompt hook", () => {
  it("leaves the turn alone for harness text", async () => {
    writeTurn("s", turn(A));
    const before = readFileSync(join(config, "jev-router", "turn", "s.json"), "utf8");
    await routeClaudeTask("<task-notification>done</task-notification>", config, "s", "prompt");
    expect(readFileSync(join(config, "jev-router", "turn", "s.json"), "utf8")).toBe(before);
  });

  it("stamps the turn with the time the hook started", async () => {
    vi.spyOn(Date, "now").mockReturnValueOnce(1);
    await routeClaudeTask(A, config, "s", "prompt");
    vi.restoreAllMocks();
    expect(readTurn("s")).toMatchObject({ userMessage: A, startedAt: 1 });
  });
});

describe("turn ordering", () => {
  it("keeps a newer turn when an older hook writes late", () => {
    writeTurn("s", { ...turn(B), startedAt: 2 });
    writeTurn("s", { ...turn(A), startedAt: 1 });
    expect(readTurn("s")).toMatchObject({ userMessage: B, startedAt: 2 });
    writeTurn("s", { ...turn(A), startedAt: 3 });
    expect(readTurn("s")?.userMessage).toBe(A);
  });
});

describe("turn file pruning", () => {
  it("drops turn files older than a week on write, and keeps newer ones", () => {
    writeTurn("old", turn(A));
    writeTurn("new", turn(A));
    const dir = join(config, "jev-router", "turn");
    const old = new Date(Date.now() - 8 * 86_400_000);
    utimesSync(join(dir, "old.json"), old, old);
    writeTurn("s", turn(B));
    expect(existsSync(join(dir, "old.json"))).toBe(false);
    expect(existsSync(join(dir, "new.json"))).toBe(true);
    expect(existsSync(join(dir, "s.json"))).toBe(true);
  });
});
