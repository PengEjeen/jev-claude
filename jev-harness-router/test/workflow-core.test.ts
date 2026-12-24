import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { CANDIDATE_SCHEMA, normalizeCandidates, planRequest, recoveryFor, summarizeVerification, type Candidate } from "../src/workflow-core.ts";

const norm = (raw: unknown) => {
  const r = normalizeCandidates(raw);
  if (!r.ok) throw new Error(r.error.join("; "));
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
    expect(p.strategy).toBe("direct");
    expect(p.pieces).toEqual([]);
    for (const n of ["alpha", "beta", "gamma", "delta"]) expect(p.handoff!.text).toContain(`Implement the ${n} module behaviour`);
  });
  it("gives each worker the shared findings and the findings of its own task, the shared ones cut at a line end", () => {
    const own = plan([
      { id: "A", title: "A", requirement: "write types", writes: ["src/types.ts"], size: "large", findings: "types live in src/types.ts, FACT-A" },
      { id: "B", title: "B", requirement: "unrelated", writes: ["src/c/"], size: "large", findings: "c module uses zod, FACT-B" },
    ], { findings: "SHARED-FACT" });
    expect(own.pieces.find(x => x.id === "A")!.prompt).toContain("FACT-A");
    expect(own.pieces.find(x => x.id === "A")!.prompt).not.toContain("FACT-B");
    expect(own.pieces.find(x => x.id === "A")!.prompt).toContain("SHARED-FACT");
    const shared = plan([
      { id: "A", title: "A", requirement: "write types", writes: ["src/types.ts"], size: "large" },
      { id: "B", title: "B", requirement: "unrelated", writes: ["src/c/"], size: "large" },
    ], { findings: `${"line of facts\n".repeat(200)}LAST-LINE` });
    const pr = shared.pieces[0]!.prompt;
    expect(pr).toContain("line of facts");
    expect(pr).toContain("[cut:");
    expect(pr).not.toContain("LAST-LINE");
    expect(pr.endsWith("\n")).toBe(false);
  });
  it("lists the files to read and what the planner did not verify, and tells the worker to use the findings first", () => {
    const p = plan([
      { id: "A", title: "A", requirement: "write types", writes: ["src/types.ts"], reads: ["src/base.ts", "src/types.ts"], size: "large", findings: "Registry is class Registry in src/base.ts", unverified: "whether the cache is shared" },
      { id: "B", title: "B", requirement: "unrelated", writes: ["src/c/"], size: "large" },
    ]);
    const a = p.pieces.find(x => x.id === "A")!.prompt;
    expect(a).toContain("use them first and do not explore the repository again");
    expect(a).toContain("Files to read (not edit): src/base.ts");
    expect(a).not.toContain("Files to read (not edit): src/base.ts, src/types.ts");
    expect(a).toContain("Not verified by the planner (check before relying on it):\nwhether the cache is shared");
    expect(p.pieces.find(x => x.id === "B")!.prompt).not.toContain("Planner findings");
  });
  it("keeps findings of merged feature tasks together", () => {
    const p = plan([
      { id: "A1", title: "A1", requirement: "backend", writes: ["a/api.py"], size: "large", feature: "fa", findings: "FACT-API" },
      { id: "A2", title: "A2", requirement: "frontend", writes: ["a/ui.tsx"], size: "large", feature: "fa", findings: "FACT-UI" },
      { id: "B", title: "B", requirement: "unrelated", writes: ["b/"], size: "large" },
    ]);
    const prompt = p.pieces.find(x => x.title.includes("A1"))!.prompt;
    expect(prompt).toContain("FACT-API");
    expect(prompt).toContain("FACT-UI");
  });
  it("orders a reader after the writer of its file", () => {
    const p = plan([
      { id: "A", title: "A", requirement: "write types", writes: ["src/types.ts"], size: "large" },
      { id: "B", title: "B", requirement: "use types", reads: ["src/types.ts"], writes: ["src/use.ts"], size: "large" },
      { id: "C", title: "C", requirement: "unrelated", writes: ["src/c/"], size: "large" },
    ]);
    expect(p.strategy).toBe("dag");
    expect(p.pieces.find(x => x.id === "B")!.dependsOn).toEqual(["A"]);
  });
  it("orders two large tasks writing the same file", () => {
    const p = plan([
      { id: "A", title: "A", requirement: "first", writes: ["src/x.ts"], size: "large" },
      { id: "B", title: "B", requirement: "second", writes: ["src/x.ts"], size: "large" },
      { id: "C", title: "C", requirement: "unrelated", writes: ["src/c/"], size: "large" },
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
    expect(p.strategy).toBe("delegate"); // was "single": the lone bundle is heavy (16), so one worker
    expect(p.pieces).toHaveLength(1);
    expect(p.notes.join()).toContain("no file information");
  });
  it("delegates one sizeable unit and keeps read-only work read-only", () => {
    expect(plan([{ id: "A", title: "A", requirement: "build it", writes: ["a/"], size: "large" }]).strategy).toBe("delegate");
    const ro = plan([{ id: "R", title: "R", requirement: "look around", reads: ["src/"], size: "large" }]).pieces[0]!;
    expect(ro.agentType).toBe("jev-explorer");
    expect(ro.readOnly).toBe(true);
    expect(ro.prompt).toContain("Report findings only; leave all files as they are.");
  });
  it("accepts a natural-language request without headings", () => {
    const p = plan({ tasks: [{ id: "x", title: "fix", requirement: "please fix the login button colour", writes: ["ui/"], size: "large" }] }, { request: "please fix the login button colour" });
    expect(p.pieces[0]!.prompt).toContain("Edit only these files: ui");
  });
});

