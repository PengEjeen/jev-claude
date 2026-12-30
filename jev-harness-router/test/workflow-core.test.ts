import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { CANDIDATE_SCHEMA, catalogKey, normalizeCandidates, planRequest, recoveryFor, renderSuite, summarizeVerification, type Candidate } from "../src/workflow-core.ts";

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
    expect(p.strategy).toBe("delegate");
    expect(p.pieces).toHaveLength(1);
    expect(p.pieces[0]!.agentType).toBe("jev-builder");
    for (const n of ["alpha", "beta", "gamma", "delta"]) expect(p.pieces[0]!.prompt).toContain(`Implement the ${n} module behaviour`);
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
    expect(p.strategy).toBe("delegate");
    expect(p.pieces).toHaveLength(1);
    expect(p.reason).toContain("critical path 6");
  });
  it("shared files add integration cost: light bundles merge, heavy ones stay parallel", () => {
    const light = plan([t("A", "medium", { shared: ["src/types.ts"] }), t("B", "medium", { shared: ["src/types.ts"] })]);
    expect(light.strategy).toBe("delegate");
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
    const p = plan(small(), { request: "# Rules\nSHARED RULE", common: ["Rules"], findings: "cli.ts parses argv in main()" });
    expect(p.strategy).toBe("direct");
    expect(p.pieces).toEqual([]);
    expect(p.routing).toEqual([]);
    expect(p.reason).toContain("trivial edit or no file change: the lead does it itself");
    expect(p.handoff!.tasks).toEqual([{ id: "a", title: "Add flag", requirement: "Add the --dry flag to cli.ts", files: ["src/cli.ts"], contract: "flag --dry:boolean" }]);
    const t = p.handoff!.text;
    for (const x of ["SHARED RULE", "Add the --dry flag to cli.ts", "flag --dry:boolean", "cli.ts parses argv in main()", "src/cli.ts"]) expect(t).toContain(x);
    expect(t).not.toContain("```");
    expect(t).not.toContain("complete original request");
  });
  it("two coupled edits go to one worker, in dependency order", () => {
    const p = plan([
      { id: "B", title: "B", requirement: "use A", dependsOn: ["A"], reads: ["src/a.ts"], writes: ["src/b.ts"], size: "small" },
      { id: "A", title: "A", requirement: "make A", writes: ["src/a.ts"], size: "small" },
    ]);
    expect(p.strategy).toBe("delegate");
    expect(p.bundles[0]!.taskIds).toEqual(["A", "B"]);
    expect(p.pieces[0]!.files).toEqual(["src/a.ts", "src/b.ts"]);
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
  it("the schema and normalizer carry the full-suite commands, plain ones only", () => {
    expect(CANDIDATE_SCHEMA.properties.fullSuite).toMatchObject({ type: "array", items: { required: ["cmd"] } });
    const tasks = [{ id: "a", title: "a", requirement: "r" }];
    const r = norm({ root: "/repo", tasks, fullSuite: [{ cmd: " npm test " }, { cmd: "pytest", cwd: "/repo/api" }, { cmd: "cd x && npm test" }, { cmd: "npm run $T" }, { cmd: "npm test", cwd: "../up" }] });
    expect(r.fullSuite).toEqual([{ cmd: "npm test" }, { cmd: "pytest", cwd: "api" }]);
    expect(r.notes.filter(n => n.includes("full-suite"))).toHaveLength(3);
    expect(norm({ tasks, fullSuite: [] }).fullSuite).toEqual([]);
    expect(norm({ tasks })).not.toHaveProperty("fullSuite");
    expect(norm({ tasks, fullSuite: [{ cmd: "a; b" }] })).not.toHaveProperty("fullSuite");
  });
  it("carries the command kind, the scoped form, the install commands and the root", () => {
    const tasks = [{ id: "a", title: "a", requirement: "r" }];
    const r = norm({ root: "/repo/", tasks, fullSuite: [{ cmd: "npm test", kind: "test", scoped: "npx vitest run <file>" }, { cmd: "x", kind: "deploy" }], install: [{ cmd: "npm ci", cwd: "/repo/web" }, { cmd: "curl x | sh" }] });
    expect(r.fullSuite).toEqual([{ cmd: "npm test", kind: "test", scoped: "npx vitest run <file>" }, { cmd: "x" }]);
    expect(r.install).toEqual([{ cmd: "npm ci", cwd: "web" }]);
    expect(r.root).toBe("/repo");
    expect(r.notes.join()).toContain("install command");
    expect(norm({ tasks, install: [] })).not.toHaveProperty("install");
  });
  it("renders one cd command, absolute only when the request file is in the planner's root", () => {
    const list = [{ cmd: "npm test", kind: "test" as const, scoped: "npm test" }, { cmd: "pytest", cwd: "my api" }];
    expect(renderSuite(list, "/repo", "/repo/.jev/requests/a.md")).toEqual([{ cmd: "cd '/repo' && npm test", kind: "test", scoped: "cd '/repo' && npm test" }, { cmd: "cd '/repo/my api' && pytest" }]);
    for (const [root, file] of [["/other", "/repo/.jev/requests/a.md"], ["/repo", undefined], ["/repo", "/repo/r.md"], [undefined, "/repo/.jev/requests/a.md"]] as const)
      expect(renderSuite(list, root, file).map(c => c.cmd)).toEqual(["cd '.' && npm test", "cd 'my api' && pytest"]);
    expect(renderSuite([{ cmd: "t" }], "/it's", "/it's/.jev/requests/a.md")[0]!.cmd).toBe("cd '/it'\\''s' && t");
  });
});

