// Pure planning core bundled into workflows/jev-fanout.js: no Node API, no clock, no randomness.
import { classifyFailure, routeModel } from "./claude-model-route.ts";

export type Size = "small" | "medium" | "large";
export type Level = "low" | "medium" | "high";
export type Candidate = { id: string; title: string; requirement: string; reads?: string[]; writes?: string[]; dependsOn?: string[]; shared?: string[]; size?: Size; difficulty?: Level; risk?: Level; deliverable?: string; done?: string };
export type Piece = { id: string; title: string; prompt: string; agentType: "jev-builder" | "jev-explorer"; model?: "haiku" | "sonnet" | "opus"; effort?: "low" | "medium" | "high" | "xhigh" | "max"; readOnly: boolean; files: string[]; dependsOn: string[] };
export type Strategy = "single" | "delegate" | "parallel" | "dag";
export type Catalog = { skills?: Record<string, string>; servers?: Record<string, string> };
export type PlanOptions = { request: string; locks?: { model?: string; effort?: string }; catalog?: Catalog };
export type PlanResult = { strategy: Strategy; candidateStrategy: Strategy; reason: string; bundles: { id: string; taskIds: string[]; weight: number }[]; pieces: Piece[]; routing: { id: string; model?: string; effort?: string; reason: string }[]; notes: string[] };

// Heuristic starting points, none is a hard rule.
const WEIGHT: Record<Size, number> = { small: 1, medium: 3, large: 8 }; // work units per declared size
const SMALL_WEIGHT = 1; // at or below this a task counts as small (mergeable when it overlaps another)
const MIN_PARALLEL_WEIGHT = 3; // a bundle lighter than this is not worth its own worker
const DELEGATE_MIN_WEIGHT = 8; // a lone bundle at or above this is worth delegating
const SINGLE_TOTAL_MAX = 4; // total work at or below this: one worker, delegation costs more
const COORDINATION_COST = 2; // work units each extra worker costs in briefing and merging
const LARGE_TEXT = 700; // requirement chars suggesting a large task when size is missing
const SMALL_TEXT = 200; // requirement chars below which a task looks small when size is missing
const LARGE_WRITES = 6; // writes count suggesting a large task when size is missing
const SMALL_WRITES = 2;
const MIN_RANK_SCORE = 2; // distinct shared words needed before a skill or server line is added
const MAX_SERVERS = 2;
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
        },
        required: ["id", "title", "requirement"],
      },
    },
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

export function normalizeCandidates(raw: unknown): { ok: true; tasks: Candidate[]; notes: string[] } | { ok: false; error: string } {
  const list = Array.isArray(raw) ? raw : isObj(raw) && Array.isArray(raw.tasks) ? raw.tasks : null;
  if (!list) return { ok: false, error: "expected {tasks:[...]} or an array of candidates" };
  const notes: string[] = [];
  const tasks: Candidate[] = [];
  const used = new Set<string>();
  const idMap = new Map<string, string>(); // given id -> final id (first holder wins)
  const rawDeps: string[][] = [];
  list.forEach((item, i) => {
    const requirement = isObj(item) ? str(item.requirement) : undefined;
    if (!isObj(item) || !requirement) return void notes.push(`dropped candidate ${i + 1}: no requirement text`);
    const given = str(item.id);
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
        const n = typeof p === "string" ? normPath(p) : null;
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
      deliverable: str(item.deliverable), done: str(item.done),
    }));
  });
  if (!tasks.length) return { ok: false, error: "no usable candidate tasks" };
  tasks.forEach((t, i) => {
    const deps: string[] = [];
    for (const d of rawDeps[i] ?? []) {
      const to = idMap.get(d);
      if (!to || to === t.id) notes.push(`${t.id}: dependsOn ${JSON.stringify(d)} dropped (${to ? "self" : "unknown id"})`);
      else if (!deps.includes(to)) deps.push(to);
    }
    t.dependsOn = deps;
  });
  // Break cycles: a depth-first walk drops the edge that closes a loop.
  const state = new Map<string, number>();
  const byId = new Map(tasks.map(t => [t.id, t]));
  const visit = (id: string) => {
    state.set(id, 1);
    const t = byId.get(id)!;
    for (const d of t.dependsOn!) {
      if (state.get(d) === 1) {
        t.dependsOn = t.dependsOn!.filter(x => x !== d);
        notes.push(`${id}: dependsOn ${d} dropped to break a cycle`);
      } else if (!state.has(d)) visit(d);
    }
    state.set(id, 2);
  };
  tasks.forEach(t => state.has(t.id) || visit(t.id));
  for (const t of tasks) for (const k of ["reads", "writes", "shared"] as const) if (t[k] && !t[k]!.length) delete t[k];
  return { ok: true, tasks, notes };
}

