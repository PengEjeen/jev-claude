import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";
import { catalogKey } from "../src/workflow-core.ts";

const src = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "workflows", "jev-fanout.js"), "utf8").replace("export const", "const");
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
type Opts = { label: string; agentType: string; model?: string; effort?: string; schema?: unknown };
type Calls = { prompt: string; opts: Opts }[];
const okR = (label: string, extra: object = {}) => ({ ok: true, summary: `r:${label}`, files: [], checks: [], ...extra });
// reply(label) may return a value, a promise (to gate a piece) or throw; events logs start/end order.
const run = (args: unknown, o: { calls?: Calls; events?: string[]; reply?: (label: string) => unknown } = {}) =>
  new AsyncFunction("args", "agent", "parallel", "log", src)(
    args,
    async (prompt: string, opts: Opts) => {
      o.calls?.push({ prompt, opts });
      o.events?.push(`start:${opts.label}`);
      const v = await (o.reply ? o.reply(opts.label) : okR(opts.label));
      o.events?.push(`end:${opts.label}`);
      return v;
    },
    () => { throw new Error("parallel is a barrier and must not be used"); },
    () => {});
const gate = () => { let open!: (v?: unknown) => void; const p = new Promise(r => { open = r; }); return { p, open }; };
const w = (id: string, files: string[], extra: object = {}) => ({ id, title: id, prompt: `do ${id}`, files, ...extra });
type Out = { id: string; status: string; reason?: string; serializedBy?: string[] };
const st = (out: Out[]) => Object.fromEntries(out.map(o => [o.id, o.status]));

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
  it("rejects the id review and treats '.', 'a/./b' and repeated slashes as overlapping paths", async () => {
    await expect(run({ pieces: [w("review", ["x"])] })).rejects.toThrow('"review"');
    for (const f of [".", "./", "src/./x.ts", "src//x.ts", "src/x.ts/"]) {
      const out: Out[] = await run({ pieces: [w("a", ["src/x.ts"]), w("b", [f])] });
      expect(out.find(o => o.id === "b")!.serializedBy, f).toEqual(["a"]);
    }
  });
  it("defaults ids by index so titles may repeat", async () => {
    const out = await run({ pieces: [{ title: "t", prompt: "p", readOnly: true }, { title: "t", prompt: "p", readOnly: true }] });
    expect(out.map((o: { id: string }) => o.id)).toEqual(["p1", "p2"]);
  });
});

describe("jev-fanout scheduling", () => {
  it("a slow independent piece does not delay a chain: C starts before A ends", async () => {
    const events: string[] = [];
    const g = gate();
    const p = run({ pieces: [w("a", ["a"]), w("b", ["b"]), w("c", ["c"], { dependsOn: ["b"] })] }, { events, reply: l => l === "a" ? g.p.then(() => okR("a")) : okR(l) });
    await vi.waitFor(() => expect(events).toContain("end:c"));
    expect(events).not.toContain("end:a");
    g.open();
    expect(st(await p)).toEqual({ a: "ok", b: "ok", c: "ok" });
  });
  it("a piece waits only for its own dependencies, not the whole wave", async () => {
    const events: string[] = [];
    const g = gate();
    const p = run({ pieces: [w("a", ["a"]), w("b", ["b"]), w("c", ["c"], { dependsOn: ["a"] })] }, { events, reply: l => l === "b" ? g.p.then(() => okR("b")) : okR(l) });
    await vi.waitFor(() => expect(events).toContain("end:c"));
    g.open();
    await p;
  });
  it("mode pipeline chains each piece on the previous one", async () => {
    const events: string[] = [];
    await run({ mode: "pipeline", pieces: [w("a", ["a"]), w("b", ["b"]), w("c", ["c"])] }, { events });
    expect(events).toEqual(["start:a", "end:a", "start:b", "end:b", "start:c", "end:c"]);
  });
  it("serializes overlapping writers (file, dir prefix, glob, ./ form) and reports serializedBy", async () => {
    const events: string[] = [];
    const out: Out[] = await run({ pieces: [w("a", ["src/x.ts"]), w("b", ["./src/x.ts"]), w("c", ["src"]), w("d", ["lib/y.ts"]), w("e", ["src/*.ts"])] }, { events });
    for (const [x, y] of [["a", "b"], ["a", "c"], ["b", "c"], ["a", "e"], ["c", "e"]]) {
      const [s1, e1, s2, e2] = [`start:${x}`, `end:${x}`, `start:${y}`, `end:${y}`].map(v => events.indexOf(v)) as [number, number, number, number];
      expect(e1 < s2 || e2 < s1).toBe(true);
    }
    expect(events.indexOf("start:d")).toBeLessThan(events.indexOf("end:a"));
    expect(out.find(o => o.id === "b")!.serializedBy).toEqual(["a"]);
    expect(out.find(o => o.id === "d")!.serializedBy).toBeUndefined();
  });
  it("serializing does not forward the earlier writer's output", async () => {
    const calls: Calls = [];
    await run({ pieces: [w("a", ["x"]), w("b", ["x"])] }, { calls, reply: l => okR(l, { summary: `SECRET-${l}` }) });
    expect(calls[1]!.prompt).not.toContain("SECRET-a");
  });
  it("never runs more than 16 agents at once", async () => {
    let live = 0, peak = 0;
    const pieces = Array.from({ length: 20 }, (_, i) => ({ id: `r${i}`, title: `r${i}`, prompt: "p", readOnly: true }));
    const out: Out[] = await run({ pieces }, { reply: async l => { live++; peak = Math.max(peak, live); await new Promise(r => setTimeout(r, 5)); live--; return okR(l); } });
    expect(peak).toBe(16);
    expect(out.every(o => o.status === "ok")).toBe(true);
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
    expect(t("e").opts.schema).toBeTruthy();
  });
  it("passes model/effort only when supplied", async () => {
    const calls: Calls = [];
    await run({ pieces: [w("a", ["a"], { model: "haiku", effort: "low" }), w("b", ["b"])] }, { calls });
    expect(calls[0]!.opts).toMatchObject({ model: "haiku", effort: "low" });
    expect("model" in calls[1]!.opts || "effort" in calls[1]!.opts).toBe(false);
  });
  it("does not repeat the Edit-only line when the piece prompt has it", async () => {
    const calls: Calls = [];
    await run({ pieces: [w("a", ["a"], { prompt: "do a\nEdit only these files: a" })] }, { calls });
    expect(calls[0]!.prompt.match(/Edit only these files/g)).toHaveLength(1);
  });
  it("keeps the plan marker as the first line of the prompt", async () => {
    const calls: Calls = [];
    await run({ planId: "P1", pieces: [w("a", ["a"], { prompt: "<!--jev-plan:P1:a-->\ndo a" }), w("b", ["b"], { prompt: "<!--jev-plan:P1:b-->\ndo b", dependsOn: ["a"] })] }, { calls });
    expect(calls[0]!.prompt.split("\n")[0]).toBe("<!--jev-plan:P1:a-->");
    expect(calls[1]!.prompt.split("\n")[0]).toBe("<!--jev-plan:P1:b-->");
  });
  it("gives a dependent the dependency's summary, files, checks and contract, capped at 6000 total with the contract cut and marked, never mid-line elsewhere", async () => {
    const calls: Calls = [];
    const long = "x".repeat(5000);
    await run({ pieces: [
      w("a", ["a"]), w("b", ["b"]), w("c", ["c"]), w("d", ["d"]), w("e", ["e"]),
      w("z", ["z"], { dependsOn: ["a", "b", "c", "d", "e"] }),
    ] }, { calls, reply: l => l === "a" ? okR("a", { summary: "use fnA", files: ["a.ts"], checks: [{ cmd: "npm test", pass: true }], followups: ["SECRETFOLLOW"], contract: `POST /a {id}${"c".repeat(3000)}` }) : okR(l, { summary: long, contract: long }) });
    const z = calls.find(c => c.opts.label === "z")!.prompt;
    expect(z).toContain("use fnA");
    expect(z).toContain("files: a.ts");
    expect(z).toContain("npm test:pass");
    expect(z).not.toContain("SECRETFOLLOW");
    expect(z).toContain("contract: POST /a {id}");
    expect(z).not.toContain("c".repeat(2400));
    expect(z).toContain("[contract cut]");
    expect(z).toContain("trimmed to 6000 chars");
    const injected = z.slice(z.indexOf("Facts from"), z.indexOf("Edit only"));
    expect(injected.length).toBeLessThan(6000 + 300);
    expect(injected).not.toContain("x".repeat(2001));
  });
});

