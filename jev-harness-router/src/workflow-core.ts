// Pure planning core bundled into workflows/jev-fanout.js: no Node API, no clock, no randomness.
import { classifyFailure, routeModel } from "./claude-model-route.ts";

export type Size = "small" | "medium" | "large";
export type Level = "low" | "medium" | "high";
export type Candidate = { id: string; title: string; requirement: string; reads?: string[]; writes?: string[]; dependsOn?: string[]; shared?: string[]; size?: Size; difficulty?: Level; risk?: Level; deliverable?: string; done?: string; feature?: string; contract?: string; findings?: string; unverified?: string };
export type Piece = { id: string; title: string; prompt: string; agentType: "jev-builder" | "jev-explorer"; model?: "haiku" | "sonnet" | "opus"; effort?: "low" | "medium" | "high" | "xhigh" | "max"; readOnly: boolean; files: string[]; dependsOn: string[]; criteria?: Criterion[] };
/** One done criterion with a stable id (`<task id>.<n>`); bundles keep their member tasks' ids. */
export type Criterion = { id: string; text: string };
export type CheckState = "pass" | "fail" | "not-run" | "env-blocked";
/** What the lead still has to settle: only criteria that are not "pass", and producer/consumer pairs whose contract is not yet confirmed. */
export type Verification = { unverified: { task: string; id: string; criterion: string; state: Exclude<CheckState, "pass"> }[]; interfaces: { from: string; to: string; contract?: string }[] };
export type Strategy = "single" | "direct" | "delegate" | "parallel" | "dag";
export type Catalog = { skills?: Record<string, string>; servers?: Record<string, string> };
export type PlanOptions = { request: string; shared?: string; requestFile?: string; findings?: string; locks?: { model?: string; effort?: string }; catalog?: Catalog };
/** What the lead needs to do a "direct" plan itself: no worker ran. */
export type Handoff = { text: string; tasks: { id: string; title: string; requirement: string; files: string[]; contract?: string }[] };
export type PlanResult = { strategy: Strategy; candidateStrategy: Strategy; reason: string; bundles: { id: string; taskIds: string[]; weight: number; difficulty?: Level; risk?: Level }[]; pieces: Piece[]; routing: { id: string; model?: string; effort?: string; reason: string }[]; notes: string[]; handoff?: Handoff };

// Heuristic starting points, none is a hard rule.
const WEIGHT: Record<Size, number> = { small: 1, medium: 3, large: 8 }; // work units per declared size
const SMALL_WEIGHT = 1; // at or below this a task counts as small (mergeable when it overlaps another)
const MIN_PARALLEL_WEIGHT = 3; // a bundle lighter than this is not worth its own worker
const DELEGATE_MIN_WEIGHT = 8; // a lone bundle at or above this is worth delegating
const SINGLE_TOTAL_MAX = 4; // total work at or below this: one worker, delegation costs more
const COORDINATION_COST = 2; // work units each extra worker costs in briefing and merging
const INTEGRATION_COST = 1; // work units each cross-bundle coupling (shared file, contract, dependency edge) costs to integrate
const LARGE_WRITES = 6; // files written suggesting a large task when size is missing
const SMALL_WRITES = 2; // at or below this many files (no dependencies, not hard) a task is small when size is missing
const MIN_RANK_SCORE = 2; // distinct shared words needed before a skill or server line is added
const MAX_SERVERS = 2;
const SHARED_FINDINGS = 1500; // shared findings given to every worker beside its own task findings, cut at a line end
const cutAtLine = (s: string, max: number) => { if (s.length <= max) return s; const c = s.slice(0, max); const i = c.lastIndexOf("\n"); return `${(i > max / 2 ? c.slice(0, i) : c).trimEnd()}\n[cut: the full findings are in the request file or the plan]`; };
const MAX_ID = 40;
const STOP = new Set("with that this from into when then than have will your should must only also each such does not for and the are use used using add make new file files code task tasks".split(" "));

