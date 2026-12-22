import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const src = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "workflows", "jev-fanout.js"), "utf8").replace("export const", "const");
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
type Opts = { label: string; agentType: string; model?: string; effort?: string };
type Calls = { prompt: string; opts: Opts }[];
// reply(label) returns the agent result or throws; waves[] records the labels per parallel() call.
const run = (args: unknown, o: { calls?: Calls; waves?: string[][]; reply?: (label: string) => unknown } = {}) => {
  const labels = new Map<() => Promise<unknown>, string>();
  return new AsyncFunction("args", "agent", "parallel", "log", src)(
    args,
    async (prompt: string, opts: Opts) => { o.calls?.push({ prompt, opts }); return o.reply ? o.reply(opts.label) : `r:${opts.label}`; },
    async (thunks: (() => Promise<unknown>)[]) => {
      const before = o.calls?.length ?? 0;
      const res = await Promise.all(thunks.map(t => t().catch(() => null)));
      o.waves?.push((o.calls ?? []).slice(before).map(c => c.opts.label));
      void labels;
      return res;
    },
    () => {});
};
const w = (id: string, files: string[], extra: object = {}) => ({ id, title: id, prompt: `do ${id}`, files, ...extra });

describe("jev-fanout validation", () => {
  const edit = w("a", ["f.ts"]);
  it("needs files unless readOnly, before anything runs", async () => {
    const calls: Calls = [];
    await expect(run({ pieces: [edit, { title: "b", prompt: "do b" }] }, { calls })).rejects.toThrow('piece "b" needs files');
    await expect(run({ mode: "pipeline", pieces: [{ title: "c", prompt: "x", files: [] }] }, { calls })).rejects.toThrow("readOnly: true");
    expect(calls).toEqual([]);
  });
  it("rejects duplicate ids, unknown deps and cycles", async () => {
    await expect(run({ pieces: [w("a", ["x"]), w("a", ["y"])] })).rejects.toThrow("duplicate piece id");
    await expect(run({ pieces: [w("a", ["x"], { dependsOn: ["zz"] })] })).rejects.toThrow('unknown id "zz"');
    await expect(run({ pieces: [w("a", ["x"], { dependsOn: ["b"] }), w("b", ["y"], { dependsOn: ["a"] })] })).rejects.toThrow("cycle among: a, b");
  });
  it("rejects absolute and '..' paths naming the piece id", async () => {
    await expect(run({ pieces: [w("abs", ["/repo/src/a.ts"])] })).rejects.toThrow('piece "abs"');
    await expect(run({ pieces: [w("win", ["C:\\repo\\a.ts"])] })).rejects.toThrow('piece "win"');
    await expect(run({ pieces: [w("dots", ["src/../src/a.ts"])] })).rejects.toThrow('piece "dots"');
    await expect(run({ pieces: [w("up", ["..\\a.ts"])] })).rejects.toThrow("repo-relative");
  });
  it("defaults ids by index so titles may repeat", async () => {
    const out = await run({ pieces: [{ title: "t", prompt: "p", readOnly: true }, { title: "t", prompt: "p", readOnly: true }] });
    expect(out.map((o: { id: string }) => o.id)).toEqual(["p1", "p2"]);
  });
});