describe("jev-fanout results and progress", () => {
  const withLog = async (args: unknown, reply: (l: string) => unknown) => {
    const lines: string[] = [];
    const out = await new AsyncFunction("args", "agent", "parallel", "log", src)(args, async (_p: string, o: Opts) => reply(o.label), () => { throw new Error("no"); }, (m: string) => lines.push(m));
    return { out: out as Out[] & { id: string; result?: string }[], lines };
  };
  it("returns a worker summary of up to 2000 characters whole and passes it whole to a single dependent", async () => {
    const calls: Calls = [];
    const note = `${"detail ".repeat(100)}CHOICE-AT-THE-END`; // 700+ chars, the part the old 600 cap cut away
    const out = await run({ pieces: [w("a", ["a"]), w("b", ["b"], { dependsOn: ["a"] })] }, { calls, reply: l => l === "a" ? okR("a", { summary: note }) : okR(l) }) as { id: string; result?: string }[];
    expect(out.find(o => o.id === "a")!.result).toBe(note);
    expect(calls.find(c => c.opts.label === "b")!.prompt).toContain("CHOICE-AT-THE-END");
  });
  it("carries decisions, contract and open as their own fields to the dependent and to the lead, apart from the summary", async () => {
    const calls: Calls = [];
    const out = await run({ pieces: [w("a", ["a"]), w("b", ["b"], { dependsOn: ["a"] })] }, { calls, reply: l => l === "a" ? okR("a", { summary: "done", contract: "POST /x {id}", decisions: "Import button is shown to managers only", assumptions: ["Members do not see it"], open: "member view untested" }) : okR(l) }) as { id: string; result?: string; contract?: string; decisions?: string; open?: string }[];
    const row = out.find(o => o.id === "a")!;
    expect(row).toMatchObject({ result: "done", contract: "POST /x {id}", decisions: "Import button is shown to managers only", assumptions: ["Members do not see it"], open: "member view untested" });
    const b = calls.find(c => c.opts.label === "b")!.prompt;
    expect(b).toContain("decisions: Import button is shown to managers only");
    expect(b).toContain("assumptions: Members do not see it");
    expect(b).toContain("contract: POST /x {id}");
    expect(b).toContain("open: member view untested");
    expect(calls.find(c => c.opts.label === "a")!.prompt).toContain("decisions");
  });
  it("tells a writer how to use Bash and to keep assumptions apart from decisions; a reader gets no Bash line", async () => {
    const calls: Calls = [];
    await run({ pieces: [w("a", ["a"]), { title: "r", prompt: "read", readOnly: true }] }, { calls });
    expect(calls[0]!.prompt).toMatch(/one plain command per call.*compound commands, brace expansion and shell variables.*`sleep`.*only your own module/);
    expect(calls[0]!.prompt).toMatch(/assumptions \(behaviour the request does not state.*keep these apart from decisions/);
    expect(JSON.stringify(calls[0]!.opts.schema)).toContain('"assumptions":{"type":"array"');
    expect(calls[1]!.prompt).not.toContain("Bash:");
    const { description } = (calls[0]!.opts.schema as { properties: { assumptions: { description: string } } }).properties.assumptions;
    for (const text of [calls[0]!.prompt, description]) {
      expect(text).toMatch(/only when the request leaves it open and a different choice would change who may see, open or do something.*stored, changed, deleted, lost or exposed.*external contract.*main behaviour/);
      expect(text).toMatch(/Always report a choice about access or data, even when the server already enforces it.*hides or disables a control for a role.*"The Import CSV button is shown only to managers"; saying it only in decisions is wrong, and it does not count against the limit/);
      expect(text).toMatch(/default selections.*leftover selections are not assumptions: put them in decisions/);
      expect(text).toMatch(/At most 2 others per task \(also per task when you do several\), most important first; none is a normal answer/);
    }
  });
  it("keeps every assumption a worker reports, even over its limit", async () => {
    const out = await run({ pieces: [w("a", ["a"])] }, { reply: () => okR("a", { assumptions: ["one", "two", "three"] }) }) as { assumptions?: string[] }[];
    expect(out[0]!.assumptions).toEqual(["one", "two", "three"]);
  });
  it("marks a decisions or open note over 600 characters as cut and omits empty fields from the row", async () => {
    const out = await run({ pieces: [w("a", ["a"]), w("b", ["b"])] }, { reply: l => l === "a" ? okR("a", { decisions: "d".repeat(900) }) : okR(l) }) as { id: string; decisions?: string; open?: string; contract?: string }[];
    expect(out.find(o => o.id === "a")!.decisions).toMatch(/\[decisions cut\]$/);
    expect(out.find(o => o.id === "b")).not.toHaveProperty("decisions");
    expect(out.find(o => o.id === "b")).not.toHaveProperty("open");
    expect(out.find(o => o.id === "b")).not.toHaveProperty("assumptions");
  });
  it("marks a cut summary instead of cutting silently", async () => {
    const calls: Calls = [];
    await run({ pieces: [w("a", ["a"]), w("b", ["b"], { dependsOn: ["a"] })] }, { calls, reply: l => l === "a" ? okR("a", { summary: "y".repeat(9000) }) : okR(l) });
    expect(calls.find(c => c.opts.label === "b")!.prompt).toContain("[summary cut]");
  });
  it("logs when each piece starts and ends, with the agent and the status", async () => {
    const { lines } = await withLog({ pieces: [w("a", ["a"]), w("b", ["b"], { dependsOn: ["a"] })] }, l => l === "a" ? okR("a") : { ok: false, summary: "boom" });
    expect(lines).toContain('jev-fanout: start "a" (a) as jev-builder');
    expect(lines.some(l => l.startsWith('jev-fanout: done "a" ok'))).toBe(true);
    expect(lines.some(l => l.startsWith('jev-fanout: done "b" failed'))).toBe(true);
  });
});

describe("jev-fanout result judgement and isolation", () => {
  it("null, throw, ok:false and empty string are failed with a reason", async () => {
    const replies: Record<string, () => unknown> = {
      a: () => null, b: () => { throw new Error("schema failed"); }, c: () => ({ ok: false, summary: "tests broke" }), d: () => "  ", e: () => okR("e"),
    };
    const out: Out[] = await run({ pieces: Object.keys(replies).map(i => w(i, [i])) }, { reply: l => replies[l]!() });
    expect(st(out)).toEqual({ a: "failed", b: "failed", c: "failed", d: "failed", e: "ok" });
    expect(out.map(o => o.reason)).toEqual(["no result", "schema failed", "tests broke", "empty result", undefined]);
  });
  it("a failure holds only its transitive dependents; independent pieces still run", async () => {
    const calls: Calls = [];
    const out: Out[] = await run({ pieces: [w("a", ["a"]), w("b", ["b"], { dependsOn: ["a"] }), w("c", ["c"], { dependsOn: ["b"] }), w("u", ["u"])] }, {
      calls, reply: l => { if (l === "a") throw new Error("boom"); return okR(l); } });
    expect(st(out)).toEqual({ a: "failed", b: "held", c: "held", u: "ok" });
    expect(calls.map(c => c.opts.label).sort()).toEqual(["a", "u"]);
    expect(out[0]!.reason).toBe("boom");
    expect(out[1]!.reason).toBe("held: dependency a failed");
  });
  it("a writer serialized behind a failed writer (no dependsOn) still runs", async () => {
    const out: Out[] = await run({ pieces: [w("a", ["x"]), w("b", ["x"])] }, { reply: l => { if (l === "a") throw new Error("boom"); return okR(l); } });
    expect(out.map(o => o.status)).toEqual(["failed", "ok"]);
    expect(out[1]!.serializedBy).toEqual(["a"]);
  });
  it("a string result is unknown: dependents held unless continueOnUnknown", async () => {
    const mk = (extra: object) => run({ pieces: [w("a", ["a"]), w("b", ["b"], { dependsOn: ["a"], ...extra })] }, { reply: l => l === "a" ? "done, I think" : okR(l) });
    const held: Out[] = await mk({});
    expect(held.map(o => o.status)).toEqual(["unknown", "held"]);
    expect(held[1]!.reason).toBe("held: dependency a unknown");
    const cont: Out[] = await mk({ continueOnUnknown: true });
    expect(cont.map(o => o.status)).toEqual(["unknown", "ok"]);
  });
  it("outputs files, checks, followups and timestamps", async () => {
    const [o] = await run({ pieces: [w("a", ["a"])] }, { reply: l => okR(l, { files: ["a.ts"], checks: [{ cmd: "t", pass: true }], followups: ["f"] }) });
    expect(o).toMatchObject({ id: "a", status: "ok", result: "r:a", files: ["a.ts"], checks: [{ cmd: "t", pass: true }], followups: ["f"] });
    expect(o.endedAt).toBeGreaterThanOrEqual(o.startedAt);
  });
});

describe("jev-fanout reviewer", () => {
  it("is off by default; when on it sees only {id,status,files,checks}", async () => {
    const none: Out[] = await run({ pieces: [w("a", ["a"])] });
    expect(none.map(o => o.id)).toEqual(["a"]);
    const calls: Calls = [];
    const out: Out[] = await run({ reviewer: true, pieces: [w("a", ["a"])] }, { calls, reply: l => l === "review" ? okR("review") : okR(l, { summary: "SECRETTEXT", files: ["a.ts"], checks: [{ cmd: "t", pass: true }] }) });
    const rv = calls.find(c => c.opts.label === "review")!;
    expect(rv.opts.agentType).toBe("jev-reviewer");
    expect(rv.prompt).toContain('"files":["a.ts"]');
    expect(rv.prompt).toContain('"checks"');
    expect(rv.prompt).not.toContain("SECRETTEXT");
    expect(out.at(-1)!.id).toBe("review");
  });
  it("keeps piece results and reports a failed reviewer entry when the reviewer throws", async () => {
    const out: Out[] = await run({ reviewer: true, pieces: [w("a", ["a"])] }, { reply: l => { if (l === "review") throw new Error("usage limit"); return okR(l); } });
    expect(out[0]).toMatchObject({ id: "a", status: "ok" });
    expect(out.at(-1)).toMatchObject({ id: "review", status: "failed", reason: "usage limit" });
  });
});

describe("jev-fanout source", () => {
  it("uses no random or argless-Date APIs", () => {
    expect(src).not.toMatch(/Math\.random|new Date\(\)/);
  });
});

// Request mode runs against a stub of the bundled core, so these tests do not depend on src/workflow-core.ts.
const STUB = `var JEV = {
  CANDIDATE_SCHEMA: { type: 'object', title: 'stub' },
  normalizeCandidates: raw => raw && Array.isArray(raw.tasks) && raw.tasks.length ? { ok: true, tasks: raw.tasks, notes: ['n1'], common: raw.common, requestEnd: raw.requestEnd, fileLines: raw.fileLines, fullSuite: raw.fullSuite, runFullSuite: raw.runFullSuite } : { ok: false, error: ['bad', 'worse'] },
  planRequest: (tasks, o) => ({ strategy: tasks.length > 1 ? 'parallel' : 'single', candidateStrategy: 'parallel', reason: 'stub', bundles: [], routing: [], notes: [],
    pieces: tasks.map(t => ({ id: t.id, title: t.title, prompt: t.requirement + (o.common ? ' [common:' + o.common + ' end:' + o.requestEnd + ' of:' + o.fileLines + ']' : '') + (o.requestFile ? ' [file:' + o.requestFile + ']' : ''), agentType: 'jev-builder', readOnly: false, files: t.writes, dependsOn: t.dependsOn || [], ...(o.locks.model && { model: o.locks.model }), ...(o.locks.effort && { effort: o.locks.effort }) })) }),
  summarizeVerification: (ps, rows) => ({ unverified: [], interfaces: [], seen: rows.map(r => r.id) }),
  renderSuite: list => list,
  recoveryFor: o => /capability/.test(o.text) ? { retry: true, model: 'opus', reason: 'capability gap' } : { retry: false, reason: 'env' },
};`;
const reqSrc = src.replace(/\/\/ <jev-core:begin>[\s\S]*?\/\/ <jev-core:end>/, () => STUB);
const task = (id: string, extra: object = {}) => ({ id, title: id, requirement: `do ${id}`, writes: [`${id}.ts`], ...extra });
const runReq = (args: unknown, o: { calls?: Calls; events?: string[]; plan?: unknown; reply?: (label: string) => unknown } = {}) =>
  new AsyncFunction("args", "agent", "parallel", "log", reqSrc)(args, async (prompt: string, opts: Opts) => {
    o.calls?.push({ prompt, opts });
    o.events?.push(`start:${opts.label}`);
    const v = opts.label === "plan" ? ("plan" in o ? o.plan : { tasks: [task("a"), task("b")] }) : await (o.reply ? o.reply(opts.label) : okR(opts.label));
    o.events?.push(`end:${opts.label}`);
    return v;
  }, () => {}, () => {});
type Req = { plan: { strategy: string; reason: string; notes: string[] }; results: (Out & { retried?: boolean; retryReason?: string })[] };

describe("jev-fanout request mode", () => {
  it("returns the verification aggregate beside plan and results, and lets workers link checks to criteria", async () => {
    const calls: Calls = [];
    const out = await runReq({ request: "build X" }, { calls }) as Req & { verification: { unverified: unknown[]; interfaces: unknown[]; seen: string[] } };
    expect(out.verification).toMatchObject({ unverified: [], interfaces: [], seen: ["a", "b"] });
    expect(JSON.stringify(calls[2]!.opts.schema)).toMatch(/criterion[\s\S]*env-blocked/);
  });
  it("returns the planner's full-suite commands whether or not a file changed, with no extra agent", async () => {
    const fullSuite = [{ cmd: "npm test" }];
    const calls: Calls = [];
    const run = async (files: string[], tasks = [task("a")], c?: Calls) => (await runReq({ request: "x" }, { ...(c && { calls: c }), plan: { tasks, fullSuite }, reply: l => okR(l, { files }) }) as { verification: { fullSuite?: unknown } }).verification;
    expect((await run(["a.ts"], [task("a")], calls)).fullSuite).toEqual(fullSuite);
    expect(calls.map(c => c.opts.label)).toEqual(["plan", "a"]);
    expect(calls[0]!.prompt).toMatch(/return fullSuite[\s\S]*confirmed[\s\S]*empty list[\s\S]*No compound commands/);
    expect((await run([])).fullSuite).toEqual(fullSuite);
    const failed = await runReq({ request: "x" }, { plan: null, reply: l => okR(l, { files: ["a.ts"] }) }) as { verification: object };
    expect(failed.verification).not.toHaveProperty("fullSuite");
  });
  it("plans with one read-only explorer, then runs a parallel plan concurrently", async () => {
    const calls: Calls = [], events: string[] = [];
    const g = gate();
    const p: Promise<Req> = runReq({ request: "build X" }, { calls, events, reply: l => l === "a" ? g.p.then(() => okR("a")) : okR(l) });
    await vi.waitFor(() => expect(events).toContain("end:b"));
    expect(events).not.toContain("end:a");
    g.open();
    const out = await p;
    expect(calls[0]!.opts).toMatchObject({ label: "plan", phase: "Plan", agentType: "jev-explorer", model: "sonnet", effort: "medium", schema: { title: "stub" } });
    expect(calls[0]!.prompt.startsWith("build X")).toBe(true);
    expect(out.plan).toMatchObject({ strategy: "parallel", reason: "stub", notes: ["n1"] });
    expect(st(out.results)).toEqual({ a: "ok", b: "ok" });
  });
  it("a single plan calls exactly one builder", async () => {
    const calls: Calls = [];
    const out: Req = await runReq({ request: "x" }, { calls, plan: { tasks: [task("a")] } });
    expect(calls.map(c => c.opts.agentType)).toEqual(["jev-explorer", "jev-builder"]);
    expect(out.plan.strategy).toBe("single");
  });
  it("a null planner result falls back to one builder with the whole request, without a second planner call", async () => {
    const calls: Calls = [];
    const out: Req & { plan: { planner: { attempts: number } } } = await runReq({ request: "do it all" }, { calls, plan: null });
    expect(out.plan).toMatchObject({ strategy: "single", reason: "planner returned no usable candidates", planner: { ok: false, attempts: 1 } });
    expect(calls.map(c => c.opts.agentType)).toEqual(["jev-explorer", "jev-builder"]);
    expect(calls[1]!.prompt).toContain("do it all");
  });
  it("invalid candidates: one corrected planner call, then the single fallback with the errors and no piece from the list", async () => {
    const calls: Calls = [];
    const out: Req & { plan: { errors: string[]; planner: { ok: boolean; attempts: number } } } = await runReq({ request: "do it all" }, { calls, plan: { tasks: [], junk: task("ghost") } });
    expect(calls.map(c => c.opts.agentType)).toEqual(["jev-explorer", "jev-explorer", "jev-builder"]);
    expect(calls[2]!.opts.label).not.toBe("plan");
    expect(calls[1]!.prompt).toContain("your previous answer was invalid: bad; worse; return a corrected list");
    expect(calls[1]!.prompt.startsWith(calls[0]!.prompt)).toBe(true);
    expect(calls[2]!.opts.agentType).toBe("jev-builder");
    expect(calls[2]!.prompt).toContain("do it all");
    expect(calls[2]!.prompt).not.toContain("ghost");
    expect(out.plan.errors).toEqual(["bad", "worse"]);
    expect(out.plan.reason).toContain("candidates invalid");
    expect(out.plan.planner).toMatchObject({ ok: false, attempts: 2 });
    expect(out.results).toHaveLength(1);
  });
  it("a corrected second answer is used (attempts 2); a null second answer falls back with the first errors", async () => {
    let n = 0;
    const mk = (second: unknown) => new AsyncFunction("args", "agent", "parallel", "log", reqSrc)({ request: "r" },
      async (_p: string, o: Opts) => o.label === "plan" ? (n++ === 0 ? { tasks: [] } : second) : okR(o.label), () => {}, () => {});
    const good = await mk({ tasks: [task("a")] });
    expect(good.plan).toMatchObject({ strategy: "single", planner: { ok: true, attempts: 2 } });
    expect(good.plan.errors).toBeUndefined();
    n = 0;
    const none = await mk(null);
    expect(none.plan).toMatchObject({ errors: ["bad", "worse"], planner: { ok: false, attempts: 2 } });
    expect(none.plan.reason).toContain("candidates invalid");
  });
  it("hands the common references and the requestFile path to planRequest", async () => {
    const calls: Calls = [];
    await runReq({ requestFile: "/t/r.md" }, { calls, plan: { common: ["1-2"], requestEnd: 8, fileLines: 9, tasks: [task("a")] } });
    expect(calls[1]!.prompt).toContain("[common:1-2 end:8 of:9] [file:/t/r.md]");
  });
  it("the planner prompt asks for feature grouping, references instead of copies and own-list dependsOn", async () => {
    for (const a of [{ request: "x" }, { requestFile: "/t/r.md" }]) {
      const calls: Calls = [];
      await runReq(a, { calls });
      for (const t of ["Investigate the repository first", "Not knowing the scope is a reason to read the code", "Bundle tightly coupled work into ONE task", "truly independent work as separate tasks", "difficulty, risk", "Never copy or retell the request", "ids from your own list", "feature", "contract: only when another task depends on it", "common:", "stop exploring", "confirm every writes path", "At most 5 per task", "about 1,500 output tokens", "about 4,000", "return findings", "Read only as far as the decomposition and the dependency judgment need", "unverified"]) expect(calls[0]!.prompt.toLowerCase(), t).toContain(t.toLowerCase());
      expect(calls[0]!.prompt).toContain("requestFile" in a ? "line ranges of the request file" : "exact headings of the request");
    }
  });
  it("a dependent receives the predecessor's contract", async () => {
    const calls: Calls = [];
    await runReq({ request: "x" }, { calls, plan: { tasks: [task("a"), task("c", { dependsOn: ["a"] })] }, reply: l => okR(l, { contract: "GET /a -> {id:number}" }) });
    expect(calls.find(c => c.opts.label === "c")!.prompt).toContain("contract: GET /a -> {id:number}");
  });
  it("the worker result schema describes an optional contract string", async () => {
    const calls: Calls = [];
    await runReq({ pieces: [w("a", ["a"])] }, { calls });
    const sch = calls[0]!.opts.schema as { properties: { contract: { type: string; description: string } }; required: string[] };
    expect(sch.properties.contract).toMatchObject({ type: "string", description: expect.stringContaining("exact endpoints, field names and response shapes") });
    expect(sch.required).not.toContain("contract");
  });
  it("a thrown planner error falls back the same way", async () => {
    const out: Req = await new AsyncFunction("args", "agent", "parallel", "log", reqSrc)({ request: "r" },
      async (_p: string, o: Opts) => { if (o.label === "plan") throw new Error("schema"); return okR(o.label); }, () => {}, () => {});
    expect(out.plan.reason).toBe("planner returned no usable candidates");
    expect(out.results).toHaveLength(1);
  });
  it("retries a capability failure once with the recovery model; env failures are not retried; others are not re-run", async () => {
    const calls: Calls = [];
    let n = 0;
    const out: Req = await runReq({ request: "x", reviewer: false }, { calls, plan: { tasks: [task("a"), task("b"), task("c", { dependsOn: ["a"] })] },
      reply: l => { if (l === "a" && n++ === 0) return { ok: false, summary: "capability: too hard" }; if (l === "b") return { ok: false, summary: "EACCES denied" }; return okR(l); } });
    const ran = (l: string) => calls.filter(c => c.opts.label === l);
    expect(ran("a")).toHaveLength(2);
    expect(ran("a")[1]!.opts.model).toBe("opus");
    expect(ran("b")).toHaveLength(1);
    expect(ran("c")).toHaveLength(1);
    expect(st(out.results)).toEqual({ a: "ok", b: "failed", c: "ok" });
    expect(out.results[0]).toMatchObject({ retried: true, retryReason: "capability gap" });
    expect(out.results[1]!.retried).toBeUndefined();
  });
  it("a piece that fails again after its retry stays failed and holds dependents", async () => {
    const out: Req = await runReq({ request: "x" }, { plan: { tasks: [task("a"), task("c", { dependsOn: ["a"] })] }, reply: l => l === "a" ? { ok: false, summary: "capability" } : okR(l) });
    expect(st(out.results)).toEqual({ a: "failed", c: "held" });
  });
  it("forwards model and effort locks to the planner and the planned pieces; the planner defaults to sonnet", async () => {
    const calls: Calls = [];
    await runReq({ request: "x", model: "haiku", effort: "low" }, { calls });
    expect(calls.every(c => c.opts.model === "haiku" && c.opts.effort === "low")).toBe(true);
  });
  it("pieces mode keeps its plain array and never calls the planner", async () => {
    const calls: Calls = [];
    const out = await runReq({ pieces: [w("a", ["a"])] }, { calls });
    expect(Array.isArray(out)).toBe(true);
    expect(calls.map(c => c.opts.label)).toEqual(["a"]);
  });
  it("two of request, requestFile and pieces is an error before anything runs", async () => {
    const calls: Calls = [];
    for (const a of [{ request: "x", pieces: [w("a", ["a"])] }, { requestFile: "/t/r.md", pieces: [w("a", ["a"])] }, { request: "x", requestFile: "/t/r.md" }])
      await expect(runReq(a, { calls })).rejects.toThrow("exactly one of");
    await expect(runReq({ requestFile: "  " })).rejects.toThrow("non-empty");
    expect(calls).toEqual([]);
  });
  it("request mode reports plan.source and plan.planner", async () => {
    const out: Req & { plan: { source: string; planner: unknown } } = await runReq({ request: "x", model: "haiku" });
    expect(out.plan).toMatchObject({ source: "request", planner: { agentType: "jev-explorer", model: "haiku", ok: true, attempts: 1 } });
    const nul: typeof out = await runReq({ request: "x" }, { plan: null });
    expect(nul.plan).toMatchObject({ planner: { model: "sonnet", ok: false } });
  });
});

// The real bundled core: direct versus delegate is decided by planRequest, not by a stub.
const runReal = (args: unknown, plan: unknown, calls: Calls = []) =>
  new AsyncFunction("args", "agent", "parallel", "log", src)(args, async (prompt: string, opts: Opts) => { calls.push({ prompt, opts }); return opts.label === "plan" ? plan : okR(opts.label); }, () => {}, () => {});
describe("jev-fanout direct outcome (real core)", () => {
  const small = (pad = "") => ({ findings: "cli.ts parses argv in main()", tasks: [{ id: "a", title: "Add flag", requirement: `Add the --dry flag${pad}`, writes: ["src/cli.ts"], contract: "flag --dry:boolean", size: "small" }] });
  it("a small coupled request makes only the planner call and returns the handoff", async () => {
    const calls: Calls = [];
    const out = await runReal({ request: "x" }, small(), calls);
    expect(calls.map(c => c.opts.label)).toEqual(["plan"]);
    expect(out.results).toEqual([]);
    expect(out.plan.strategy).toBe("direct");
    expect(out.plan.handoff.tasks[0]).toMatchObject({ id: "a", requirement: "Add the --dry flag", contract: "flag --dry:boolean" });
    expect(out.plan.handoff.text).toContain("cli.ts parses argv in main()");
    expect(out.plan.planner).toMatchObject({ ok: true, attempts: 1 });
  });
  it("padding the requirement does not change the outcome; requestFile adds the pointer", async () => {
    const out = await runReal({ requestFile: "/t/r.md" }, small(" ".repeat(3000)));
    expect(out.plan.strategy).toBe("direct");
    expect(out.plan.handoff.text).toContain("The complete original request is in /t/r.md");
  });
  it("a lone heavy bundle still runs exactly one builder", async () => {
    const calls: Calls = [];
    const out = await runReal({ request: "x" }, { tasks: [{ id: "a", title: "a", requirement: "big", writes: ["a/"], size: "large" }] }, calls);
    expect(calls.map(c => c.opts.agentType)).toEqual(["jev-explorer", "jev-builder"]);
    expect(out.plan.strategy).toBe("delegate");
    expect(out.plan.handoff).toBeUndefined();
  });
  it("a direct or read-only plan carries the full suite too", async () => {
    const fullSuite = [{ cmd: "npm test", kind: "test", scoped: "npm test" }];
    const rendered = [{ cmd: "cd '.' && npm test", kind: "test" }];
    const direct = await runReal({ request: "x" }, { ...small(), fullSuite });
    expect(direct.verification.fullSuite).toEqual(rendered);
    const read = await runReal({ request: "x" }, { fullSuite, tasks: [{ id: "a", title: "a", requirement: "read", reads: ["a/"], size: "large" }] });
    expect(read.results).toHaveLength(1);
    expect(read.verification.fullSuite).toEqual(rendered);
  });
  const guardOf = (prompt: string) => JSON.parse(/\n\[JEV guard\] (.+)$/.exec(prompt)![1]!);
  const suite = { fullSuite: [{ cmd: "npm test", kind: "test" }], install: [{ cmd: "npm ci", cwd: "web" }], root: "/repo" };
  const big = (id: string) => ({ id, title: id, requirement: `do ${id}`, writes: [`${id}/`], size: "large" });
  it("a single writer installs first but gets no full-suite order; the guard line comes last", async () => {
    const calls: Calls = [];
    const out = await runReal({ requestFile: "/repo/.jev/requests/r.md" }, { ...suite, requestEnd: 1, fileLines: 1, tasks: [big("a")] }, calls);
    expect(out.verification.fullSuite).toEqual([{ cmd: "cd '/repo' && npm test", kind: "test" }]);
    expect(calls.map(c => c.opts.label)).toEqual(["plan", "a"]);
    const prompt = calls[1]!.prompt;
    expect(prompt.slice(0, prompt.lastIndexOf("[JEV guard]"))).not.toContain("npm test");
    expect(prompt).not.toContain("only worker");
    expect(prompt).toContain("\ncd '/repo/web' && npm ci\n");
    expect(guardOf(prompt)).toEqual({ suite: [{ cmd: "cd '/repo' && npm test", kind: "test" }] });
    expect(out.verification).not.toHaveProperty("runFullSuite");
  });
  it("several writers get one install step per directory that holds nobody", async () => {
    const calls: Calls = [], logs: string[] = [];
    const plan = { ...suite, tasks: [big("a"), big("b")] };
    await new AsyncFunction("args", "agent", "parallel", "log", src)({ request: "x" }, async (prompt: string, opts: Opts) => {
      calls.push({ prompt, opts });
      return opts.label === "plan" ? plan : opts.label === "install" ? { ok: false, summary: "no network" } : okR(opts.label);
    }, () => {}, (line: string) => logs.push(line));
    expect(calls.map(c => c.opts.label)).toEqual(["plan", "install", "a", "b"]);
    expect(calls[1]!.opts).toMatchObject({ agentType: "jev-builder", effort: "low" });
    expect(calls[1]!.prompt).toContain("cd 'web' && npm ci");
    expect(calls[1]!.prompt).not.toContain("[JEV guard]");
    for (const c of calls.slice(2)) {
      expect(c.prompt).toContain("env-blocked");
      expect(c.prompt).toContain("Other workers are editing too");
    }
    expect(logs.some(l => l.includes("dependency install failed (cd 'web' && npm ci): no network"))).toBe(true);
  });
  it.each([
    ["sensitive", { sensitive: true }, true],
    ["a tdd reason", { tdd: "data-migration" }, true],
    ["user-requested tdd and high risk only", { tdd: "user-request", risk: "high" }, false],
  ])("sets the full-suite exception flag from %s", async (_n, extra, set) => {
    const calls: Calls = [];
    const out = await runReal({ request: "x" }, { ...suite, tasks: [{ ...big("a"), ...extra }] }, calls);
    expect(out.verification.runFullSuite).toBe(set ? true : undefined);
    expect(guardOf(calls.at(-1)!.prompt).runFullSuite).toBe(set ? true : undefined);
    const direct = await runReal({ request: "x" }, { tasks: [{ id: "a", title: "a", requirement: "r", writes: ["a.ts"], size: "small", ...extra }] });
    expect(direct.verification.runFullSuite).toBe(set ? true : undefined);
  });
  it("args.pieces and read-only workers get no guard line", async () => {
    const calls: Calls = [];
    await runReal({ pieces: [w("a", ["a"])] }, undefined, calls);
    await runReal({ request: "x" }, { ...suite, tasks: [{ id: "a", title: "a", requirement: "read", reads: ["a/"], size: "large" }] }, calls);
    for (const c of calls) expect(c.prompt).not.toContain("[JEV guard]");
  });
  it("independent heavy tasks still run in parallel, one builder each", async () => {
    const calls: Calls = [];
    const out = await runReal({ request: "x" }, { tasks: ["a", "b"].map(id => ({ id, title: id, requirement: `do ${id}`, writes: [`${id}/`], size: "large" })) }, calls);
    expect(out.plan.strategy).toBe("parallel");
    expect(calls.filter(c => c.opts.agentType === "jev-builder")).toHaveLength(2);
  });
  it("starts a builder on its default model whatever the words, and retries a capability failure once on opus", async () => {
    const calls: Calls = [];
    const plan = { tasks: [{ id: "a", title: "a", requirement: "fix the auth race condition in the payment migration", writes: ["a/"], size: "large", difficulty: "high", risk: "high" }] };
    const out: Req = await new AsyncFunction("args", "agent", "parallel", "log", src)({ request: "x" }, async (prompt: string, opts: Opts) => {
      calls.push({ prompt, opts });
      return opts.label === "plan" ? plan : calls.length === 2 ? { ok: false, summary: "tests still fail after the fix" } : okR("a");
    }, () => {}, () => {});
    expect(calls.map(c => c.opts.agentType)).toEqual(["jev-explorer", "jev-builder", "jev-builder"]);
    expect(calls[1]!.opts.model).toBeUndefined();
    expect(calls[2]!.opts.model).toBe("opus");
    expect(calls[2]!.opts.effort).toBe(calls[1]!.opts.effort);
    expect(out.results[0]).toMatchObject({ status: "ok", retried: true });
  });
  it("a retried worker gets the same request references again, with the failure", async () => {
    const calls: Calls = [];
    const plan = { requestEnd: 9, fileLines: 9, tasks: [{ id: "a", title: "a", refs: ["1-9"], writes: ["a/"], size: "large" }] };
    await new AsyncFunction("args", "agent", "parallel", "log", src)({ requestFile: "/t/r.md" }, async (prompt: string, opts: Opts) => {
      calls.push({ prompt, opts });
      return opts.label === "plan" ? plan : calls.length === 2 ? { ok: false, summary: "tests still fail" } : okR("a");
    }, () => {}, () => {});
    expect(calls).toHaveLength(3);
    for (const c of calls.slice(1)) expect(c.prompt).toContain("Your part: lines 1-9");
    expect(calls[2]!.prompt).toContain("A previous attempt failed: tests still fail");
  });
  it("a planner failure still falls back to one builder", async () => {
    const calls: Calls = [];
    const out = await runReal({ request: "x" }, null, calls);
    expect(calls.map(c => c.opts.agentType)).toEqual(["jev-explorer", "jev-builder"]);
    expect(out.plan.strategy).toBe("single");
  });
});

describe("jev-fanout requestFile mode", () => {
  const PATH = "/tmp/jev/req-1.md";
  it("tells the planner to read the file, asks for root and relative paths, and plans with a pointer text", async () => {
    const calls: Calls = [];
    const out: Req & { plan: { source: string } } = await runReq({ requestFile: PATH }, { calls });
    const p = calls[0]!.prompt;
    expect(p.startsWith(`The user's request is stored in the file ${PATH}. Read that whole file first`)).toBe(true);
    expect(p).toContain("only source of the request");
    expect(p).toContain("Return root");
    expect(p).toContain("repository-relative");
    expect(out.plan.source).toBe("requestFile");
    expect(JSON.stringify(out)).not.toContain("request stored in");
    expect(st(out.results)).toEqual({ a: "ok", b: "ok" });
  });
  it.each([["null", null], ["invalid", { tasks: [] }]])("a %s planner result falls back to a builder that reads the file", async (_n, plan) => {
    const calls: Calls = [];
    const out: Req & { plan: { source: string; planner: { ok: boolean } } } = await runReq({ requestFile: PATH }, { calls, plan });
    expect(out.plan).toMatchObject({ strategy: "single", source: "requestFile", planner: { ok: false } });
    const b = calls.at(-1)!;
    expect(b.opts.agentType).toBe("jev-builder");
    expect(b.prompt.startsWith(`Read ${PATH} first: it holds the full request. Carry it out.`)).toBe(true);
    expect(b.prompt).toContain("Edit only these files: .");
  });
});

describe("jev-fanout skills and MCP (real core)", () => {
  const PATH = "/tmp/jev/req-1.md";
  const tasks = (o: object) => ({ tasks: [{ id: "a", title: "a", requirement: "big", writes: ["a/"], size: "large", kind: "code", ...o }] });
  it("the one planner call names the catalog file and asks for per-task skills, mcp and kind", async () => {
    const calls: Calls = [];
    await runReal({ requestFile: PATH }, tasks({}), calls);
    expect(calls.map(c => c.opts.label)).toEqual(["plan", "a"]);
    expect(calls[0]!.prompt).toContain("/tmp/jev/req-1.catalog.json");
    expect(calls[0]!.prompt).toMatch(/kind[\s\S]*select nothing/);
    expect(calls[1]!.prompt).not.toContain("catalog.json");
    expect(calls[0]!.prompt).toMatch(/return tdd only when.*\(money\).*main purpose \(auth\).*\(user-request\).*checks permissions, adds a new table or saves records is not enough/);
    expect(calls[0]!.prompt).toMatch(/None is the normal answer.*external service or the user names the server.*without a reason it is dropped/);
    expect(calls[1]!.prompt).toContain("once after your edits are complete");
    expect(calls[1]!.prompt).not.toContain("test-driven");
  });
  it("returns a worker's assumptions in verification.assumptions and starts nothing for them", async () => {
    const calls: Calls = [];
    const out = await new AsyncFunction("args", "agent", "parallel", "log", src)({ requestFile: PATH }, async (prompt: string, opts: Opts) => {
      calls.push({ prompt, opts });
      return opts.label === "plan" ? tasks({}) : okR("a", { checks: [{ cmd: "t", pass: true, criterion: "a.1" }], decisions: "reused the csv helper", assumptions: ["Members do not see the button", " "] });
    }, () => {}, () => {});
    expect(out.verification).toEqual({ unverified: [], interfaces: [], assumptions: [{ task: "a", assumption: "Members do not see the button" }] });
    expect(calls).toHaveLength(2);
  });
  it("runs a piece with an MCP server on the definition that grants exactly that server and records it", async () => {
    const calls: Calls = [];
    const out = await runReal({ requestFile: PATH }, tasks({ skills: [{ key: catalogKey("x:helper"), reason: "why x" }], mcp: { key: catalogKey("mcp__pg"), reason: "why pg" } }), calls);
    expect(calls[1]!.opts.agentType).toBe("jev-builder-mcp__pg");
    expect(calls[1]!.prompt).toContain("extra: x:helper | mcp: mcp__pg");
    expect(out.plan.routing[0]).toMatchObject({ mcp: "mcp__pg", skills: { extra: ["x:helper"] }, reasons: { "x:helper": "why x", mcp__pg: "why pg" } });
    expect(out.results[0].mcpUnavailable).toBeUndefined();
  });
  it("without a selection the base definition runs", async () => {
    const calls: Calls = [];
    await runReal({ requestFile: PATH }, tasks({}), calls);
    expect(calls[1]!.opts.agentType).toBe("jev-builder");
  });
  it("falls back to jev-builder, and says so, when that definition is not loaded in the session", async () => {
    const calls: Calls = [];
    const out = await new AsyncFunction("args", "agent", "parallel", "log", src)({ requestFile: PATH }, async (prompt: string, opts: Opts) => {
      calls.push({ prompt, opts });
      if (opts.label === "plan") return tasks({ mcp: { key: catalogKey("mcp__pg"), reason: "why pg" } });
      if (opts.agentType !== "jev-builder") throw new Error(`agent type '${opts.agentType}' not found. Available agents: jev-builder`);
      return okR("a");
    }, () => {}, () => {});
    expect(calls.map(c => c.opts.agentType)).toEqual(["jev-explorer", "jev-builder-mcp__pg", "jev-builder"]);
    expect(calls[2]!.prompt).toContain("mcp__pg is not available");
    expect(out.results[0]).toMatchObject({ status: "ok", mcpUnavailable: "mcp__pg" });
  });
  it("request mode shows the planner the embedded snapshot, without lead-only skills, and never the worker", async () => {
    const calls: Calls = [];
    const withCatalog = src.replace("const JEV_CATALOG = {}", 'const JEV_CATALOG = {"skills":{"demo:one":"DEMO-DESC","superpowers:writing-plans":"LEAD-DESC"},"servers":{"mcp__pg":"PG-DESC"}}');
    await new AsyncFunction("args", "agent", "parallel", "log", withCatalog)({ request: "x" }, async (prompt: string, opts: Opts) => { calls.push({ prompt, opts }); return opts.label === "plan" ? tasks({ skills: [{ key: "demo:one", reason: "why" }] }) : okR("a"); }, () => {}, () => {});
    expect(calls[0]!.prompt).toMatch(/DEMO-DESC[\s\S]*PG-DESC/);
    expect(calls[0]!.prompt).not.toContain("LEAD-DESC");
    expect(calls[1]!.prompt).toContain("extra: demo:one");
    expect(calls[1]!.prompt).not.toMatch(/DEMO-DESC|PG-DESC|mcp__pg/);
  });
});

describe("jev-fanout source", () => {
  it("has no node:, process. or Date", () => {
    expect(src).not.toMatch(/node:|process\.|\bDate\b(?!\.now)/);
  });
});