const LEVEL = { type: "string", enum: ["low", "medium", "high"] };
const PATHS = { type: "array", items: { type: "string" } };
export const CANDIDATE_SCHEMA = {
  type: "object",
  properties: {
    tasks: {
      type: "array",
      items: {
        type: "object",
        properties: {
          id: { type: "string" }, title: { type: "string" }, requirement: { type: "string" },
          reads: PATHS, writes: PATHS, dependsOn: PATHS, shared: PATHS,
          size: { type: "string", enum: ["small", "medium", "large"] }, difficulty: LEVEL, risk: LEVEL,
          deliverable: { type: "string" }, done: { type: "string" },
          feature: { type: "string" }, contract: { type: "string" },
          findings: { type: "string", description: "what you learned reading the repository that this task needs: its files, the functions, classes and interfaces to reuse (name them with their file), conventions, pitfalls; facts only" },
          unverified: { type: "string", description: "what you did not check or could not confirm and the worker must verify before relying on it; leave out when there is nothing" },
        },
        required: ["id", "title", "requirement"],
      },
    },
    findings: { type: "string", description: "what you learned reading the repository that the person doing the work needs: where the code lives, conventions to follow, interfaces to reuse, pitfalls; short, facts only" },
    shared: { type: "string" }, // cross-cutting constraints copied verbatim from the request
    root: { type: "string" }, // repository root as an absolute path, so absolute task paths can be made relative
  },
  required: ["tasks"],
};

const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const str = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : undefined);
// exactOptionalPropertyTypes: drop undefined fields.
const clean = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined)) as Candidate;
const oneOf = <T extends string>(v: unknown, set: readonly T[]) => (set as readonly string[]).includes(v as string) ? (v as T) : undefined;

/** Repo-relative normalized path, "." for the whole checkout, null when absolute or escaping. */
function normPath(p: string): string | null {
  const s = p.trim().replace(/\\/g, "/");
  if (!s || s.startsWith("/") || /^[A-Za-z]:/.test(s) || s.startsWith("~")) return null;
  const parts = s.split("/").filter(x => x && x !== ".");
  if (parts.includes("..")) return null;
  return parts.join("/") || ".";
}
const overlaps = (a: string, b: string) => a === "." || b === "." || a === b || a.startsWith(b + "/") || b.startsWith(a + "/");
const anyOverlap = (xs: string[], ys: string[]) => xs.some(x => ys.some(y => overlaps(x, y)));

