import { appendFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { claimDispatch, recordDispatch, takeDispatch } from "../src/claude-dispatch.ts";
import { logDir } from "../src/claude-telemetry.ts";
import { ROUTING_MARKER } from "../src/claude-fork-claim.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-dispatch-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
let n = 0;
beforeEach(() => { const c = join(temp, `c${++n}`); mkdirSync(c); vi.stubEnv("CLAUDE_CONFIG_DIR", c); });
afterEach(() => vi.unstubAllEnvs());
const file = () => join(logDir(), "handoffs", "s1", "dispatch.jsonl");

describe("dispatch queue", () => {
  it("records the first non-empty line without the routing block, privately", () => {
    recordDispatch("s1", "a", "jev-builder", `\n\n${"x".repeat(200)}\nsecond\n${ROUTING_MARKER}\nRecommended tools: a`);
    expect(statSync(file()).mode & 0o777).toBe(0o600);
    expect(takeDispatch("s1", "jev-builder")).toBe("x".repeat(120));
  });
  it("strips emoji from the task and cuts at 120 code points", () => {
    recordDispatch("s1", "a", "jev-builder", "x".repeat(119) + "😀" + "tail");
    expect(takeDispatch("s1", "jev-builder")).toBe("x".repeat(119) + "t");
    recordDispatch("s1", "b", "jev-builder", "😀".repeat(130) + "y".repeat(5));
    expect(takeDispatch("s1", "jev-builder")).toBe("y".repeat(5));
    recordDispatch("s1", "c", "jev-builder", "😀🎉");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
    recordDispatch("s1", "d", "jev-builder", "z".repeat(119) + "한한");
    expect(takeDispatch("s1", "jev-builder")).toBe("z".repeat(119) + "한");
  });
  it("defaults the type, and a routing-only prompt records nothing", () => {
    recordDispatch("s1", "a", undefined, "do it");
    recordDispatch("s1", "b", "jev-builder", `${ROUTING_MARKER}\nfoo`);
    expect(takeDispatch("s1", "general-purpose")).toBe("do it");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
  });
  it("strips the routing block only when the marker has its own line", () => {
    recordDispatch("s1", "a", "jev-builder", `Explain the ${ROUTING_MARKER} block`);
    expect(takeDispatch("s1", "jev-builder")).toBe(`Explain the ${ROUTING_MARKER} block`);
  });
  it("hands out a type's only pending entry once, and other types are not affected", () => {
    recordDispatch("s1", "a", "jev-builder", "one");
    recordDispatch("s1", "b", "jev-explorer", "other");
    expect([takeDispatch("s1", "jev-builder"), takeDispatch("s1", "jev-builder")]).toEqual(["one", undefined]);
    expect(takeDispatch("s1", "jev-explorer")).toBe("other");
  });
  it("hands out no task line when two dispatches of one type are pending, and claims both", () => {
    recordDispatch("s1", "a", "jev-builder", "edit the parser");
    recordDispatch("s1", "b", "jev-builder", "edit the printer");
    recordDispatch("s1", "c", "jev-explorer", "other type");
    // Either start could belong to either dispatch: nothing task-specific, for both starts.
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
    expect(takeDispatch("s1", "jev-explorer")).toBe("other type");
    // A later, lone dispatch is unambiguous again.
    recordDispatch("s1", "d", "jev-builder", "later");
    expect(takeDispatch("s1", "jev-builder")).toBe("later");
  });
  it("never hands out a dispatch that was claimed as denied, by its id", () => {
    recordDispatch("s1", "toolu_1", "jev-builder", "denied");
    recordDispatch("s1", "toolu_2", "jev-builder", "real");
    claimDispatch("s1", "toolu_1");
    expect(takeDispatch("s1", "jev-builder")).toBe("real");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
  });
  it("records a repeated hook delivery once", () => {
    recordDispatch("s1", "toolu_1", "jev-builder", "once");
    recordDispatch("s1", "toolu_1", "jev-builder", "once");
    expect(takeDispatch("s1", "jev-builder")).toBe("once");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
  });
  it("skips a malformed line instead of losing the queue", () => {
    recordDispatch("s1", "a", "jev-builder", "first");
    appendFileSync(file(), "{not json\n");
    expect(takeDispatch("s1", "jev-builder")).toBe("first");
    recordDispatch("s1", "b", "jev-builder", "second");
    expect(takeDispatch("s1", "jev-builder")).toBe("second");
  });
  it("ignores entries older than ten minutes", () => {
    mkdirSync(join(logDir(), "handoffs", "s1"), { recursive: true });
    appendFileSync(file(), JSON.stringify({ id: "a", t: Date.now() - 11 * 60_000, type: "jev-builder", task: "old" }) + "\n");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
  });
  it("records a reused id when its earlier row has expired", () => {
    mkdirSync(join(logDir(), "handoffs", "s1"), { recursive: true });
    appendFileSync(file(), JSON.stringify({ id: "a", t: Date.now() - 11 * 60_000, type: "jev-builder", task: "old" }) + "\n" + JSON.stringify({ claim: "a" }) + "\n");
    recordDispatch("s1", "a", "jev-builder", "fresh");
    expect(takeDispatch("s1", "jev-builder")).toBe("fresh");
  });
  it("ignores rows lacking t, type or id, for dedupe and take", () => {
    mkdirSync(join(logDir(), "handoffs", "s1"), { recursive: true });
    appendFileSync(file(), [{ id: "a", task: "no t", type: "jev-builder" }, { id: "b", t: Date.now(), task: "no type" }, { t: Date.now(), type: "jev-builder", task: "no id" }]
      .map(r => JSON.stringify(r) + "\n").join(""));
    recordDispatch("s1", "a", "jev-builder", "real");
    expect(takeDispatch("s1", "jev-builder")).toBe("real");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
  });
  it("starts a new line after a torn last line, for rows and claims", () => {
    mkdirSync(join(logDir(), "handoffs", "s1"), { recursive: true });
    appendFileSync(file(), '{"id":"x","t":');
    recordDispatch("s1", "a", "jev-builder", "after torn row");
    expect(takeDispatch("s1", "jev-builder")).toBe("after torn row");
    recordDispatch("s1", "b", "jev-builder", "denied");
    appendFileSync(file(), '{"id":"y"');
    claimDispatch("s1", "b");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
    recordDispatch("s1", "c", "jev-builder", "last");
    appendFileSync(file(), '{"torn"');
    expect(takeDispatch("s1", "jev-builder")).toBe("last");
    expect(takeDispatch("s1", "jev-builder")).toBeUndefined();
  });
  it("never throws, and skips an invalid session id", () => {
    expect(() => recordDispatch("../x", "a", "a", "b")).not.toThrow();
    expect(takeDispatch("../x", "a")).toBeUndefined();
    expect(takeDispatch(undefined, "a")).toBeUndefined();
  });
  it.each([undefined, 123, "unknown"])("shares no queue under the session id %j", (id) => {
    recordDispatch(id, "a", "jev-builder", "leak");
    expect(takeDispatch(id, "jev-builder")).toBeUndefined();
    expect(existsSync(join(logDir(), "handoffs"))).toBe(false);
  });
});

describe("JEV_BOARD_DISABLED", () => {
  it("still queues task lines: report reuse does not depend on the board", () => {
    vi.stubEnv("JEV_BOARD_DISABLED", "1");
    recordDispatch("s1", "a", "jev-builder", "do it");
    expect(takeDispatch("s1", "jev-builder")).toBe("do it");
  });
});
