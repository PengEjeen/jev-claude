import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { printedPrompt, registerPlan } from "../src/claude-plan.ts";
import { beginPlanTurn, readPlanState } from "../src/claude-plan-state.ts";
import { parsePlanMarker } from "../src/claude-plan-types.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-plan-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
process.env.CLAUDE_CONFIG_DIR = join(temp, "config");
const repo = join(temp, "repo");
mkdirSync(join(repo, "src"), { recursive: true });
writeFileSync(join(repo, "src", "a.ts"), "export {};\n");
writeFileSync(join(repo, "src", "b.ts"), "export {};\n");
writeFileSync(join(repo, "README.md"), "x\n");
execFileSync("git", ["init", "-q"], { cwd: repo });

const task = (id: string, extra: Record<string, unknown> = {}) =>
  ({ id, title: `Task ${id}`, requirement: `Implement part ${id} exactly.\nSecond line.`, files: [`src/${id}.ts`], ...extra });
const plan = (strategy: string, tasks: unknown[], reason = "because") => ({ strategy, reason, tasks });
let n = 0;
let sessionId = "";
const ctx = () => ({ sessionId, cwd: repo });
const ok = (input: unknown) => {
  const r = registerPlan(input, ctx());
  if (!r.ok) throw new Error(r.errors.join("; "));
  return r.result;
};
beforeEach(() => {
  sessionId = `s${++n}`;
  delete process.env.CLAUDE_CODE_SUBAGENT_MODEL_FORCE;
  delete process.env.CLAUDE_CODE_EFFORT_LEVEL;
});

describe("registerPlan validation", () => {
  it("lists every problem together", () => {
    const r = registerPlan({ strategy: "swarm", reason: "", tasks: [{ id: "bad id" }, task("x", { files: ["../x", "/abs"] })] }, ctx());
    expect(r.ok).toBe(false);
    if (r.ok) return;
    const all = r.errors.join("\n");
    for (const part of ["strategy", "reason", "bad id", "..", "absolute"]) expect(all).toContain(part);
  });

  it("checks counts, unique ids, dependsOn, writers' files and missing dirs", () => {
    const errs = (p: unknown) => { const r = registerPlan(p, ctx()); return r.ok ? [] : r.errors.join("\n"); };
    expect(errs(plan("parallel", [task("a")]))).toContain("2");
    expect(errs(plan("delegate", []))).toContain("1");
    expect(errs(plan("direct", [task("a")]))).toContain("direct");
    expect(errs(plan("parallel", [task("a"), task("a")]))).toContain("duplicate");
    expect(errs(plan("parallel", [task("a", { dependsOn: ["zz"] }), task("b")]))).toContain("zz");
    expect(errs(plan("parallel", [task("a", { files: [] }), task("b")]))).toContain("files");
    expect(errs(plan("parallel", [task("a", { files: ["nodir/new.ts"] }), task("b")]))).toContain("nodir");
  });

  it("rejects a dependency cycle", () => {
    const r = registerPlan(plan("pipeline", [task("a", { dependsOn: ["b"] }), task("b", { dependsOn: ["a"] })]), ctx());
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.errors.join()).toContain("cycle");
  });

  it("accepts a new file under an existing directory with a warning", () => {
    const r = ok(plan("delegate", [task("new", { files: ["src/new.ts"] })]));
    expect(r.warnings.join()).toContain("src/new.ts");
  });

  it("answers an error without a session", () => {
    const r = registerPlan(plan("direct", []), { cwd: repo });
    expect(r.ok).toBe(false);
  });
});

describe("registerPlan automatic fixes", () => {
  it("orders overlapping writers by position and says so", () => {
    const r = ok(plan("parallel", [task("a", { files: ["src"] }), task("b", { files: ["src/b.ts"] }), task("a2", { files: ["README.md"] })]));
    const b = r.tasks.find(t => t.id === "b")!;
    expect(b.serializedBy).toEqual(["a"]);
    expect(b.dependsOn).toContain("a");
    expect(r.warnings.join()).toContain("serial");
    expect(r.effective).toBe("parallel");
    expect(r.waves).toEqual([["a", "a2"], ["b"]]);
  });

  it("turns a single-chain parallel into pipeline and an edgeless pipeline into parallel", () => {
    const chain = ok(plan("parallel", [task("a"), task("b", { dependsOn: ["a"] })], "lead reason"));
    expect(chain.effective).toBe("pipeline");
    expect(chain.strategy).toBe("parallel");
    expect(chain.reason).toBe("lead reason");
    expect(chain.warnings.join()).toContain("pipeline");
    const flat = ok(plan("pipeline", [task("a"), task("b")]));
    expect(flat.effective).toBe("parallel");
    expect(readPlanState(sessionId)?.plan?.strategy).toBe("parallel");
  });
});