export function normalizeCandidates(raw: unknown): { ok: true; tasks: Candidate[]; notes: string[]; shared?: string; findings?: string } | { ok: false; error: string[] } {
  const list = Array.isArray(raw) ? raw : isObj(raw) && Array.isArray(raw.tasks) ? raw.tasks : null;
  if (!list) return { ok: false, error: ["expected {tasks:[...]} or an array of candidates"] };
  const notes: string[] = [];
  const errors: string[] = [];
  const root = isObj(raw) && typeof raw.root === "string" ? raw.root.trim().replace(/\\/g, "/").replace(/\/+$/, "") : "";
  let converted = 0;
  const rel = (p: string) => { // absolute path under the stated root -> repo-relative
    const s = p.trim().replace(/\\/g, "/");
    if (!root.startsWith("/") || (s !== root && !s.startsWith(root + "/"))) return p;
    converted++;
    return s.slice(root.length + 1) || ".";
  };
  const tasks: Candidate[] = [];
  const used = new Set<string>();
  const idMap = new Map<string, string>(); // given id -> final id (first holder wins)
  const rawDeps: string[][] = [];
  list.forEach((item, i) => {
    const requirement = isObj(item) ? str(item.requirement) : undefined;
    if (!isObj(item) || !requirement) return void notes.push(`dropped candidate ${i + 1}: no requirement text`);
    const given = str(item.id);
    if (given && used.has(given)) errors.push(`duplicate task id ${JSON.stringify(given)}`);
    let id = given && new RegExp(`^[A-Za-z0-9_.-]{1,${MAX_ID}}$`).test(given) && !used.has(given) ? given : "";
    if (!id) {
      id = `t${i + 1}`;
      for (let n = 2; used.has(id); n++) id = `t${i + 1}_${n}`;
      notes.push(`candidate ${i + 1}: id ${given ? JSON.stringify(given) : "missing"} replaced by ${id}`);
    }
    used.add(id);
    if (given && !idMap.has(given)) idMap.set(given, id);
    const paths = (key: string) => {
      const v = item[key];
      if (!Array.isArray(v)) return undefined;
      const out: string[] = [];
      for (const p of v) {
        const n = typeof p === "string" ? normPath(rel(p)) : null;
        if (n === null) notes.push(`${id}: unsafe ${key} path ${JSON.stringify(p)} rejected`);
        else if (!out.includes(n)) out.push(n);
      }
      return out;
    };
    rawDeps.push(Array.isArray(item.dependsOn) ? item.dependsOn.filter((d): d is string => typeof d === "string") : []);
    tasks.push(clean({
      id, title: str(item.title) ?? id, requirement,
      reads: paths("reads"), writes: paths("writes"), shared: paths("shared"),
      size: oneOf(item.size, ["small", "medium", "large"]), difficulty: oneOf(item.difficulty, ["low", "medium", "high"]), risk: oneOf(item.risk, ["low", "medium", "high"]),
      deliverable: str(item.deliverable), done: str(item.done), feature: str(item.feature), contract: str(item.contract), findings: str(item.findings), unverified: str(item.unverified),
    }));
  });
  if (!tasks.length) return { ok: false, error: [...errors, "no usable candidate tasks"] };
  if (converted) notes.push(`${converted} absolute path${converted > 1 ? "s" : ""} under ${root} made repo-relative`);
  // A dependsOn entry that is not an exact id is repaired when one task is clearly meant; otherwise the plan is invalid.
  const lower = new Map<string, string>();
  for (const [g, f] of idMap) if (!lower.has(g.toLowerCase())) lower.set(g.toLowerCase(), f);
  const finals = new Set(tasks.map(t => t.id));
  const titles = new Map<string, string[]>();
  for (const t of tasks) titles.set(t.title, [...(titles.get(t.title) ?? []), t.id]);
  const resolve = (d: string): { id: string; how: string } | null => {
    const e = idMap.get(d);
    if (e) return { id: e, how: "" };
    const text = d.trim();
    const ci = lower.get(text.toLowerCase());
    if (ci) return { id: ci, how: "case-insensitive id" };
    const lead = text.match(/^[A-Za-z0-9_.-]+/)?.[0]?.replace(/[.-]+$/, "");
    const lh = lead && (idMap.get(lead) ?? lower.get(lead.toLowerCase()));
    if (lh) return { id: lh, how: "leading id" };
    const hit = new Set((text.match(/[A-Za-z0-9_.-]+/g) ?? []).map(w => idMap.get(w.replace(/[.-]+$/, "")) ?? idMap.get(w)).filter((x): x is string => !!x));
    if (hit.size === 1) return { id: [...hit][0]!, how: "the only id named in the text" };
    const tt = titles.get(text);
    if (tt?.length === 1) return { id: tt[0]!, how: "exact title" };
    return null;
  };
  tasks.forEach((t, i) => {
    const deps: string[] = [];
    for (const d of rawDeps[i] ?? []) {
      const r = resolve(d);
      if (!r || !finals.has(r.id)) { errors.push(`${t.id}: dependsOn ${JSON.stringify(d)} matches no task id (use ids from your own list)`); continue; }
      if (r.how) notes.push(`${t.id}: dependsOn ${JSON.stringify(d)} repaired to ${r.id} (${r.how})`);
      if (r.id === t.id) errors.push(`${t.id}: dependsOn ${JSON.stringify(d)} is a dependency on itself`);
      else if (!deps.includes(r.id)) deps.push(r.id);
    }
    t.dependsOn = deps;
  });
  const state = new Map<string, number>();
  const byId = new Map(tasks.map(t => [t.id, t]));
  const trail: string[] = [];
  const visit = (id: string) => {
    state.set(id, 1);
    trail.push(id);
    for (const d of byId.get(id)!.dependsOn!) {
      if (state.get(d) === 1) errors.push(`dependency cycle: ${[...trail.slice(trail.indexOf(d)), d].join(" -> ")}`);
      else if (!state.has(d)) visit(d);
    }
    trail.pop();
    state.set(id, 2);
  };
  tasks.forEach(t => state.has(t.id) || visit(t.id));
  if (errors.length) return { ok: false, error: errors };
  for (const t of tasks) for (const k of ["reads", "writes", "shared"] as const) if (t[k] && !t[k]!.length) delete t[k];
  const shared = isObj(raw) ? str(raw.shared) : undefined;
  const findings = isObj(raw) ? str(raw.findings) : undefined;
  return { ok: true, tasks, notes, ...(shared && { shared }), ...(findings && { findings }) };
}

const LV = ["low", "medium", "high"] as const;
const top = (xs: (Level | undefined)[]): Level | undefined => LV[Math.max(-1, ...xs.map(x => (x ? LV.indexOf(x) : -1)))];

function weightOf(t: Candidate): number {
  if (t.size) return WEIGHT[t.size];
  const w = t.writes?.length ?? 0; // size comes from the work structure, never from text length
  if (w >= LARGE_WRITES || (t.difficulty === "high" && t.risk === "high")) return WEIGHT.large;
  if (w <= SMALL_WRITES && !t.dependsOn?.length && t.difficulty !== "high" && t.risk !== "high") return WEIGHT.small;
  return WEIGHT.medium;
}