describe("planRequest finish-time decision", () => {
  const t = (id: string, size: Candidate["size"], extra: object = {}) => ({ id, title: id, requirement: `do ${id}`, writes: [`src/${id}/`], size, ...extra });
  it("padding a requirement does not change weight or strategy", () => {
    const mk = (pad: string) => ["a", "b", "c"].map(id => ({ id, title: id, requirement: `do ${id}${pad}`, writes: [`src/${id}/`] }));
    for (const pad of [" ".repeat(3000), " filler".repeat(430)]) {
      const base = plan(mk("")), padded = plan(mk(pad));
      expect(padded.bundles.map(b => b.weight)).toEqual(base.bundles.map(b => b.weight));
      expect([padded.strategy, padded.reason]).toEqual([base.strategy, base.reason]);
    }
    expect(plan([{ id: "a", title: "a", requirement: "x ".repeat(2000), writes: ["a/"] }]).bundles[0]!.weight).toBe(1);
  });
  it("derives a missing size from writes, dependencies, difficulty and risk only", () => {
    const w = (extra: object) => plan([{ id: "a", title: "a", requirement: "r", ...extra }]).bundles[0]!.weight;
    expect(w({ writes: ["a/"] })).toBe(1);
    expect(w({ writes: ["a/"], difficulty: "high" })).toBe(3);
    expect(w({ writes: ["a/"], difficulty: "high", risk: "high" })).toBe(8);
    expect(w({ writes: ["1", "2", "3", "4", "5", "6"] })).toBe(8);
    expect(w({ writes: ["a/", "b/", "c/"] })).toBe(3);
  });
  it("counts the whole chain as the critical path of a dag", () => {
    const p = plan([t("A", "large"), t("B", "large", { dependsOn: ["A"] }), t("C", "large")]);
    expect(p.strategy).toBe("dag");
    expect(p.reason).toContain("total 24, critical path 16, 3 workers, 1 couplings: parallel finish 21 vs single 24");
  });
  it("a pure chain gains nothing from workers and collapses to one", () => {
    const p = plan([t("A", "medium"), t("B", "medium", { dependsOn: ["A"] })]);
    expect(p.strategy).toBe("direct");
    expect(p.pieces).toEqual([]);
    expect(p.reason).toContain("critical path 6");
  });
  it("shared files add integration cost: light bundles merge, heavy ones stay parallel", () => {
    const light = plan([t("A", "medium", { shared: ["src/types.ts"] }), t("B", "medium", { shared: ["src/types.ts"] })]);
    expect(light.strategy).toBe("direct");
    expect(light.reason).toContain("1 couplings");
    const heavy = plan([t("A", "large", { shared: ["src/types.ts"] }), t("B", "large", { shared: ["src/types.ts"] })]);
    expect(heavy.strategy).toBe("parallel");
    expect(heavy.reason).toContain("1 couplings: parallel finish 11 vs single 16");
  });
  it("a contract one bundle consumes from another counts as a coupling", () => {
    const p = plan([t("A", "large", { contract: "POST /x" }), t("B", "large", { dependsOn: ["A"] }), t("C", "large")]);
    expect(p.reason).toContain("2 couplings");
  });
  it("one heavy and several tiny bundles collapse", () => {
    const p = plan([t("A", "large"), t("b", "small"), t("c", "small")]);
    expect(p.pieces).toHaveLength(1);
    expect(["direct", "delegate"]).toContain(p.strategy);
  });
  it("a merged bundle keeps the highest difficulty and risk of its members", () => {
    const p = plan([t("A", "large", { difficulty: "high", shared: ["s"] }), t("B", "medium", { risk: "medium", shared: ["s"] })]);
    expect(p.pieces).toHaveLength(1);
    expect(p.bundles[0]).toMatchObject({ difficulty: "high", risk: "medium" });
    expect(p.pieces[0]!.effort).toBe("high");
  });
});