describe("registerPlan review fixes", () => {
  it("rejects a worker behind a lead task that needs a worker, accepts a lead task without worker deps", () => {
    const r = registerPlan(plan("pipeline", [task("w1"), task("L", { owner: "lead", dependsOn: ["w1"] }), task("w2", { dependsOn: ["L"] })]), ctx());
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.errors.join()).toContain("worker w2 depends on lead task L, which needs worker w1");
    expect(ok(plan("parallel", [task("L", { owner: "lead" }), task("w1", { dependsOn: ["L"] }), task("w2")])).effective).toBe("parallel");
  });

  it("normalises '.', './', 'a/./b', repeated and trailing slashes for overlap", () => {
    for (const f of [".", "./", "src/./a.ts", "src//a.ts", "src/a.ts/"]) {
      const r = ok(plan("parallel", [task("a", { files: ["src/a.ts"] }), task("b", { files: [f] })]));
      expect(r.tasks.find(t => t.id === "b")!.serializedBy, f).toEqual(["a"]);
    }
  });

  it("warns, not orders, when a lead writer and a worker writer share a path", () => {
    const r = ok(plan("parallel", [task("a"), task("b", { files: ["README.md"] }), task("L", { owner: "lead", files: ["src"] })]));
    expect(r.warnings.join()).toContain("lead task L and worker a both write src");
    expect(r.tasks.find(t => t.id === "a")!.serializedBy).toBeUndefined();
  });

  it("adds the first skill and the MCP servers to the printed prompt, only when present", () => {
    const r = ok(plan("parallel", [task("a"), task("b")]));
    const p = r.agents[0]!.tool_input.prompt;
    expect(p).not.toContain("Skill to use");
    expect(p).not.toContain("MCP servers");
    const t = { ...r.tasks[0]!, skills: ["s1", "s2"], mcp: ["m1", "m2"] };
    // via the real prompt builder: re-register is not needed, the builder is exercised through the exported helper
    expect(printedPrompt("P", t)).toMatch(/Skill to use: s1\nMCP servers: m1, m2\nEdit only/);
    expect(printedPrompt("P", t)).not.toContain("s2");
  });
});

describe("registerPlan routing and output", () => {
  it("defaults readOnly tasks to jev-explorer, keeps explicit agents, builder otherwise", () => {
    const r = ok(plan("parallel", [task("a", { readOnly: true, files: [] }), task("b", { readOnly: true, files: [], agent: "jev-architect" }), task("c", { files: ["src/a.ts"] })]));
    const agent = (id: string) => r.tasks.find(t => t.id === id)!.agent;
    expect([agent("a"), agent("b"), agent("c")]).toEqual(["jev-explorer", "jev-architect", "jev-builder"]);
  });

  it("emits alias and effort from the router and keeps explicit and locked values", () => {
    const hard = { requirement: "Fix the race condition and deadlock in the auth token refresh." };
    const r = ok(plan("parallel", [task("a", hard), task("b", { ...hard, model: "claude-haiku-5-5", effort: "low" }), task("c", { requirement: "Rename a variable (typo)." })]));
    const t = (id: string) => r.tasks.find(x => x.id === id)!;
    expect(t("a").model).toBeUndefined();
    expect(t("a").effort).toBeUndefined();
    expect(t("b")).toMatchObject({ model: "haiku", effort: "low" });
    expect(t("c").effort).toBe("low");
    const research = task("a", { requirement: "Compare auth and migration options? Which? Why? How?", readOnly: true, files: [], agent: "jev-researcher" });
    expect(ok(plan("delegate", [research])).tasks[0]!.model).toBe("opus");
    process.env.CLAUDE_CODE_SUBAGENT_MODEL_FORCE = "1";
    sessionId = "locked";
    expect(ok(plan("delegate", [research])).tasks[0]!.model).toBeUndefined();
  });

  it("puts the marker first and the requirement verbatim, with done and file scope", () => {
    const r = ok(plan("parallel", [task("a", { done: "tests pass" }), task("b", { readOnly: true, files: [] })]));
    const call = r.agents.find(x => x.taskId === "a")!.tool_input;
    const lines = call.prompt.split("\n");
    expect(parsePlanMarker(lines[0])).toEqual({ planId: r.planId, taskId: "a" });
    expect(call.prompt).toContain("Implement part a exactly.\nSecond line.");
    expect(call.prompt).toContain("Done when: tests pass");
    expect(call.prompt).toContain("Edit only these files: src/a.ts");
    expect(r.agents.find(x => x.taskId === "b")!.tool_input.prompt).toContain("Report findings only; leave all files as they are.");
    expect(call.subagent_type).toBe("jev-builder");
    expect(call.description).toBe("Task a");
  });

  it("keeps lead tasks out of the workers and drops edges to them", () => {
    const r = ok(plan("parallel", [task("api", { owner: "lead" }), task("a", { dependsOn: ["api"] }), task("b")]));
    expect(r.lead).toEqual(["api"]);
    expect(r.agents.map(x => x.taskId).sort()).toEqual(["a", "b"]);
    expect(r.workflow!.args.pieces.find(p => p.id === "a")!.dependsOn).toEqual([]);
    expect(r.warnings.join()).toContain("lead does api first");
  });

  it("direct has no calls", () => {
    const r = ok(plan("direct", [], "small coupled change"));
    expect(r).toMatchObject({ strategy: "direct", effective: "direct", workflow: null, agents: [], waves: [] });
    expect(readPlanState(sessionId)?.plan?.reason).toBe("small coupled change");
  });

  it("workflow pieces carry exactly the documented fields", () => {
    const r = ok(plan("pipeline", [task("a"), task("b", { dependsOn: ["a"] })]));
    expect(r.workflow!.name).toBe("jev-fanout");
    expect(r.workflow!.args.planId).toBe(r.planId);
    expect(r.workflow!.args.mode).toBe("pipeline");
    for (const p of r.workflow!.args.pieces) expect(Object.keys(p).sort()).toEqual(["agentType", "dependsOn", "files", "id", "prompt", "readOnly", "title"].concat(p.model ? ["model"] : [], p.effort ? ["effort"] : []).sort());
    expect(r.workflow!.args.pieces[1]!.dependsOn).toEqual(["a"]);
  });
});