describe("jev-fanout scheduling", () => {
  it("runs dependsOn in waves and parallel pieces together", async () => {
    const waves: string[][] = [];
    await run({ pieces: [w("a", ["a"]), w("b", ["b"]), w("c", ["c"], { dependsOn: ["a", "b"] })] }, { waves, calls: [] });
    expect(waves).toEqual([["a", "b"], ["c"]]);
  });
  it("mode pipeline chains each piece on the previous one", async () => {
    const waves: string[][] = [];
    await run({ mode: "pipeline", pieces: [w("a", ["a"]), w("b", ["b"]), w("c", ["c"])] }, { waves, calls: [] });
    expect(waves).toEqual([["a"], ["b"], ["c"]]);
  });
  it("serializes writers with the same file or a directory prefix, never in one wave", async () => {
    const waves: string[][] = [];
    const out = await run({ pieces: [w("a", ["src/x.ts"]), w("b", ["src/x.ts"]), w("c", ["src"]), w("d", ["lib/y.ts"]), w("e", ["src/*.ts"])] }, { waves, calls: [] });
    for (const wave of waves) for (const [x, y] of [["a", "b"], ["a", "c"], ["b", "c"], ["a", "e"], ["c", "e"]]) expect(wave.includes(x!) && wave.includes(y!)).toBe(false);
    expect(waves[0]).toEqual(["a", "d"]);
    expect(out.find((o: { id: string }) => o.id === "b").serializedBy).toEqual(["a"]);
    expect(out.find((o: { id: string }) => o.id === "d").serializedBy).toBeUndefined();
  });
  it("./src/a.ts and src/a.ts are the same file and serialized", async () => {
    const waves: string[][] = [];
    await run({ pieces: [w("a", ["./src/a.ts"]), w("b", ["src/a.ts"])] }, { waves, calls: [] });
    expect(waves).toEqual([["a"], ["b"]]);
  });
  it("serializing does not forward the earlier writer's output", async () => {
    const calls: Calls = [];
    await run({ pieces: [w("a", ["x"]), w("b", ["x"])] }, { calls, reply: l => `SECRET-${l}` });
    expect(calls[1]!.prompt).not.toContain("SECRET-a");
  });
  it("runs overlapping readOnly pieces together and chunks more than 16 ready pieces", async () => {
    const waves: string[][] = [];
    const pieces = Array.from({ length: 20 }, (_, i) => ({ id: `r${i}`, title: `r${i}`, prompt: "p", readOnly: true, files: ["same.ts"] }));
    await run({ pieces }, { waves, calls: [] });
    expect(waves.map(x => x.length)).toEqual([16, 4]);
  });
});

describe("jev-fanout agents and prompts", () => {
  it("readOnly defaults to jev-explorer, writers to jev-builder, explicit type wins but keeps read-only line", async () => {
    const calls: Calls = [];
    await run({ pieces: [{ id: "s", title: "s", prompt: "look", readOnly: true }, w("e", ["f"]), { id: "x", title: "x", prompt: "look", readOnly: true, agentType: "jev-builder" }] }, { calls });
    const t = (l: string) => calls.find(c => c.opts.label === l)!;
    expect(t("s").opts.agentType).toBe("jev-explorer");
    expect(t("e").opts.agentType).toBe("jev-builder");
    expect(t("x").opts.agentType).toBe("jev-builder");
    expect(t("x").prompt).toContain("Read-only: do not edit any file");
    expect(t("e").prompt).toContain("Edit only these files: f");
  });
  it("passes model/effort only when supplied", async () => {
    const calls: Calls = [];
    await run({ pieces: [w("a", ["a"], { model: "haiku", effort: "low" }), w("b", ["b"])] }, { calls });
    expect(calls[0]!.opts).toMatchObject({ model: "haiku", effort: "low" });
    expect("model" in calls[1]!.opts || "effort" in calls[1]!.opts).toBe(false);
  });
  it("injects the dependency's Handoff section or a 600-char head, capped at 2000 total", async () => {
    const calls: Calls = [];
    const long = "x".repeat(5000);
    await run({ pieces: [
      w("a", ["a"]), w("b", ["b"]), w("c", ["c"]), w("d", ["d"]), w("e", ["e"]),
      w("z", ["z"], { dependsOn: ["a", "b", "c", "d", "e"] }),
    ] }, { calls, reply: l => l === "a" ? `huge log ${long}\nfiles changed: a.ts\nHandoff: use fnA in a.ts` : long });
    const z = calls.find(c => c.opts.label === "z")!.prompt;
    expect(z).toContain("use fnA in a.ts");
    expect(z).not.toContain("huge log");
    expect(z).toContain("trimmed to 2000 chars");
    const injected = z.slice(0, z.indexOf("do z"));
    expect(injected.length).toBeLessThan(2000 + 200);
    expect(injected).not.toContain("x".repeat(601));
  });
});

