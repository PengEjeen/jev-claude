import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { CANDIDATE_SCHEMA, normalizeCandidates, planRequest, recoveryFor, type Candidate } from "../src/workflow-core.ts";

const norm = (raw: unknown) => {
  const r = normalizeCandidates(raw);
  if (!r.ok) throw new Error(r.error);
  return r;
};
const four = (size: Candidate["size"]) => ["alpha", "beta", "gamma", "delta"].map(n => ({ id: n, title: n, requirement: `Implement the ${n} module behaviour`, writes: [`src/${n}/`], size }));
const plan = (tasks: unknown, opts: Partial<Parameters<typeof planRequest>[1]> = {}) => planRequest(norm(tasks).tasks, { request: "r", ...opts });

describe("planRequest strategy", () => {
  it("runs four independent large tickets in parallel", () => {
    const p = plan(four("large"));
    expect(p.strategy).toBe("parallel");
    expect(p.pieces).toHaveLength(4);
    expect(p.pieces.every(x => x.dependsOn.length === 0)).toBe(true);
  });
  it("bundles four small tickets into one worker", () => {
    const p = plan(four("small"));
    expect(p.strategy).toBe("single");
    expect(p.pieces).toHaveLength(1);
    for (const n of ["alpha", "beta", "gamma", "delta"]) expect(p.pieces[0]!.prompt).toContain(`Implement the ${n} module behaviour`);
  });
  it("orders a reader after the writer of its file", () => {
    const p = plan([
      { id: "A", title: "A", requirement: "write types", writes: ["src/types.ts"], size: "medium" },
      { id: "B", title: "B", requirement: "use types", reads: ["src/types.ts"], writes: ["src/use.ts"], size: "medium" },
    ]);
    expect(p.strategy).toBe("dag");
    expect(p.pieces.find(x => x.id === "B")!.dependsOn).toEqual(["A"]);
  });
  it("orders two large tasks writing the same file", () => {
    const p = plan([
      { id: "A", title: "A", requirement: "first", writes: ["src/x.ts"], size: "large" },
      { id: "B", title: "B", requirement: "second", writes: ["src/x.ts"], size: "large" },
    ]);
    expect(p.strategy).toBe("dag");
    expect(p.pieces.find(x => x.id === "B")!.dependsOn).toEqual(["A"]);
    expect(p.notes.join()).toContain("same files");
  });
  it("falls back to single when a task names no files", () => {
    const p = plan([
      { id: "A", title: "A", requirement: "do a", writes: ["a/"], size: "large" },
      { id: "B", title: "B", requirement: "do b", size: "large" },
    ]);
    expect(p.strategy).toBe("single");
    expect(p.pieces).toHaveLength(1);
    expect(p.notes.join()).toContain("no file information");
  });
  it("delegates one sizeable unit and keeps read-only work read-only", () => {
    expect(plan([{ id: "A", title: "A", requirement: "build it", writes: ["a/"], size: "large" }]).strategy).toBe("delegate");
    const ro = plan([{ id: "R", title: "R", requirement: "look around", reads: ["src/"], size: "medium" }]).pieces[0]!;
    expect(ro.agentType).toBe("jev-explorer");
    expect(ro.readOnly).toBe(true);
    expect(ro.prompt).toContain("Report findings only; leave all files as they are.");
  });
  it("accepts a natural-language request without headings", () => {
    const p = plan({ tasks: [{ id: "x", title: "fix", requirement: "please fix the login button colour", writes: ["ui/"] }] }, { request: "please fix the login button colour" });
    expect(p.pieces[0]!.prompt).toContain("Edit only these files: ui");
  });
});