describe("planRequest direct handoff", () => {
  const small = (pad = "") => [{ id: "a", title: "Add flag", requirement: `Add the --dry flag to cli.ts${pad}`, writes: ["src/cli.ts"], contract: "flag --dry:boolean", size: "small" }];
  it("a small coupled request is direct: no pieces, handoff with verbatim requirement, contract, findings", () => {
    const p = plan(small(), { shared: "SHARED RULE", findings: "cli.ts parses argv in main()" });
    expect(p.strategy).toBe("direct");
    expect(p.pieces).toEqual([]);
    expect(p.routing).toEqual([]);
    expect(p.reason).toContain("is small or coupled: the lead does it itself, no worker adds value");
    expect(p.handoff!.tasks).toEqual([{ id: "a", title: "Add flag", requirement: "Add the --dry flag to cli.ts", files: ["src/cli.ts"], contract: "flag --dry:boolean" }]);
    const t = p.handoff!.text;
    for (const x of ["SHARED RULE", "Add the --dry flag to cli.ts", "flag --dry:boolean", "cli.ts parses argv in main()", "src/cli.ts"]) expect(t).toContain(x);
    expect(t).not.toContain("```");
    expect(t).not.toContain("complete original request");
  });
  it("lists tasks in dependency order with reads and writes as files", () => {
    const p = plan([
      { id: "B", title: "B", requirement: "use A", dependsOn: ["A"], reads: ["src/a.ts"], writes: ["src/b.ts"], size: "small" },
      { id: "A", title: "A", requirement: "make A", writes: ["src/a.ts"], size: "small" },
    ]);
    expect(p.strategy).toBe("direct");
    expect(p.handoff!.tasks.map(x => x.id)).toEqual(["A", "B"]);
    expect(p.handoff!.tasks[1]!.files).toEqual(["src/a.ts", "src/b.ts"]);
  });
  it("padding the requirement changes neither strategy nor handoff content", () => {
    const base = plan(small(), { findings: "F" }), padded = plan(small(" ".repeat(3000)), { findings: "F" });
    expect(padded.strategy).toBe(base.strategy);
    expect(padded.handoff!.tasks.map(x => x.files)).toEqual(base.handoff!.tasks.map(x => x.files));
    expect(padded.handoff!.text.replace(/ +/g, " ")).toBe(base.handoff!.text.replace(/ +/g, " "));
  });
  it("requestFile mode adds the pointer sentence", () => {
    expect(plan(small(), { requestFile: "/t/r.md" }).handoff!.text).toContain("The complete original request is in /t/r.md; read it whenever a name, path or shape is unclear");
  });
  it("a lone heavy bundle stays delegate with one builder and no handoff", () => {
    const p = plan([{ id: "A", title: "A", requirement: "big", writes: ["a/"], size: "large" }]);
    expect(p.strategy).toBe("delegate");
    expect(p.pieces).toHaveLength(1);
    expect(p.handoff).toBeUndefined();
  });
  it("the schema and normalizer carry an optional findings string", () => {
    expect(CANDIDATE_SCHEMA.properties.findings).toMatchObject({ type: "string" });
    expect(CANDIDATE_SCHEMA.required).toEqual(["tasks"]);
    expect(norm({ findings: " where things live ", tasks: [{ id: "a", title: "a", requirement: "r" }] }).findings).toBe("where things live");
  });
});