const words = (s: string) => new Set((s.toLowerCase().match(/[a-z0-9가-힣]{3,}/g) ?? []).filter(w => !STOP.has(w)));
// Small word-overlap ranking (same idea as recommendSkills/recommendServers in claude-plugins.ts, which cannot be bundled).
function rank(cat: Record<string, string> | undefined, query: string): string[] {
  const q = words(query);
  return Object.entries(cat ?? {})
    .map(([id, text]) => ({ id, score: [...words(`${id} ${text}`)].filter(w => q.has(w)).length }))
    .filter(r => r.score >= MIN_RANK_SCORE)
    .sort((a, b) => b.score - a.score)
    .map(r => r.id);
}

/** Tasks sharing a `feature` become one candidate: weights add, files union, texts concatenated in dependency order. */
function mergeFeatures(input: Candidate[]): { tasks: Candidate[]; weights: Map<string, number>; members: Map<string, string[]> } {
  const weights = new Map<string, number>();
  const members = new Map<string, string[]>();
  const byFeature = new Map<string, Candidate[]>();
  for (const t of input) if (t.feature) byFeature.set(t.feature, [...(byFeature.get(t.feature) ?? []), t]);
  const taken = new Set(input.map(t => t.id));
  const remap = new Map<string, string>();
  const merged = new Map<string, Candidate>(); // feature -> bundle
  for (const [f, ms] of byFeature) {
    if (ms.length < 2) continue;
    let id = f;
    for (let n = 2; taken.has(id); n++) id = `${f}_${n}`;
    taken.add(id);
    const left = [...ms], ordered: Candidate[] = [];
    while (left.length) {
      const i = left.findIndex(t => !(t.dependsOn ?? []).some(d => left.some(u => u.id === d)));
      ordered.push(...left.splice(i < 0 ? 0 : i, 1));
    }
    const uniq = (xs: (string | undefined)[]) => [...new Set(xs.filter((x): x is string => !!x))];
    const union = (k: "reads" | "writes" | "shared") => uniq(ordered.flatMap(t => t[k] ?? []));
    const ids = new Set(ms.map(t => t.id));
    const b = clean({
      id, title: ordered.map(t => t.title).join(" + "), feature: f,
      requirement: ordered.map(t => t.requirement).join("\n\n"),
      contract: uniq(ordered.map(t => t.contract)).join("\n\n") || undefined,
      findings: uniq(ordered.map(t => t.findings)).join("\n") || undefined,
      unverified: uniq(ordered.map(t => t.unverified)).join("\n") || undefined,
      reads: union("reads"), writes: union("writes"), shared: union("shared"),
      dependsOn: uniq(ordered.flatMap(t => t.dependsOn ?? [])).filter(d => !ids.has(d)),
      done: uniq(ordered.map(t => t.done ?? t.deliverable)).join("; ") || undefined,
      difficulty: top(ordered.map(t => t.difficulty)), risk: top(ordered.map(t => t.risk)),
    });
    for (const k of ["reads", "writes", "shared"] as const) if (!b[k]!.length) delete b[k];
    weights.set(id, ordered.reduce((n, t) => n + weightOf(t), 0));
    members.set(id, ordered.map(t => t.id));
    for (const m of ms) remap.set(m.id, id);
    merged.set(f, b);
  }
  const tasks: Candidate[] = [];
  for (const t of input) {
    const m = t.feature && merged.get(t.feature);
    if (m && remap.has(t.id)) { if (!tasks.includes(m)) tasks.push(m); continue; }
    tasks.push(t);
  }
  for (const t of tasks) t.dependsOn = [...new Set((t.dependsOn ?? []).map(d => remap.get(d) ?? d))].filter(d => d !== t.id);
  return { tasks, weights, members };
}

const criteriaOf = (t: Candidate): Criterion[] => (t.done ?? t.deliverable ?? "").split(/;|\n/).map(x => x.trim()).filter(Boolean).map((text, k) => ({ id: `${t.id}.${k + 1}`, text }));