describe("normalizeCandidates", () => {
  it("breaks cycles, drops unknown deps, rejects unsafe paths, fixes ids", () => {
    const r = norm([
      { id: "a", title: "a", requirement: "x", dependsOn: ["b", "ghost"], writes: ["/etc/passwd", "../up", "a/./b", "."] },
      { id: "b", title: "b", requirement: "y", dependsOn: ["a"] },
      { id: "a", title: "dup", requirement: "z" },
      { id: "bad id!", title: "bad", requirement: "w" },
      { title: "nothing" },
    ]);
    expect(r.tasks.map(t => t.id)).toEqual(["a", "b", "t3", "t4"]);
    expect(r.tasks[0]!.writes).toEqual(["a/b", "."]);
    expect(r.tasks[0]!.dependsOn).toEqual(["b"]);
    expect(r.tasks[1]!.dependsOn).toEqual([]);
    expect(r.notes.join("\n")).toMatch(/unsafe writes path/);
    expect(r.notes.join("\n")).toMatch(/cycle/);
    expect(r.notes.join("\n")).toMatch(/unknown id/);
  });
  it("rejects an empty list", () => {
    expect(normalizeCandidates({ tasks: [] }).ok).toBe(false);
    expect(normalizeCandidates("nope").ok).toBe(false);
  });
  it("describes only Candidate fields", () => {
    expect(Object.keys((CANDIDATE_SCHEMA as any).properties.tasks.items.properties).sort()).toEqual(
      ["deliverable", "dependsOn", "difficulty", "done", "id", "reads", "requirement", "risk", "shared", "size", "title", "writes"],
    );
  });
});

describe("routing and catalog", () => {
  const hard = [{ id: "s", title: "s", requirement: "fix the race condition deadlock in the concurrent payment queue", writes: ["q/"], size: "medium" }];
  it("routes by task text and honours locks", () => {
    const p = plan(hard);
    expect(p.pieces[0]!.model).toBe("opus");
    const locked = plan(hard, { locks: { model: "sonnet", effort: "low" } });
    expect(locked.pieces[0]!.model).toBeUndefined();
    expect(locked.pieces[0]!.effort).toBeUndefined();
    expect(locked.routing[0]!.reason).toMatch(/fixed/);
  });
  it("adds a skill line only when the catalog scores", () => {
    const task = [{ id: "s", title: "s", requirement: "write the postgres migration for the invoices table", writes: ["db/"], size: "medium" }];
    const hit = plan(task, { catalog: { skills: { "postgres-patterns": "postgres migration and schema design" }, servers: { pg: "postgres database invoices queries" } } });
    expect(hit.pieces[0]!.prompt).toContain("Skill to use: postgres-patterns");
    expect(hit.pieces[0]!.prompt).toContain("MCP servers: pg");
    const miss = plan(task, { catalog: { skills: { "css-art": "paint gradients" }, servers: { cal: "calendar events" } } });
    expect(miss.pieces[0]!.prompt).not.toMatch(/Skill to use|MCP servers/);
  });
});

describe("recoveryFor", () => {
  it("retries a capability failure one tier up, once", () => {
    expect(recoveryFor({ text: "tests still fail: expected 1 but received 2", agentType: "jev-builder", attempts: 0 })).toMatchObject({ retry: true, model: "opus" });
    expect(recoveryFor({ text: "tests still fail", agentType: "jev-builder", attempts: 1 }).retry).toBe(false);
  });
  it("does not retry env or spec failures, and respects locks", () => {
    expect(recoveryFor({ text: "EACCES permission denied", agentType: "jev-builder", attempts: 0 })).toMatchObject({ retry: false, reason: expect.stringContaining("env") });
    expect(recoveryFor({ text: "requirement is ambiguous", agentType: "jev-builder", attempts: 0 }).retry).toBe(false);
    expect(recoveryFor({ text: "tests still fail", agentType: "jev-builder", attempts: 0, locks: { model: "haiku" } })).toMatchObject({ retry: true });
  });
});

describe("purity", () => {
  it("source has no Node import, process or Date use", () => {
    const src = readFileSync(new URL("../src/workflow-core.ts", import.meta.url), "utf8");
    expect(src).not.toMatch(/node:/);
    expect(src).not.toMatch(/process\./);
    expect(src).not.toMatch(/Date|Math\.random/);
  });
});