describe("jev-fanout failure handling", () => {
  it("holds only transitive dependents of a failed piece; unrelated pieces still run", async () => {
    const calls: Calls = [];
    const out = await run({ pieces: [w("a", ["a"]), w("b", ["b"], { dependsOn: ["a"] }), w("c", ["c"], { dependsOn: ["b"] }), w("u", ["u"])] }, {
      calls, reply: l => { if (l === "a") throw new Error("boom"); return `r:${l}`; } });
    const st = Object.fromEntries(out.map((o: { id: string; status: string }) => [o.id, o.status]));
    expect(st).toEqual({ a: "failed", b: "held", c: "held", u: "ok" });
    expect(calls.map(c => c.opts.label).sort()).toEqual(["a", "u"]);
    expect(out[0].reason).toBe("boom");
  });
  it("a writer serialized behind a failed writer (no dependsOn) still runs", async () => {
    const out = await run({ pieces: [w("a", ["x"]), w("b", ["x"])] }, { reply: l => { if (l === "a") throw new Error("boom"); return "ok"; } });
    expect(out.map((o: { status: string }) => o.status)).toEqual(["failed", "ok"]);
    expect(out[1].serializedBy).toEqual(["a"]);
  });
  it("empty/null/error-flag results fail", async () => {
    const out = await run({ pieces: [w("a", ["a"]), w("b", ["b"]), w("c", ["c"])] }, { reply: l => ({ a: null, b: "  ", c: { error: "x" } }[l as "a"]) });
    expect(out.map((o: { status: string }) => o.status)).toEqual(["failed", "failed", "failed"]);
  });
  it("unknown result is not success: dependents held unless continueOnUnknown", async () => {
    const mk = (extra: object) => run({ pieces: [w("a", ["a"], extra), w("b", ["b"], { dependsOn: ["a"] })] }, { reply: l => l === "a" ? {} : "done" });
    const held = await mk({});
    expect(held.map((o: { status: string }) => o.status)).toEqual(["unknown", "held"]);
    expect(held[1].reason).toBe("held: dependency unknown");
    const cont = await mk({ continueOnUnknown: true });
    expect(cont.map((o: { status: string }) => o.status)).toEqual(["unknown", "ok"]);
  });
});

describe("jev-fanout reviewer", () => {
  it("runs only when requested and sees a compact summary, not worker output", async () => {
    const calls: Calls = [];
    const big = `first line\n${"LOGLINE ".repeat(200)}\nfiles changed: a.ts`;
    const none = await run({ pieces: [w("a", ["a"])] }, { calls: [], reply: () => big });
    expect(none.map((o: { id: string }) => o.id)).toEqual(["a"]);
    const out = await run({ reviewer: true, pieces: [w("a", ["a"])] }, { calls, reply: l => l === "review" ? "ok" : big });
    const rv = calls.find(c => c.opts.label === "review")!;
    expect(rv.opts.agentType).toBe("jev-reviewer");
    expect(rv.prompt).toContain("first line");
    expect(rv.prompt).toContain("files changed: a.ts");
    expect(rv.prompt).not.toContain("LOGLINE LOGLINE");
    expect(out.at(-1).id).toBe("review");
  });
});

describe("jev-fanout reviewer failure", () => {
  it("keeps piece results and reports a failed reviewer entry when the reviewer throws", async () => {
    const out = await run({ reviewer: true, pieces: [w("a", ["a"])] }, { reply: l => { if (l === "review") throw new Error("usage limit"); return "done"; } });
    expect(out[0]).toMatchObject({ id: "a", status: "ok", result: "done" });
    expect(out.at(-1)).toMatchObject({ id: "review", status: "failed", reason: "usage limit" });
  });
});

describe("jev-fanout source", () => {
  it("uses no nondeterministic APIs", () => {
    expect(src).not.toMatch(/Date\.now|Math\.random|new Date\(/);
  });
});