export function planRequest(input: Candidate[], opts: PlanOptions): PlanResult {
  const { tasks, weights, members } = mergeFeatures(input.map(t => ({ ...t })));
  const inputById = new Map(input.map(t => [t.id, t]));
  const notes: string[] = [];
  const byId = new Map(tasks.map(t => [t.id, t]));
  const order = new Map(tasks.map((t, i) => [t.id, i]));
  const weight = new Map(tasks.map(t => [t.id, weights.get(t.id) ?? weightOf(t)]));
  const deps = new Map(tasks.map(t => [t.id, new Set((t.dependsOn ?? []).filter(d => byId.has(d)))]));
  const reaches = (from: string, to: string, seen = new Set<string>()): boolean => // does `from` depend on `to`, transitively
    [...deps.get(from)!].some(d => d === to || (!seen.has(d) && seen.add(d) && reaches(d, to, seen)));
  const writes = (t: Candidate) => t.writes ?? [];

  // Interface and foundation files first: reading or sharing a file another task writes means waiting for it.
  for (const t of tasks) for (const u of tasks) {
    if (t === u || deps.get(t.id)!.has(u.id) || !anyOverlap([...(t.shared ?? []), ...(t.reads ?? [])], writes(u))) continue;
    if (reaches(u.id, t.id)) notes.push(`${t.id}/${u.id}: mutual file dependency left unordered`);
    else deps.get(t.id)!.add(u.id);
  }
  const edges = [...deps.values()].some(s => s.size);
  const candidateStrategy: Strategy = tasks.length === 1 ? (weight.get(tasks[0]!.id)! >= DELEGATE_MIN_WEIGHT ? "delegate" : "single") : edges ? "dag" : "parallel";

  // Groups of task ids that share one worker.
  const group = new Map(tasks.map(t => [t.id, t.id]));
  const root = (id: string): string => (group.get(id) === id ? id : root(group.get(id)!));
  for (let i = 0; i < tasks.length; i++) for (let j = i + 1; j < tasks.length; j++) {
    const a = tasks[i]!, b = tasks[j]!;
    if (!anyOverlap(writes(a), writes(b)) || reaches(a.id, b.id) || reaches(b.id, a.id)) continue;
    if (weight.get(a.id)! <= SMALL_WEIGHT && weight.get(b.id)! <= SMALL_WEIGHT) {
      group.set(root(b.id), root(a.id));
      notes.push(`${a.id}+${b.id}: small tasks writing the same files share one worker`);
    } else {
      deps.get(b.id)!.add(a.id);
      notes.push(`${b.id} runs after ${a.id}: both write the same files`);
    }
  }
  const related = (a: string[], b: string[]) => a.some(x => b.some(y => reaches(x, y) || reaches(y, x)));
  const total = [...weight.values()].reduce((s, w) => s + w, 0);
  const w = (g: string[]) => g.reduce((s, id) => s + weight.get(id)!, 0);
  const sorted = (g: string[]) => [...g].sort((a, b) => order.get(a)! - order.get(b)!);
  const topo = (ids: string[]) => { // dependency order, stable by candidate order
    const out: string[] = [];
    const left = sorted(ids);
    while (left.length) {
      const i = left.findIndex(id => ![...deps.get(id)!].some(d => left.includes(d)));
      out.push(...left.splice(i < 0 ? 0 : i, 1));
    }
    return out;
  };
  const bundleDeps = (gs: string[][]) => gs.map(g => gs.map((h, j) => (h !== g && g.some(id => [...deps.get(id)!].some(d => h.includes(d))) ? j : -1)).filter(j => j >= 0));
  const allIds = tasks.map(t => t.id);
  const single = (reason: string, note?: string): PlanResult => (note && notes.push(note), build([allIds], "single", reason));

  // Uncertainty is conservative: a task with no file information cannot be placed safely beside others.
  const blind = tasks.filter(t => !writes(t).length && !(t.reads ?? []).length);
  if (blind.length && tasks.length > 1) return single(`${blind.map(t => t.id).join(", ")} name no files, so independence is unknown`, `${blind.map(t => t.id).join(", ")}: no file information, running everything as one worker`);

  let groups: string[][] = [];
  for (const t of tasks) {
    const r = root(t.id);
    const g = groups.find(x => root(x[0]!) === r);
    if (g) g.push(t.id);
    else groups.push([t.id]);
  }
  const cyclic = (gs: string[][]) => { // bundle graph must stay acyclic after merging
    const bd = bundleDeps(gs);
    const done = new Set<number>();
    while (done.size < gs.length) {
      const i = gs.findIndex((_, k) => !done.has(k) && bd[k]!.every(d => done.has(d)));
      if (i < 0) return true;
      done.add(i);
    }
    return false;
  };
  if (cyclic(groups)) return single("merging same-file tasks made their order circular", "bundle order was circular, running everything as one worker");

  // Light independent bundles join the largest compatible one, so small tickets do not become small workers.
  for (let moved = true; moved && groups.length > 1;) {
    moved = false;
    const light = [...groups].sort((a, b) => w(a) - w(b)).find(g => w(g) < MIN_PARALLEL_WEIGHT && groups.some(h => h !== g && !related(g, h)));
    if (!light) break;
    const target = groups.filter(h => h !== light && !related(light, h)).sort((a, b) => w(b) - w(a))[0];
    target!.push(...light);
    groups = groups.filter(g => g !== light);
    moved = true;
  }

  // Estimated finish in work units. single = total; parallel = critical path + a cost per extra worker + a cost per cross-bundle tie.
  const couplings = (gs: string[][]) => {
    const bd = bundleDeps(gs);
    const names = gs.map(g => new Set(g.flatMap(id => byId.get(id)!.shared ?? [])));
    let n = bd.reduce((s, d) => s + d.length, 0); // dependency edges
    gs.forEach((g, i) => {
      for (let j = i + 1; j < gs.length; j++) n += [...names[i]!].filter(x => names[j]!.has(x)).length; // a shared file both name
      n += new Set(g.flatMap(id => [...deps.get(id)!]).filter(d => !g.includes(d) && byId.get(d)!.contract)).size; // a contract this bundle consumes
    });
    return n;
  };
  const evaluate = (gs: string[][]) => {
    const bd = bundleDeps(gs);
    const cp: (number | undefined)[] = [];
    const path = (i: number): number => (cp[i] ??= w(gs[i]!) + Math.max(0, ...bd[i]!.map(path)));
    const critical = Math.max(...gs.map((_, i) => path(i)));
    const ties = couplings(gs);
    const par = critical + COORDINATION_COST * (gs.length - 1) + INTEGRATION_COST * ties;
    return { par, text: `total ${total}, critical path ${critical}, ${gs.length} workers, ${ties} couplings: parallel finish ${par} vs single ${total}` };
  };
  let last = "";
  for (;;) {
    if (groups.length === 1) {
      const delegate = w(groups[0]!) >= DELEGATE_MIN_WEIGHT && total > SINGLE_TOTAL_MAX;
      const why = delegate ? `one self-contained unit of weight ${w(groups[0]!)}, run by one worker` : `total weight ${total} is small or coupled, delegating costs more than doing it`;
      return build(groups, delegate ? "delegate" : "single", last ? `${last}${delegate ? "; one worker" : ""}` : why);
    }
    if (total <= SINGLE_TOTAL_MAX) return build([allIds], "single", `total weight ${total} is at most ${SINGLE_TOTAL_MAX}, delegating costs more than doing it`);
    const ev = evaluate(groups);
    const light = groups.filter(g => w(g) < MIN_PARALLEL_WEIGHT);
    if (ev.par < total && !light.length) return build(groups, bundleDeps(groups).some(d => d.length) ? "dag" : "parallel", `${ev.text}: parallel`);
    last = `${ev.text}: ${light.length ? "a bundle is too light" : "not clearly faster"}`;
    // merge the most coupled pair (lightest first when a bundle is too light); a merge may not make the bundle order circular
    const lightest = [...groups].sort((a, b) => w(a) - w(b))[0]!;
    const pairs = groups.flatMap((g, i) => groups.slice(i + 1).map(h => [g, h] as const)).filter(([g, h]) => !cyclic([...groups.filter(x => x !== g && x !== h), [...g, ...h]]));
    const pool = light.length ? pairs.filter(p => p.includes(lightest)) : pairs;
    const [x, y] = ([...(pool.length ? pool : pairs)].sort((p, q) => couplings([q[0], q[1]]) - couplings([p[0], p[1]]) || w([...p[0], ...p[1]]) - w([...q[0], ...q[1]]))[0] ?? []);
    if (!x || !y) return build([allIds], "single", `${last}; no safe merge, one worker`);
    groups = [...groups.filter(g => g !== x && g !== y), [...x, ...y]];
    notes.push(`${x.join("+")} and ${y.join("+")} merged into one worker: ${light.length ? "bundle too light" : "parallel finish not clearly below single"}`);
  }

  function handoffFor(ts: Candidate[]): Handoff {
    const tasks = ts.map(t => ({ id: t.id, title: t.title, requirement: t.requirement, files: [...new Set([...(t.reads ?? []), ...writes(t)])], ...(t.contract && { contract: t.contract }) }));
    const lines = ["Do this work yourself: the plan found it small or tightly coupled, so no worker was started."];
    if (opts.shared) lines.push(`Shared constraints:\n${opts.shared}`);
    tasks.forEach((t, k) => lines.push([`Task ${k + 1} of ${tasks.length}: ${t.id} (${t.title})`, `Requirement (verbatim):\n${t.requirement}`, ...(t.contract ? [`Contract (exact, do not rename anything):\n${t.contract}`] : []), ...(t.files.length ? [`Files: ${t.files.join(", ")}`] : [])].join("\n")));
    if (opts.findings) lines.push(`Findings from reading the repository:\n${opts.findings}`);
    if (opts.requestFile) lines.push(`The complete original request is in ${opts.requestFile}; read it whenever a name, path or shape is unclear.`);
    return { text: lines.join("\n\n"), tasks };
  }

  function build(gs: string[][], given: Strategy, why: string): PlanResult {
    // one bundle: worth a worker only when heavy; otherwise the lead does it itself
    const direct = gs.length === 1 && w(gs[0]!) < DELEGATE_MIN_WEIGHT;
    const strategy: Strategy = direct ? "direct" : gs.length === 1 ? "delegate" : given;
    if (direct) why = `${why}; total ${total} is small or coupled: the lead does it itself, no worker adds value`;
    const bd = bundleDeps(gs);
    const usedIds = new Set(allIds);
    let n = 0;
    const ids = gs.map(g => { if (g.length === 1) return g[0]!; let id; do id = `b${++n}`; while (usedIds.has(id)); return id; });
    const locks = opts.locks ?? {};
    const pieces: Piece[] = [];
    const routing: PlanResult["routing"] = [];
    const difficulty = gs.map(g => top(g.map(id => byId.get(id)!.difficulty)));
    const risk = gs.map(g => top(g.map(id => byId.get(id)!.risk)));
    if (!direct) gs.forEach((g, i) => {
      const ts = topo(g).map(id => byId.get(id)!);
      const files = [...new Set(ts.flatMap(writes))];
      const readOnly = !files.length;
      const body = ts.map((t, k) => (ts.length > 1 ? `Step ${k + 1} (${t.title}): ` : "") + t.requirement).join("\n\n");
      const done = ts.map(t => t.done ?? t.deliverable).filter(Boolean).join("; ");
      const contract = [...new Set(ts.map(t => t.contract).filter(Boolean))].join("\n\n");
      const lines = [...(opts.shared ? [opts.shared] : []), `Your part of the request (verbatim):\n${body}`];
      if (contract) lines.push(`Contract (exact, do not rename anything):\n${contract}`);
      // the planner already read the repository: pass what it found (shared and for this task) so the worker does not explore it again
      const shared = opts.findings ? cutAtLine(opts.findings, SHARED_FINDINGS) : "";
      const own = ts.map(t => t.findings).filter(Boolean).join("\n");
      const reads = [...new Set(ts.flatMap(t => t.reads ?? []))].filter(f => !files.includes(f));
      const unverified = ts.map(t => t.unverified).filter(Boolean).join("\n");
      if (shared || own || reads.length || unverified) {
        lines.push([
          "Planner findings: use them first and do not explore the repository again; read the files and check the facts your change needs.",
          ...(shared ? [`Shared by all tasks:\n${shared}`] : []),
          ...(own ? [`For your task:\n${own}`] : []),
          ...(reads.length ? [`Files to read (not edit): ${reads.join(", ")}`] : []),
          ...(unverified ? [`Not verified by the planner (check before relying on it):\n${unverified}`] : []),
        ].join("\n"));
      }
      const criteria = topo(g).flatMap(id => members.get(id) ?? [id]).flatMap(id => criteriaOf(inputById.get(id)!));
      if (criteria.length) lines.push(`Done when: ${criteria.map(c => `${c.text} [${c.id}]`).join("; ")}\nFor each check you run set checks[].criterion to that [id], checks[].state to pass, fail, not-run or env-blocked, and checks[].note to the reason when it is not pass.`);
      else if (done) lines.push(`Done when: ${done}`);
      lines.push(readOnly ? "Report findings only; leave all files as they are." : `Edit only these files: ${files.join(", ")}`);
      const query = `${body} ${files.join(" ")}`;
      const skill = rank(opts.catalog?.skills, query)[0];
      const servers = rank(opts.catalog?.servers, query).slice(0, MAX_SERVERS);
      if (skill) lines.push(`Skill to use: ${skill}`);
      if (servers.length) lines.push(`MCP servers: ${servers.join(", ")}`);
      if (opts.requestFile) lines.push(`The complete original request is in ${opts.requestFile}; read it whenever a name, path or shape here is unclear instead of guessing.`);
      const agentType = readOnly ? "jev-explorer" : "jev-builder";
      const r = routeModel({ agent: agentType, prompt: body, readOnly, explicitModel: locks.model, explicitEffort: locks.effort, env: {} });
      // the bundle is as hard as its hardest member: high difficulty or risk raises a builder's effort, both high also its model
      const hi = (x?: Level) => x === "high";
      if (!readOnly && (hi(difficulty[i]) || hi(risk[i]))) {
        if (!locks.effort && !r.effort) r.effort = "high";
        if (!locks.model && !r.model && hi(difficulty[i]) && hi(risk[i])) r.model = "opus";
      }
      pieces.push({
        id: ids[i]!, title: ts.map(t => t.title).join(" + "), prompt: lines.join("\n\n"), agentType,
        ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }),
        readOnly, files, dependsOn: bd[i]!.map(j => ids[j]!), ...(criteria.length && { criteria }),
      });
      routing.push({ id: ids[i]!, ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }), reason: r.reason });
    });
    const handoff = direct ? handoffFor(topo(gs[0]!).map(id => byId.get(id)!)) : undefined;
    return { strategy, candidateStrategy, reason: why, ...(handoff && { handoff }), bundles: gs.map((g, i) => ({ id: ids[i]!, taskIds: topo(g).flatMap(id => members.get(id) ?? [id]), weight: w(g), ...(difficulty[i] && { difficulty: difficulty[i] }), ...(risk[i] && { risk: risk[i] }) })), pieces, routing, notes };
  }
}