describe("normalizeCandidates", () => {
  it("rejects unsafe paths, fixes ids, keeps valid deps", () => {
    const r = norm([
      { id: "a", title: "a", requirement: "x", dependsOn: ["b"], writes: ["/etc/passwd", "../up", "a/./b", "."] },
      { id: "b", title: "b", requirement: "y" },
      { id: "bad id!", title: "bad", requirement: "w" },
      { title: "nothing" },
    ]);
    expect(r.tasks.map(t => t.id)).toEqual(["a", "b", "t3"]);
    expect(r.tasks[0]!.writes).toEqual(["a/b", "."]);
    expect(r.tasks[0]!.dependsOn).toEqual(["b"]);
    expect(r.notes.join("\n")).toMatch(/unsafe writes path/);
  });
  const fails = (raw: unknown) => {
    const r = normalizeCandidates(raw);
    if (r.ok) throw new Error("expected failure");
    return r.error.join("\n");
  };
  it("repairs a prose dependsOn to the exact id and keeps the edge", () => {
    const base = [{ id: "A-be", title: "Backend of A", requirement: "x" }, { id: "B", title: "B", requirement: "y" }];
    const dep = (d: string) => norm([...base, { id: "C", title: "C", requirement: "z", dependsOn: [d] }]);
    const r = dep("A-be contract only (POST /api/a)");
    expect(r.tasks[2]!.dependsOn).toEqual(["A-be"]);
    expect(r.notes.join()).toContain("A-be");
    expect(dep("a-BE").tasks[2]!.dependsOn).toEqual(["A-be"]);
    expect(dep("needs the output of B first").tasks[2]!.dependsOn).toEqual(["B"]);
    expect(dep("Backend of A").tasks[2]!.dependsOn).toEqual(["A-be"]);
  });
  it("lists unresolved, ambiguous, self and cyclic dependencies and duplicate ids as errors", () => {
    const t = (id: string, dependsOn: string[]) => ({ id, title: id, requirement: "r", dependsOn });
    expect(fails([t("a", ["ghost thing"])])).toMatch(/a: dependsOn "ghost thing"/);
    expect(fails([t("a", []), t("b", []), t("c", ["both of them: a, b"])])).toMatch(/c: dependsOn/);
    expect(fails([t("a", ["a"])])).toMatch(/a: .*itself/);
    const cyc = fails([t("a", ["b"]), t("b", ["c"]), t("c", ["a"]), t("d", ["nope"])]);
    expect(cyc).toMatch(/cycle/);
    expect(cyc).toMatch(/d: dependsOn "nope"/);
    expect(fails([t("a", []), t("a", [])])).toMatch(/duplicate task id "a"/);
  });
  it("rejects an empty list", () => {
    expect(normalizeCandidates({ tasks: [] }).ok).toBe(false);
    expect(normalizeCandidates("nope").ok).toBe(false);
  });
  it("describes only Candidate fields", () => {
    expect(Object.keys((CANDIDATE_SCHEMA as any).properties.tasks.items.properties).sort()).toEqual(
      ["contract", "deliverable", "dependsOn", "difficulty", "done", "feature", "findings", "id", "reads", "requirement", "risk", "shared", "size", "title", "unverified", "writes"],
    );
  });
});

