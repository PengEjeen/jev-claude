import { describe, expect, it } from "vitest";
// @ts-expect-error plain JavaScript module without types
import { register } from "../mod/hooks/register.js";

// JEV_GATE_CMD replaces the tsx gate command, so the fake $.process.run needs no tsx.
type Handler = (api: unknown, e: Record<string, unknown>, next: (e: Record<string, unknown>) => unknown) => Promise<unknown>;
function setup(run: (argv: string[]) => Promise<{ exitCode: number; stdout: string }>, list = async () => [{ name: "Workflow" }]) {
  let handler!: Handler;
  register((_event: string, h: Handler) => { handler = h; });
  const calls: string[][] = [];
  const api = {
    env: { get: async () => "fake-gate --x" },
    fs: { exists: async () => true },
    tool: { list },
    process: { run: async (argv: string[]) => { calls.push(argv); return run(argv); } },
  };
  const fire = (e: Record<string, unknown>) => handler(api, e, (x) => x);
  return { fire, calls };
}
const ok = (obj: unknown) => async () => ({ exitCode: 0, stdout: JSON.stringify(obj) + "\n" });

describe("mod register", () => {
  it("passes an unchanged event through", async () => {
    const { fire, calls } = setup(ok({ action: "pass", why: "x" }));
    const e = { text: "hello", origin: { kind: "composer" } };
    expect(await fire(e)).toBe(e);
    expect(calls[0]?.slice(0, 2)).toEqual(["fake-gate", "--x"]);
    expect(JSON.parse(calls[0]!.at(-1)!).prompt).toBe("hello");
  });

  it("rewrites the text on a workflow result", async () => {
    const { fire } = setup(ok({ action: "workflow", requestFile: "f", text: "[JEV-WF] go", why: "w" }));
    expect(await fire({ text: "big", origin: { kind: "sdk" } })).toEqual({ text: "[JEV-WF] go", origin: { kind: "sdk" } });
  });

  it("fails open on spawn error, timeout, bad output and non-zero exit", async () => {
    const e = { text: "big" };
    for (const run of [
      async () => { throw new Error("spawn"); },
      async () => ({ exitCode: 124, stdout: "" }),
      async () => ({ exitCode: 0, stdout: "not json" }),
    ]) expect(await setup(run).fire(e)).toBe(e);
  });

  it("tells the gate whether the session has the Workflow tool, and omits it when the list fails", async () => {
    const cases: [() => Promise<{ name: string }[]>, boolean | undefined][] = [
      [async () => [{ name: "Agent" }, { name: "Workflow" }], true],
      [async () => [{ name: "Agent" }], false],
      [async () => { throw new Error("no list"); }, undefined],
    ];
    for (const [list, expected] of cases) {
      const { fire, calls } = setup(ok({ action: "pass", why: "x" }), list);
      await fire({ text: "big" });
      expect(JSON.parse(calls[0]!.at(-1)!).hasWorkflowTool).toBe(expected);
    }
  });

  it("skips its own prompts without calling the gate", async () => {
    const { fire, calls } = setup(ok({ action: "workflow", text: "[JEV-WF] x" }));
    for (const e of [
      { text: "[JEV-WF] call Workflow" },
      { text: "x", command: { name: "foo" } },
      { text: "x", origin: { kind: "plugin", name: "jev-gate" } },
    ]) expect(await fire(e)).toBe(e);
    expect(calls).toHaveLength(0);
  });
});

describe('marker parity', () => {
  it('mod register.js uses the same marker as the gate', async () => {
    const { readFileSync } = await import('node:fs')
    const { MARKER } = await import('../src/claude-gate.ts')
    const src = readFileSync(new URL('../mod/hooks/register.js', import.meta.url), 'utf8')
    expect(src).toContain(`const MARKER = '${MARKER}'`)
  })
})

describe("mod register: conversation, session and attachments", () => {
  function setupWith(result: unknown, extra: { messages?: () => Promise<unknown>; media?: (a: { id: string; offset?: number }) => Promise<unknown> } = {}) {
    let handler!: Handler;
    register((_event: string, h: Handler) => { handler = h; });
    const calls: string[][] = [];
    const writes: [string, unknown][] = [];
    const api = {
      env: { get: async () => "fake-gate" },
      fs: { exists: async () => true, write: async (p: string, d: unknown) => { writes.push([p, d]); } },
      tool: { list: async () => [{ name: "Workflow" }] },
      session: { id: async () => "sess-1", messages: extra.messages ?? (async () => [{ role: "user", text: "hi" }, { role: "assistant", text: "" }, { role: "assistant", text: "proceed?" }]) },
      prompt: { media: extra.media ?? (async ({ offset }: { offset?: number }) => offset ? { base64: "BBBB" } : { base64: "AAAA", next: 3 }) },
      process: { run: async (argv: string[]) => { calls.push(argv); return { exitCode: 0, stdout: JSON.stringify(result) }; } },
    };
    return { fire: (e: Record<string, unknown>) => handler(api, e, (x) => x), calls, writes, payload: () => JSON.parse(calls[0]!.at(-1)!) };
  }
  const attachments = [{ type: "image", mediaType: "image/png", id: "m1" }];

  it("sends the session id and the recent non-empty messages", async () => {
    const m = setupWith({ action: "pass", why: "x" });
    await m.fire({ text: "ㅇㅇ" });
    expect(m.payload()).toMatchObject({ sessionId: "sess-1", recent: [{ role: "user", text: "hi" }, { role: "assistant", text: "proceed?" }] });
  });
  it("still calls the gate when the conversation cannot be read", async () => {
    const m = setupWith({ action: "pass", why: "x" }, { messages: async () => { throw new Error("no"); } });
    await m.fire({ text: "ㅇㅇ" });
    expect(m.payload().recent).toBeUndefined();
  });
  it("saves attachment bytes where the gate asks and keeps the attachments on the event", async () => {
    const m = setupWith({ action: "workflow", text: "[JEV-WF] go", attachmentFiles: ["/r/a-1.png"] });
    expect(await m.fire({ text: "do", attachments })).toEqual({ text: "[JEV-WF] go", attachments });
    expect(m.payload().attachments).toEqual([{ type: "image", mediaType: "image/png" }]);
    expect(m.writes).toEqual([["/r/a-1.png", { base64: "AAAABBBB" }]]);
  });
  it("passes the prompt unchanged when an attachment cannot be read", async () => {
    const m = setupWith({ action: "workflow", text: "[JEV-WF] go", attachmentFiles: ["/r/a-1.png"] }, { media: async () => ({ unreadable: "no" }) });
    const e = { text: "do", attachments };
    expect(await m.fire(e)).toBe(e);
  });
});