/** One bounded retry: only a capability or implementation failure on the first attempt, one tier up for builders. */
export function recoveryFor(input: { text: string; agentType: string; attempts: number; locks?: { model?: string; effort?: string } }): { retry: boolean; model?: string; effort?: string; reason: string } {
  const kind = classifyFailure(input.text);
  if (input.attempts >= 1) return { retry: false, reason: `already retried once (${kind})` };
  if (kind !== "capability" && kind !== "implementation") return { retry: false, reason: `${kind} failure: a stronger model or retry would not help` };
  const l = input.locks ?? {};
  const r = routeModel({ agent: input.agentType, prompt: "", failStreak: 1, explicitModel: l.model, explicitEffort: l.effort, env: {} });
  return { retry: true, ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }), reason: `${kind} failure: one retry${r.model ? ` on ${r.model}` : ""}` };
}

type Row = { id: string; status: string; checks?: unknown[]; result?: string; reason?: string; contract?: string };
const STATES: CheckState[] = ["pass", "fail", "not-run", "env-blocked"];
/** Joins each piece's criteria to the checks its worker reported (checks[].criterion). Pure: runs nothing, asks no agent. */
export function summarizeVerification(pieces: Piece[], rows: Row[]): Verification {
  const unverified: Verification["unverified"] = [];
  const clean = new Set<string>(); // rows with every criterion passed
  for (const p of pieces) {
    const row = rows.find(r => r.id === p.id);
    let ok = !!row && row.status === "ok";
    // a row that did not finish ok: failed (env when the text says so) or held / unknown / missing = not run
    const rowState: Exclude<CheckState, "pass"> = row?.status === "failed" ? (classifyFailure(`${row.result ?? ""} ${row.reason ?? ""}`) === "env" ? "env-blocked" : "fail") : "not-run";
    for (const c of p.criteria ?? []) {
      const own = (row?.checks ?? []).filter((k): k is Record<string, unknown> => isObj(k) && k.criterion === c.id);
      const stateOf = (k: Record<string, unknown>): CheckState => oneOf(k.state, STATES) ?? (k.pass === true ? "pass" : classifyFailure(String(k.note ?? "")) === "env" ? "env-blocked" : "fail");
      let state: CheckState;
      if (!row || row.status !== "ok") state = rowState;
      else if (!own.length) state = "not-run";
      else { const all = own.map(stateOf); state = (["fail", "env-blocked", "not-run"] as const).find(x => all.includes(x)) ?? "pass"; }
      if (state !== "pass") { ok = false; unverified.push({ task: p.id, id: c.id, criterion: c.text, state }); }
    }
    // without criteria a failed or unfinished row would leave the lead nothing to look at, so the task itself is listed
    if (!ok && !(p.criteria ?? []).length) unverified.push({ task: p.id, id: p.id, criterion: `${p.title}: ${(row?.reason ?? row?.result ?? "no result").slice(0, 160)}`, state: rowState });
    if (ok) clean.add(p.id);
  }
  const interfaces: Verification["interfaces"] = [];
  for (const q of pieces) for (const d of q.dependsOn) {
    const contract = rows.find(r => r.id === d)?.contract;
    if (contract && !(clean.has(d) && clean.has(q.id))) interfaces.push({ from: d, to: q.id, contract });
  }
  return { unverified, interfaces };
}