describe("feature bundles and worker prompt", () => {
  const ft = (feature: string, layer: "be" | "fe", extra: object = {}) => ({
    id: `${feature}-${layer}`, title: `${feature} ${layer}`, feature, size: "medium",
    requirement: `REQ ${feature} ${layer}`, writes: [`${layer}/${feature}/`], contract: `POST /api/${feature} {name}`, ...extra,
  });
  const tickets = ["A", "B", "C", "D"].flatMap(f => [ft(f, "be"), ft(f, "fe", { dependsOn: [`${f}-be`] })]);
  it("merges the tasks of one feature into one bundle; four features run parallel", () => {
    const p = plan(tickets);
    expect(p.strategy).toBe("parallel");
    expect(p.pieces).toHaveLength(4);
    expect(p.bundles[0]).toMatchObject({ taskIds: ["A-be", "A-fe"], weight: 6 });
    expect(p.pieces[0]!.files.sort()).toEqual(["be/A", "fe/A"]);
    expect(p.pieces[0]!.prompt).toContain("REQ A be");
    expect(p.pieces[0]!.prompt).toContain("REQ A fe");
    expect(p.pieces[0]!.prompt.match(/POST \/api\/A/g)).toHaveLength(1);
  });
  it("keeps edges between features and tasks without a feature as before", () => {
    const p = plan([ft("A", "be", { size: "large" }), ft("B", "be", { dependsOn: ["A-be"], size: "large" }), { id: "x", title: "x", requirement: "solo", writes: ["x/"], size: "large" }]);
    expect(p.pieces.find(x => x.title.includes("B be"))!.dependsOn).toEqual([p.pieces.find(x => x.title.includes("A be"))!.id]);
    expect(p.pieces.find(x => x.id === "x")).toBeTruthy();
  });
  it("orders shared, requirement, contract, done and the requestFile sentence", () => {
    const p = plan([ft("A", "be", { done: "tests pass", size: "large" })], { shared: "SHARED RULE", requestFile: "/t/r.md" }).pieces[0]!.prompt;
    const at = ["SHARED RULE", "Your part of the request (verbatim):\nREQ A be", "Contract (exact, do not rename anything):\nPOST /api/A {name}", "Done when: tests pass", "Edit only these files", "The complete original request is in /t/r.md; read it whenever a name, path or shape here is unclear instead of guessing."].map(x => p.indexOf(x));
    expect(at.every(i => i >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    const bare = plan([{ id: "q", title: "q", requirement: "REQ Q", writes: ["q/"], size: "large" }]).pieces[0]!.prompt;
    expect(bare).not.toMatch(/Contract|complete original/);
  });
  it("returns shared from normalizeCandidates", () => {
    expect(norm({ shared: " use camelCase ", tasks: [{ id: "a", title: "a", requirement: "r" }] }).shared).toBe("use camelCase");
  });
  it("keeps feature and contract on normalized tasks", () => {
    expect(norm([{ id: "a", title: "a", requirement: "r", feature: "F", contract: "C" }]).tasks[0]).toMatchObject({ feature: "F", contract: "C" });
  });
});

describe("routing and catalog", () => {
  const hard = [{ id: "s", title: "s", requirement: "fix the race condition deadlock in the concurrent payment queue", writes: ["q/"], size: "large" }];
  it("routes by task text and honours locks", () => {
    const p = plan(hard);
    expect(p.pieces[0]!.model).toBe("opus");
    const locked = plan(hard, { locks: { model: "sonnet", effort: "low" } });
    expect(locked.pieces[0]!.model).toBeUndefined();
    expect(locked.pieces[0]!.effort).toBeUndefined();
    expect(locked.routing[0]!.reason).toMatch(/fixed/);
  });
  it("adds a skill line only when the catalog scores", () => {
    const task = [{ id: "s", title: "s", requirement: "write the postgres migration for the invoices table", writes: ["db/"], size: "large" }];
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

describe("normalizeCandidates root", () => {
  const abs = (root?: string) => ({ ...(root && { root }), tasks: [
    { id: "a", title: "a", requirement: "do a", writes: ["/repo/src/a/"], size: "large" },
    { id: "b", title: "b", requirement: "do b", reads: ["/repo"], writes: ["/repo/src/b/x.ts"], size: "large" },
  ] });
  it("strips the root from absolute paths with one note, and plans normally", () => {
    const r = norm(abs("/repo/"));
    expect(r.tasks[0]!.writes).toEqual(["src/a"]);
    expect(r.tasks[1]!.reads).toEqual(["."]);
    expect(r.notes.filter(n => n.includes("absolute"))).toHaveLength(1);
    expect(planRequest(norm({ root: "/repo", tasks: [abs("/repo").tasks[0], { ...abs("/repo").tasks[1], reads: undefined }] }).tasks, { request: "(request stored in /t/r.md)" }).strategy).toBe("parallel");
  });
  it("still rejects absolute paths without a root, outside it, or with ..", () => {
    expect(norm(abs()).tasks[0]!.writes).toBeUndefined();
    expect(norm(abs("/other")).notes.join()).toContain("unsafe");
    expect(norm({ root: "/repo", tasks: [{ id: "a", title: "a", requirement: "r", writes: ["/repo/../etc/x"] }] }).notes.join()).toContain("unsafe");
  });
  it("schema allows an optional string root", () => {
    expect(CANDIDATE_SCHEMA.properties.root).toEqual({ type: "string" });
    expect(CANDIDATE_SCHEMA.properties.shared).toEqual({ type: "string" });
    expect(CANDIDATE_SCHEMA.required).toEqual(["tasks"]);
  });
  it("short or pointer request text still plans with skill/MCP from the requirement texts", () => {
    const p = planRequest(norm([{ id: "a", title: "a", requirement: "build deploy pipeline automation", writes: ["ci/"], size: "large" }]).tasks,
      { request: "(request stored in /t/r.md)", catalog: { skills: { "deploy-pipeline": "deploy pipeline automation" } } });
    expect(p.pieces[0]!.prompt).toContain("Skill to use: deploy-pipeline");
  });
});

describe("done criteria ids and verification summary", () => {
  const t = (id: string, o: Partial<Candidate> = {}): Candidate => ({ id, title: id, requirement: `req ${id}`, writes: [`${id}.ts`], size: "large", ...o });
  const piece = (id: string, texts: string[], dependsOn: string[] = []) => ({ id, title: id, prompt: "", agentType: "jev-builder" as const, readOnly: false, files: [], dependsOn, criteria: texts.map((text, k) => ({ id: `${id}.${k + 1}`, text })) });
  const ps = [piece("a", ["x works", "y works"]), piece("b", ["z works"], ["a"])];
  const ok = (id: string, checks: object[], extra = {}) => ({ id, status: "ok", checks, ...extra });
  it("gives each criterion a stable id shown to the worker and kept on the piece; bundles keep member ids", () => {
    const r = planRequest([t("a", { done: "x works; y works" }), t("b", { done: "z works" })], { request: "r" });
    expect(r.pieces.flatMap(p => p.criteria!.map(c => c.id))).toEqual(["a.1", "a.2", "b.1"]);
    expect(r.pieces[0]!.prompt).toContain("Done when: x works [a.1]; y works [a.2]");
  });
  it("lists only non-pass criteria and unconfirmed interfaces, empty when all passed", () => {
    const all = summarizeVerification(ps, [ok("a", [{ cmd: "t", pass: true, criterion: "a.1" }, { cmd: "t", pass: true, criterion: "a.2" }], { contract: "GET /a" }), ok("b", [{ cmd: "t", pass: true, criterion: "b.1" }])]);
    expect(all).toEqual({ unverified: [], interfaces: [] });
    const some = summarizeVerification(ps, [ok("a", [{ cmd: "t", pass: false, criterion: "a.1", state: "env-blocked" }], { contract: "GET /a" }), { id: "b", status: "failed", result: "boom", checks: [] }]);
    expect(some.unverified).toEqual([{ task: "a", id: "a.1", criterion: "x works", state: "env-blocked" }, { task: "a", id: "a.2", criterion: "y works", state: "not-run" }, { task: "b", id: "b.1", criterion: "z works", state: "fail" }]);
    expect(some.interfaces).toEqual([{ from: "a", to: "b", contract: "GET /a" }]);
  });
  it("lists the task itself when a row without criteria did not finish ok", () => {
    const bare = [{ id: "a", title: "A", prompt: "", agentType: "jev-builder" as const, readOnly: false, files: [], dependsOn: [] }];
    expect(summarizeVerification(bare, [ok("a", [])])).toEqual({ unverified: [], interfaces: [] });
    const failed = summarizeVerification(bare, [{ id: "a", status: "failed", reason: "permission denied: npx vitest", checks: [] }]);
    expect(failed.unverified).toEqual([{ task: "a", id: "a", criterion: "A: permission denied: npx vitest", state: "env-blocked" }]);
    expect(summarizeVerification(bare, [{ id: "a", status: "held", reason: "held: dependency x failed", checks: [] }]).unverified[0]).toMatchObject({ task: "a", state: "not-run" });
  });
  it("treats a failed check whose note shows a denied command as env-blocked", () => {
    const v = summarizeVerification(ps, [ok("a", [{ cmd: "npx vitest", pass: false, criterion: "a.1", note: "permission denied" }, { cmd: "t", pass: true, criterion: "a.2" }]), ok("b", [{ cmd: "t", pass: true, criterion: "b.1" }])]);
    expect(v.unverified).toEqual([{ task: "a", id: "a.1", criterion: "x works", state: "env-blocked" }]);
  });
});