function weightOf(t: Candidate): number {
  if (t.size) return WEIGHT[t.size];
  const w = t.writes?.length ?? 0;
  if (t.requirement.length > LARGE_TEXT || w >= LARGE_WRITES) return WEIGHT.large;
  if (t.requirement.length < SMALL_TEXT && w <= SMALL_WRITES) return WEIGHT.small;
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

export function planRequest(tasks: Candidate[], opts: PlanOptions): PlanResult {
  const notes: string[] = [];
  const byId = new Map(tasks.map(t => [t.id, t]));
  const order = new Map(tasks.map((t, i) => [t.id, i]));
  const weight = new Map(tasks.map(t => [t.id, weightOf(t)]));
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

  let reason = "";
  for (;;) {
    const bd = bundleDeps(groups);
    const ws = groups.map(w);
    if (groups.length === 1) {
      const delegate = ws[0]! >= DELEGATE_MIN_WEIGHT && total > SINGLE_TOTAL_MAX;
      return build(groups, delegate ? "delegate" : "single", delegate ? `one self-contained unit of weight ${ws[0]}, run by one worker` : `total weight ${total} is small or coupled, delegating costs more than doing it`);
    }
    if (total <= SINGLE_TOTAL_MAX) return build([allIds], "single", `total weight ${total} is at most ${SINGLE_TOTAL_MAX}, delegating costs more than doing it`);
    if (bd.some(d => d.length)) { reason = `bundles weigh ${ws.join("/")} with dependencies, independent ones run together`; break; }
    const gain = total - Math.max(...ws);
    if (gain > COORDINATION_COST * (groups.length - 1) && ws.every(x => x >= MIN_PARALLEL_WEIGHT)) { reason = `${groups.length} independent bundles weigh ${ws.join("/")}, ${gain} units run beside the heaviest`; break; }
    const lightest = [...groups].sort((a, b) => w(a) - w(b))[0]!;
    const rest = groups.filter(g => g !== lightest);
    rest.sort((a, b) => w(b) - w(a))[0]!.push(...lightest);
    groups = rest;
    notes.push("parallel gain below coordination cost: lightest bundle merged into another");
  }
  return build(groups, groups.some((_, i) => bundleDeps(groups)[i]!.length) ? "dag" : "parallel", reason);

  function build(gs: string[][], strategy: Strategy, why: string): PlanResult {
    const bd = bundleDeps(gs);
    const usedIds = new Set(allIds);
    let n = 0;
    const ids = gs.map(g => { if (g.length === 1) return g[0]!; let id; do id = `b${++n}`; while (usedIds.has(id)); return id; });
    const locks = opts.locks ?? {};
    const pieces: Piece[] = [];
    const routing: PlanResult["routing"] = [];
    gs.forEach((g, i) => {
      const ts = topo(g).map(id => byId.get(id)!);
      const files = [...new Set(ts.flatMap(writes))];
      const readOnly = !files.length;
      const body = ts.map((t, k) => (ts.length > 1 ? `Step ${k + 1} (${t.title}): ` : "") + t.requirement).join("\n\n");
      const done = ts.map(t => t.done ?? t.deliverable).filter(Boolean).join("; ");
      const lines = [body];
      if (done) lines.push(`Done when: ${done}`);
      lines.push(readOnly ? "Report findings only; leave all files as they are." : `Edit only these files: ${files.join(", ")}`);
      const query = `${body} ${files.join(" ")}`;
      const skill = rank(opts.catalog?.skills, query)[0];
      const servers = rank(opts.catalog?.servers, query).slice(0, MAX_SERVERS);
      if (skill) lines.push(`Skill to use: ${skill}`);
      if (servers.length) lines.push(`MCP servers: ${servers.join(", ")}`);
      const agentType = readOnly ? "jev-explorer" : "jev-builder";
      const r = routeModel({ agent: agentType, prompt: body, readOnly, explicitModel: locks.model, explicitEffort: locks.effort, env: {} });
      pieces.push({
        id: ids[i]!, title: ts.map(t => t.title).join(" + "), prompt: lines.join("\n\n"), agentType,
        ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }),
        readOnly, files, dependsOn: bd[i]!.map(j => ids[j]!),
      });
      routing.push({ id: ids[i]!, ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }), reason: r.reason });
    });
    return { strategy, candidateStrategy, reason: why, bundles: gs.map((g, i) => ({ id: ids[i]!, taskIds: topo(g), weight: w(g) })), pieces, routing, notes };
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