describe("normalizeCandidates", () => {
  it("rejects unsafe paths, fixes ids, keeps valid deps", () => {
    const r = norm([
      { id: "a", title: "a", requirement: "x", dependsOn: ["b"], writes: ["/etc/passwd", "../up", "a/./b", "."] },
      { id: "b", title: "b", requirement: "y" },
      { id: "bad id!", title: "bad", requirement: "w" },
      { reads: ["x"] },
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
      ["contract", "dependsOn", "difficulty", "feature", "findings", "id", "kind", "mcp", "reads", "refs", "requirement", "risk", "sensitive", "shared", "size", "skills", "tdd", "title", "unverified", "writes"],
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
  it("orders the request lines, the planner's note, contract, done and the requestFile sentence", () => {
    const p = plan([ft("A", "be", { size: "large", refs: ["3-4"] })], { common: ["1-2"], requestEnd: 4, requestFile: "/t/r.md" }).pieces[0]!.prompt;
    const at = ["Before you edit anything, read these lines of the request file /t/r.md", "Your part: lines 3-4\nPlanner's note: REQ A be", "Common to every task: lines 1-2", "Contract (exact, do not rename anything):\nPOST /api/A {name}", "A be: request lines 3-4 [A-be.1]", "Edit only these files", "The complete original request is in /t/r.md; read it whenever a name, path or shape here is unclear instead of guessing."].map(x => p.indexOf(x));
    expect(at.every(i => i >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    const bare = plan([{ id: "q", title: "q", requirement: "REQ Q", writes: ["q/"], size: "large" }]).pieces[0]!.prompt;
    expect(bare).not.toMatch(/Contract|complete original/);
  });
  it("returns the request references from normalizeCandidates; a task needs no requirement", () => {
    const r = norm({ common: ["1-2"], requestEnd: 9, fileLines: 12, tasks: [{ id: "a", title: "a", refs: ["3-9"] }] });
    expect(r).toMatchObject({ common: ["1-2"], requestEnd: 9, fileLines: 12, tasks: [{ id: "a", refs: ["3-9"] }] });
    expect(r.tasks[0]).not.toHaveProperty("requirement");
  });
  it("keeps feature and contract on normalized tasks", () => {
    expect(norm([{ id: "a", title: "a", requirement: "r", feature: "F", contract: "C" }]).tasks[0]).toMatchObject({ feature: "F", contract: "C" });
  });
});

describe("routing and catalog", () => {
  const hard = [{ id: "s", title: "s", requirement: "fix the race condition deadlock in the concurrent payment queue", writes: ["q/"], size: "large" }];
  it("never raises a builder by task text, only its effort by planner rating, and honours locks", () => {
    const p = plan(hard);
    expect(p.pieces[0]!.model).toBeUndefined();
    expect(p.pieces[0]!.effort).toBeUndefined();
    const rated = plan([{ ...hard[0], difficulty: "high", risk: "high" }]);
    expect(rated.pieces[0]!.model).toBeUndefined();
    expect(rated.pieces[0]!.effort).toBe("high");
    const locked = plan(hard, { locks: { model: "sonnet", effort: "low" } });
    expect(locked.pieces[0]!.model).toBeUndefined();
    expect(locked.pieces[0]!.effort).toBeUndefined();
    expect(locked.routing[0]!.reason).toMatch(/fixed/);
  });
});

describe("per-task skills and MCP", () => {
  const big = (o: object = {}) => ({ id: "s", title: "s", requirement: "write the postgres migration for the invoices table", writes: ["db/x.ts"], size: "large", ...o });
  const catalog = { skills: { "postgres-patterns": "postgres migration and schema design" }, servers: { mcp__pg: "postgres database invoices queries" } };
  const marker = (p: { prompt: string }) => /^\[JEV skills\] (.+)$/m.exec(p.prompt)?.[1];

  const pg = { key: "postgres-patterns", reason: "adds a partial index" };
  const db = { key: "mcp__pg", reason: "reads the live schema" };
  const TDD = "superpowers:test-driven-development", DEBUG = "superpowers:systematic-debugging";

  it("a catalog entry whose words match the task is not picked unless the planner selected it", () => {
    const p = plan([big()], { catalog }).pieces[0]!;
    expect(p.prompt).not.toMatch(/postgres-patterns|mcp__pg/);
    expect(p.skills?.extra).toBeUndefined();
    expect(p.mcp).toBeUndefined();
  });
  it("keeps role, policy and extra skills apart and names only the selected ones", () => {
    const r = plan([big({ kind: "code", tdd: "data-migration", skills: [pg], mcp: db })], { catalog: { ...catalog, skills: { ...catalog.skills, "css-art": "paint gradients" } } });
    const p = r.pieces[0]!;
    expect(p).toMatchObject({ agentType: "jev-builder", mcp: "mcp__pg", skills: { role: ["ponytail:ponytail"], policy: ["superpowers:test-driven-development"], extra: ["postgres-patterns"] } });
    expect(marker(p)).toBe("role: ponytail:ponytail | policy: superpowers:test-driven-development | extra: postgres-patterns | mcp: mcp__pg");
    expect(p.prompt).toContain("mcp__pg__*");
    const reasons = { [TDD]: "data-migration", "postgres-patterns": "adds a partial index", mcp__pg: "reads the live schema" };
    expect(p.prompt).toContain(`\n[JEV reasons] ${JSON.stringify(reasons)}\n`);
    expect(r.routing[0]!.reasons).toEqual(reasons);
    expect(p.prompt).not.toMatch(/css-art|paint gradients|schema design/);
    expect(r.routing[0]).toMatchObject({ skills: p.skills, mcp: "mcp__pg" });
  });
  it("gives systematic debugging to a bug and TDD only to a task the planner marked", () => {
    const policy = (o: object) => plan([big(o)]).pieces[0]!.skills!.policy;
    expect(policy({ kind: "bug" })).toEqual([DEBUG]);
    for (const tdd of ["money", "auth", "security", "data-deletion", "data-migration", "user-request"]) expect(policy({ kind: "code", tdd }), tdd).toEqual([TDD]);
    expect(policy({ kind: "bug", tdd: "user-request" })).toEqual([DEBUG, TDD]);
    // neither the words of the request, nor risk, nor an unknown mark decides it
    for (const o of [{}, { kind: "code", risk: "high" }, { requirement: "managers only: 403 for a member; migration adds a table; delete, payment, TDD" }, { tdd: "yes" }]) expect(policy(o), JSON.stringify(o)).toBeUndefined();
    const docs = plan([big({ kind: "other" })]).pieces[0]!;
    expect(docs.skills?.policy).toBeUndefined();
    expect(marker(docs)).toBeUndefined();
  });
  it("tells ordinary code work to test once at the end, and scopes TDD to the marked tasks of a bundle", () => {
    const line = (tasks: object[]) => /^Tests: .*$/m.exec(plan(tasks).pieces[0]!.prompt)?.[0];
    expect(line([big()])).toBe("Tests: write the tests the change needs.");
    for (const o of [{ tdd: "money" }, { kind: "bug" }, { kind: "other" }, { writes: undefined, reads: ["src/"] }]) expect(line([big(o)]), JSON.stringify(o)).toBeUndefined();
    const t = (id: string, o: object = {}) => ({ id, title: `Do ${id}`, requirement: id, writes: [`${id}.ts`], size: "small", ...o });
    expect(line([t("a", { tdd: "money" }), t("b")])).toContain('test-driven development is only for "Do a"; for the rest, write');
  });
  it("drops a skill or server without a reason, with a note", () => {
    const r = plan([big({ skills: ["postgres-patterns", { key: "postgres-patterns", reason: " " }], mcp: { key: "mcp__pg" } })], { catalog });
    expect(r.pieces[0]!.skills!.extra).toBeUndefined();
    expect(r.pieces[0]!.mcp).toBeUndefined();
    expect(r.routing[0]!.reasons).toBeUndefined();
    expect(r.notes.filter(n => n.includes("no reason given"))).toHaveLength(3);
  });
  it("does not ask again for a preloaded, policy or lead-only skill", () => {
    const skills = ["ponytail:ponytail", "superpowers:test-driven-development", "superpowers:writing-plans"].map(id => ({ key: catalogKey(id), reason: "r" }));
    const p = plan([big({ kind: "code", skills })]).pieces[0]!;
    expect(p.skills).toEqual({ role: ["ponytail:ponytail"] });
    expect(p.prompt.match(/ponytail:ponytail/g)).toBeNull();
    expect(p.prompt).not.toContain("writing-plans");
  });
  it("accepts a key with its catalog tag and drops unknown names with a note", () => {
    const r = plan([big({ skills: [catalogKey("local-check"), "made-up", "other#zzzz"].map(key => ({ key, reason: "r" })), mcp: { key: "mcp__ghost", reason: "r" } })], { catalog });
    expect(r.pieces[0]!.skills!.extra).toEqual(["local-check"]);
    expect(r.pieces[0]!.mcp).toBeUndefined();
    expect(r.notes.filter(n => n.includes("dropped"))).toHaveLength(3);
    expect(r.pieces[0]!.prompt).not.toMatch(/made-up|ghost/);
  });
  it("a read-only piece gets its skills but no MCP server", () => {
    const tasks = [big({ id: "r", writes: undefined, reads: ["src/"], skills: [pg], mcp: db })];
    const r = plan(tasks, { catalog });
    expect(r.pieces[0]).toMatchObject({ readOnly: true, agentType: "jev-explorer", skills: { extra: ["postgres-patterns"] } });
    expect(r.pieces[0]!.mcp).toBeUndefined();
    expect(r.pieces[0]!.skills!.policy).toBeUndefined();
    expect(r.notes.join()).toMatch(/read-only.*mcp__pg/);
  });
  it("a bundle unions its members' selections; a second MCP server is dropped with a note", () => {
    const t = (id: string, o: object) => ({ id, title: id, requirement: id, writes: [`${id}.ts`], size: "small", ...o });
    const r = plan([t("a", { kind: "bug", skills: [pg], mcp: db }), t("b", { kind: "code", tdd: "money", skills: [{ ...pg, reason: "tunes\na query" }], mcp: { key: catalogKey("mcp__two"), reason: "r" } })], { catalog });
    expect(r.pieces).toHaveLength(1);
    expect(r.pieces[0]).toMatchObject({ mcp: "mcp__pg", skills: { policy: ["superpowers:systematic-debugging", "superpowers:test-driven-development"], extra: ["postgres-patterns"] } });
    expect(r.notes.join()).toContain("mcp__two");
    expect(r.routing[0]!.reasons).toEqual({ [TDD]: "b: money", "postgres-patterns": "a: adds a partial index; b: tunes a query", mcp__pg: "a: reads the live schema" });
  });
  it("tasks merged by feature keep their selections", () => {
    const r = plan([big({ id: "a", feature: "f", skills: [pg] }), big({ id: "b", feature: "f", tdd: "money", mcp: db })], { catalog });
    expect(r.pieces[0]).toMatchObject({ mcp: "mcp__pg", skills: { policy: [TDD], extra: ["postgres-patterns"] } });
  });
  it("a direct plan hands the selections to the lead", () => {
    const h = plan([big({ size: "small", tdd: "user-request", skills: [pg], mcp: db })], { catalog }).handoff!;
    expect(h.tasks[0]).toMatchObject({ skills: [TDD, "postgres-patterns"], mcp: "mcp__pg" });
    expect(h.text).toMatch(/postgres-patterns[\s\S]*mcp__pg/);
  });
});

describe("recoveryFor", () => {
  it("retries a capability failure one tier up, once", () => {
    expect(recoveryFor({ text: "tests still fail: expected 1 but received 2", agentType: "jev-builder", attempts: 0 })).toMatchObject({ retry: true, model: "opus" });
    expect(recoveryFor({ text: "tests still fail", agentType: "jev-builder", attempts: 1 }).retry).toBe(false);
  });
  it("retries an implementation failure on the same model", () => {
    const r = recoveryFor({ text: "error TS2345", agentType: "jev-builder", attempts: 0 });
    expect(r.retry).toBe(true);
    expect(r.model).toBeUndefined();
    expect(recoveryFor({ text: "tests still fail", agentType: "jev-explorer", attempts: 0 })).not.toHaveProperty("effort");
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
    expect(CANDIDATE_SCHEMA.properties.common).toMatchObject({ type: "array", items: { type: "string" } });
    expect(CANDIDATE_SCHEMA.required).toEqual(["tasks"]);
  });
});

describe("done criteria ids and verification summary", () => {
  const t = (id: string, o: Partial<Candidate> = {}): Candidate => ({ id, title: id, requirement: `req ${id}`, writes: [`${id}.ts`], size: "large", ...o });
  const piece = (id: string, texts: string[], dependsOn: string[] = []) => ({ id, title: id, prompt: "", agentType: "jev-builder" as const, readOnly: false, files: [], dependsOn, criteria: texts.map((text, k) => ({ id: `${id}.${k + 1}`, text })) });
  const ps = [piece("a", ["x works", "y works"]), piece("b", ["z works"], ["a"])];
  const ok = (id: string, checks: object[], extra = {}) => ({ id, status: "ok", checks, ...extra });
  it("makes one criterion per writing task from its title and request references, whatever the planner calls done", () => {
    const r = planRequest([t("a", { refs: ["2-3"], done: "extra work" } as Partial<Candidate>), t("b"), t("c", { writes: [], reads: ["x/"] })], { request: "(request stored in /t/r.md)", requestFile: "/t/r.md", requestEnd: 3, common: ["1"] });
    expect(r.pieces.flatMap(p => p.criteria ?? [])).toEqual([{ id: "a.1", text: "a: request lines 2-3" }, { id: "b.1", text: "b" }]);
    expect(r.pieces[0]!.prompt).toContain("a: request lines 2-3 [a.1]");
    expect(r.pieces[0]!.prompt).not.toContain("extra work");
    const inline = planRequest([t("a", { refs: ["Ticket A"] })], { request: "# Ticket A\nDo it." });
    expect(inline.pieces[0]!.criteria).toEqual([{ id: "a.1", text: "a: request sections Ticket A" }]);
  });
  it("lists every failed check with its note, also under a missing or unknown criterion id", () => {
    const one = [piece("a", ["x works"])];
    const v = summarizeVerification(one, [ok("a", [{ cmd: "t", pass: true, criterion: "a.1" }, { cmd: "read x.ts:1", pass: false, state: "fail", criterion: "a.1", note: "R1" }, { cmd: "t", pass: false, criterion: "a.9", note: "R2" }, { cmd: "npm test", pass: false, state: "not-run" }])]);
    expect(v.unverified).toEqual([
      { task: "a", id: "a.1", criterion: "x works", state: "fail", note: "R1" },
      { task: "a", id: "a.9", criterion: "a", state: "fail", note: "R2" },
      { task: "a", id: "a", criterion: "a", state: "not-run", note: "npm test" },
    ]);
    expect(summarizeVerification(one, [ok("a", [{ cmd: "t", pass: true }])]).unverified).toEqual([{ task: "a", id: "a.1", criterion: "x works", state: "not-run" }]);
  });
  it("lists only non-pass criteria and unconfirmed interfaces, empty when all passed", () => {
    const all = summarizeVerification(ps, [ok("a", [{ cmd: "t", pass: true, criterion: "a.1" }, { cmd: "t", pass: true, criterion: "a.2" }], { contract: "GET /a" }), ok("b", [{ cmd: "t", pass: true, criterion: "b.1" }])]);
    expect(all).toEqual({ unverified: [], interfaces: [], assumptions: [] });
    const some = summarizeVerification(ps, [ok("a", [{ cmd: "t", pass: false, criterion: "a.1", state: "env-blocked" }], { contract: "GET /a" }), { id: "b", status: "failed", result: "boom", checks: [] }]);
    expect(some.unverified).toEqual([{ task: "a", id: "a.1", criterion: "x works", state: "env-blocked", note: "t" }, { task: "a", id: "a.2", criterion: "y works", state: "not-run" }, { task: "b", id: "b.1", criterion: "z works", state: "fail" }]);
    expect(some.interfaces).toEqual([{ from: "a", to: "b", contract: "GET /a" }]);
  });
  it("lists the task itself when a row without criteria did not finish ok", () => {
    const bare = [{ id: "a", title: "A", prompt: "", agentType: "jev-builder" as const, readOnly: false, files: [], dependsOn: [] }];
    expect(summarizeVerification(bare, [ok("a", [])])).toEqual({ unverified: [], interfaces: [], assumptions: [] });
    const failed = summarizeVerification(bare, [{ id: "a", status: "failed", reason: "permission denied: npx vitest", checks: [] }]);
    expect(failed.unverified).toEqual([{ task: "a", id: "a", criterion: "A: permission denied: npx vitest", state: "env-blocked" }]);
    expect(summarizeVerification(bare, [{ id: "a", status: "held", reason: "held: dependency x failed", checks: [] }]).unverified[0]).toMatchObject({ task: "a", state: "not-run" });
  });
  it("collects the workers' assumptions without making them something to verify", () => {
    const bare = ["a", "b"].map(id => ({ ...piece(id, []) }));
    expect(summarizeVerification(bare, [ok("a", [], { assumptions: ["Members do not see the import button"] }), ok("b", [])])).toEqual({ unverified: [], interfaces: [], assumptions: [{ task: "a", assumption: "Members do not see the import button" }] });
  });
  it("treats a failed check whose note shows a denied command as env-blocked", () => {
    const v = summarizeVerification(ps, [ok("a", [{ cmd: "npx vitest", pass: false, criterion: "a.1", note: "permission denied" }, { cmd: "t", pass: true, criterion: "a.2" }]), ok("b", [{ cmd: "t", pass: true, criterion: "b.1" }])]);
    expect(v.unverified).toEqual([{ task: "a", id: "a.1", criterion: "x works", state: "env-blocked", note: "permission denied" }]);
  });
});

describe("planRequest: a file change goes to a worker", () => {
  const one = (extra: object) => plan([{ id: "a", title: "a", requirement: "r", ...extra }]);
  it.each([["small", ["src/a.ts", "src/b.ts"]], ["medium", ["src/a.ts"]], ["small", ["src/dir"]], ["small", ["src/*.ts"]]])("%s %j gets one builder", (size, writes) => {
    const p = one({ size, writes });
    expect(p.strategy).toBe("delegate");
    expect(p.pieces.map(x => x.agentType)).toEqual(["jev-builder"]);
    expect(p.handoff).toBeUndefined();
  });
  it("a risky one-file change gets a builder", () => {
    expect(one({ size: "small", writes: ["src/a.ts"], risk: "high" }).strategy).toBe("delegate");
  });
  it("one small one-file edit, or no file change, stays with the lead", () => {
    expect(one({ size: "small", writes: ["src/a.ts"] }).strategy).toBe("direct");
    expect(one({ size: "medium", reads: ["src/"] }).strategy).toBe("direct");
  });
});

describe("request references", () => {
  const big = (id: string, refs?: string[], extra: object = {}) => ({ id, title: id, writes: [`src/${id}/`], size: "large", ...(refs && { refs }), ...extra });
  const DOC = ["Intro line.", "", "# Rules", "Keep names.", "", "# Ticket A", "Do alpha.", "```", "# not a heading", "```", "", "# Ticket B", "Do beta."].join("\n");
  const inline = (tasks: unknown, common: string[] = ["# Rules"], request = DOC) => plan(tasks, { request, common });
  const prompts = (p: { pieces: { prompt: string }[] }) => p.pieces.map(x => x.prompt);
  const file = (tasks: unknown, o: object = {}) => plan(tasks, { requestFile: "/t/r.md", request: "(stored)", requestEnd: 20, fileLines: 30, ...o });

  it("cuts the referenced heading sections of an inline request into each worker prompt, and reports the rest", () => {
    const p = inline([big("a", ["Ticket A"]), big("b", ["# Ticket B"])]);
    const [a, b] = prompts(p);
    expect(a).toContain("Do alpha.\n```\n# not a heading\n```");
    expect(a).not.toContain("Do beta.");
    expect(b).toContain("Do beta.");
    expect(b).not.toContain("Do alpha.");
    for (const x of [a, b]) {
      expect(x).toContain("Common to every task:\n# Rules\nKeep names.");
      expect(x).toMatch(/Not assigned to any task[^\n]*:\nIntro line\./);
    }
    expect(p.notes).toContain("request text not assigned to any task: lines 1");
    expect(p.notes.join()).not.toContain("whole request");
  });
  it("names file line ranges; uncovered lines are told to every worker, lines past the request end are not", () => {
    const p = file([big("a", ["3-9"]), big("b", ["lines 12-18", "25-30"])], { common: ["1-2"] });
    const [a, b] = prompts(p);
    expect(a).toContain("Your part: lines 3-9");
    expect(b).toContain("Your part: lines 12-18, 25-30");
    for (const x of [a, b]) expect(x).toContain("name the rest in open): lines 10-11, 19-20");
    expect(p.notes).toContain("request text not assigned to any task: lines 10-11, 19-20");
  });
  it("merges overlapping ranges without losing lines, and notes it", () => {
    const p = file([big("a", ["1-8", "5-12"]), big("b", ["12-20"])]);
    expect(prompts(p)[0]).toContain("Your part: lines 1-12");
    expect(p.notes.join("\n")).toMatch(/overlap \(no text is lost\): a and a at lines 5-8; a and b at lines 12/);
    expect(p.notes.join()).not.toContain("not assigned");
  });
  it.each([["out of range", ["3-31"]], ["reversed", ["9-3"]], ["a heading in file mode", ["Ticket A"]], ["blank", [" "]], ["empty", []], ["missing", undefined]])("a %s reference sends that worker to the whole request file", (_n, refs) => {
    const p = file([big("a", refs as string[] | undefined), big("b", ["1-20"])]);
    const [a, b] = prompts(p);
    expect(a).toContain("read the whole request file /t/r.md");
    expect(a).not.toContain("Your part: lines");
    expect(b).toContain("Your part: lines 1-20");
    expect(p.notes.join("\n")).toMatch(/a: (no )?request reference.*whole request/);
  });
  it("sends everyone to the whole request when a common reference is bad or the request end is unknown", () => {
    for (const o of [{ common: ["40-41"] }, { requestEnd: undefined, fileLines: undefined }]) {
      const p = file([big("a", ["1-10"]), big("b", ["11-20"])], o);
      for (const x of prompts(p)) expect(x).toContain("read the whole request file /t/r.md");
      expect(p.notes.join("\n")).toMatch(/whole request/);
    }
  });
  it("includes the whole inline request when a heading matches nothing or the request has none", () => {
    const bad = inline([big("a", ["Ticket Z"]), big("b", ["Ticket B"])]);
    expect(prompts(bad)[0]).toContain("so this is the whole request:\nIntro line.");
    expect(prompts(bad)[1]).not.toContain("Do alpha.\n```\n# not a heading\n```\n\nPlanner");
    expect(bad.notes.join()).toContain('a: request reference "Ticket Z" matches nothing');
    const none = inline([big("a", []), big("b", [])], [], "please do alpha and beta");
    for (const x of prompts(none)) expect(x).toContain("so this is the whole request:\nplease do alpha and beta");
    expect(none.notes.join()).not.toContain("not assigned");
  });
  it("lists each task's lines when several tasks share one worker, and in the direct handoff", () => {
    const small = (id: string, refs: string[]) => ({ id, title: id, refs, writes: [`${id}.ts`], size: "small" });
    const p = file([small("a", ["1-4"]), small("b", ["5-20"])]);
    expect(p.pieces).toHaveLength(1);
    expect(prompts(p)[0]).toContain("Step 1 (a):\nYour part: lines 1-4\n\nStep 2 (b):\nYour part: lines 5-20");
    const d = file([small("a", ["1-20"])]);
    expect(d.strategy).toBe("direct");
    expect(d.handoff!.text).toContain("Your part: lines 1-20");
    expect(d.handoff!.tasks[0]!.requirement).toBe("");
  });
  it("does not read a short note as proof that a larger task is mechanical", () => {
    expect(file([big("a", ["1-20"], { requirement: "rename only" })]).pieces[0]!.effort).toBeUndefined();
    expect(inline([big("a", ["Ticket B"], { requirement: "simple" })], [], "# Ticket B\nfix the race condition in the queue").pieces[0]!.effort).toBeUndefined();
  });
});