describe("session resolution and the command", () => {
  it("the end-to-end command registers, shows and fails as JSON", () => {
    const env = { ...process.env, CLAUDE_CONFIG_DIR: join(temp, "e2e"), CLAUDE_SESSION_ID: "", CLAUDE_CODE_SESSION_ID: "" };
    const bin = join(__dirname, "..", "bin", "jev-plan");
    const run = (args: string[], input: string) => {
      try { return { code: 0, out: execFileSync(bin, args, { cwd: repo, env, input, encoding: "utf8" }) }; }
      catch (e) { const x = e as { status: number; stdout: string }; return { code: x.status, out: x.stdout }; }
    };
    const body = JSON.stringify(plan("parallel", [task("a"), task("b")]));
    const none = run(["register"], body);
    expect(none.code).toBe(1);
    expect(JSON.parse(none.out).error).toBeTruthy();
    // latest session of this checkout, set by the prompt hook
    process.env.CLAUDE_CONFIG_DIR = env.CLAUDE_CONFIG_DIR;
    beginPlanTurn("hooked", repo, true);
    const reg = run(["register"], body);
    expect(reg.code).toBe(0);
    const out = JSON.parse(reg.out);
    expect(out.workflow.args.pieces).toHaveLength(2);
    expect(readPlanState("hooked")?.plan?.id).toBe(out.planId);
    expect(JSON.parse(run(["show", "--session", "hooked"], "").out).id).toBe(out.planId);
    const bad = run(["register", "--session", "hooked"], "{not json");
    expect(bad.code).toBe(1);
    expect(JSON.parse(bad.out).errors.length).toBeGreaterThan(0);
    process.env.CLAUDE_CONFIG_DIR = join(temp, "config");
  });

  it("direct, --file (deleted when .jev-plan*) and CLAUDE_CODE_SESSION_ID work", () => {
    const env = { ...process.env, CLAUDE_CONFIG_DIR: join(temp, "e2e2"), CLAUDE_SESSION_ID: "", CLAUDE_CODE_SESSION_ID: "viaenv" };
    const bin = join(__dirname, "..", "bin", "jev-plan");
    const run = (args: string[]) => {
      try { return { code: 0, out: execFileSync(bin, args, { cwd: repo, env, input: "", encoding: "utf8" }) }; }
      catch (e) { const x = e as { status: number; stdout: string }; return { code: x.status, out: x.stdout }; }
    };
    expect(run(["direct"]).code).toBe(1);
    const d = run(["direct", "small", "coupled", "edit"]);
    expect(d.code).toBe(0);
    expect(JSON.parse(d.out)).toMatchObject({ strategy: "direct", reason: "small coupled edit" });
    process.env.CLAUDE_CONFIG_DIR = env.CLAUDE_CONFIG_DIR;
    expect(readPlanState("viaenv")?.plan?.reason).toBe("small coupled edit");
    const body = JSON.stringify(plan("parallel", [task("a"), task("b")]));
    writeFileSync(join(repo, ".jev-plan.json"), body);
    writeFileSync(join(repo, "keep.json"), body);
    expect(run(["register", "--file", ".jev-plan.json"]).code).toBe(0);
    expect(existsSync(join(repo, ".jev-plan.json"))).toBe(false);
    expect(run(["register", "--file", "keep.json"]).code).toBe(0);
    expect(existsSync(join(repo, "keep.json"))).toBe(true);
    expect(run(["register", "--file", "nope.json"]).code).toBe(1);
    process.env.CLAUDE_CONFIG_DIR = join(temp, "config");
  });
});
