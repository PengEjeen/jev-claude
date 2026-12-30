// Pure planning core bundled into workflows/jev-fanout.js: no Node API, no clock, no randomness.
import { classifyFailure, routeModel } from "./claude-model-route.ts";

export type Size = "small" | "medium" | "large";
export type Level = "low" | "medium" | "high";
export type Kind = "code" | "bug" | "other";
/** Why a task is worth test-driven development; ordinary code has none. */
const TDD_REASONS = ["money", "auth", "security", "data-deletion", "data-migration", "user-request"] as const;
/** A catalog key the planner picked and its one-line reason; without a reason the pick is dropped. */
export type Pick = { key: string; reason?: string };
export type Candidate = { id: string; title: string; refs?: string[]; requirement?: string; reads?: string[]; writes?: string[]; dependsOn?: string[]; shared?: string[]; size?: Size; difficulty?: Level; risk?: Level; feature?: string; contract?: string; findings?: string; unverified?: string; kind?: Kind; tdd?: (typeof TDD_REASONS)[number]; sensitive?: boolean; skills?: Pick[]; mcp?: Pick };
export type Piece = { id: string; title: string; prompt: string; agentType: "jev-builder" | "jev-explorer"; model?: "haiku" | "sonnet" | "opus"; effort?: "low" | "medium" | "high" | "xhigh" | "max"; readOnly: boolean; files: string[]; dependsOn: string[]; criteria?: Criterion[]; skills?: Skills; mcp?: string };
/** role: preloaded by the agent definition; policy: from the Superpowers delegation rule; extra: picked by the planner for this work. */
export type Skills = { role?: string[]; policy?: string[]; extra?: string[] };
/** One done criterion with a stable id (`<task id>.<n>`); bundles keep their member tasks' ids. */
export type Criterion = { id: string; text: string };
export type CheckState = "pass" | "fail" | "not-run" | "env-blocked";
/** What the lead still has to settle: only criteria that are not "pass", and producer/consumer pairs whose contract is not yet confirmed. assumptions: gaps of the request the workers filled, for the user to confirm; nothing to check. */
export type Verification = { unverified: { task: string; id: string; criterion: string; state: Exclude<CheckState, "pass">; note?: string }[]; interfaces: { from: string; to: string; contract?: string }[]; assumptions: { task: string; assumption: string }[] };
export type Strategy = "single" | "direct" | "delegate" | "parallel" | "dag";
/** One command the planner found (full suite or dependency install); cwd is repo-relative, left out for the root. scoped: the same check on named files only, equal to cmd when it cannot be narrowed. */
export type SuiteCommand = { cmd: string; cwd?: string; kind?: (typeof SUITE_KINDS)[number]; scoped?: string };
const SUITE_KINDS = ["test", "build", "typecheck", "lint"] as const;
export type Catalog = { skills?: Record<string, string>; servers?: Record<string, string> };
export type PlanOptions = { request: string; common?: string[]; requestEnd?: number; fileLines?: number; requestFile?: string; findings?: string; locks?: { model?: string; effort?: string }; catalog?: Catalog };
/** What the lead needs to do a "direct" plan itself: no worker ran. */
export type Handoff = { text: string; tasks: { id: string; title: string; requirement: string; files: string[]; contract?: string; skills?: string[]; mcp?: string }[] };
export type PlanResult = { strategy: Strategy; candidateStrategy: Strategy; reason: string; bundles: { id: string; taskIds: string[]; weight: number; difficulty?: Level; risk?: Level }[]; pieces: Piece[]; routing: { id: string; model?: string; effort?: string; reason: string; skills?: Skills; mcp?: string; reasons?: Record<string, string> }[]; notes: string[]; handoff?: Handoff };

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
const SHARED_FINDINGS = 1500; // shared findings given to every worker beside its own task findings, cut at a line end
const cutAtLine = (s: string, max: number) => { if (s.length <= max) return s; const c = s.slice(0, max); const i = c.lastIndexOf("\n"); return `${(i > max / 2 ? c.slice(0, i) : c).trimEnd()}\n[cut: the full findings are in the request file or the plan]`; };
const MAX_ID = 40;
const MAX_REASON = 200;

/** The skill jev-builder's definition preloads (`skills:` in its frontmatter). */
export const ROLE_SKILLS = ["ponytail:ponytail"];
// rules/superpowers.md, "Every delegation states": bug fixes get DEBUGGING, only tasks the planner marked get TDD.
const TDD = "superpowers:test-driven-development";
const DEBUGGING = "superpowers:systematic-debugging";
// The same rules keep design, planning, dispatch, review requests and worktrees with the lead, and name the skills not to use beside Superpowers.
const LEAD_ONLY = /^(?:superpowers:(?:brainstorming|writing-plans|executing-plans|dispatching-parallel-agents|subagent-driven-development|requesting-code-review|using-git-worktrees|finishing-a-development-branch|using-superpowers)|ecc:(?:plan|tdd-workflow))$/;
/** Whether the planner may pick this skill as an extra: not one a worker has anyway, not a lead-only one. */
export const isExtraSkill = (id: string) => !ROLE_SKILLS.includes(id) && id !== TDD && id !== DEBUGGING && !LEAD_ONLY.test(id);
/** A catalog key: the name and a checksum of it (FNV-1a). The sandbox cannot read the catalog file, so the checksum is how it tells a copied key from a made-up name. */
export function catalogKey(id: string): string {
  let h = 0x811c9dc5;
  for (const c of id) h = Math.imul(h ^ c.codePointAt(0)!, 0x01000193) >>> 0;
  return `${id}#${h.toString(36)}`;
}
/** The generated definition that is `agent` plus one MCP server (`server` is its tool prefix, "mcp__name"). */
export const mcpAgentType = (agent: string, server: string) => `${agent}-${server}`;

const LEVEL = { type: "string", enum: ["low", "medium", "high"] };
const PATHS = { type: "array", items: { type: "string" } };
const PICK = { type: "object", properties: { key: { type: "string", description: "key from the catalog, copied exactly" }, reason: { type: "string", description: "one line: what in this task needs it; without a reason it is dropped" } }, required: ["key", "reason"] };
export const CANDIDATE_SCHEMA = {
  type: "object",
  properties: {
    tasks: {
      type: "array",
      items: {
        type: "object",
        properties: {
          id: { type: "string" }, title: { type: "string" },
          refs: { ...PATHS, description: "where this task's part is in the request: line ranges of the request file such as \"12-20\", or exact headings of an inline request; never the text itself" },
          requirement: { type: "string", description: "short, and only what the referenced text does not say in one place: an interpretation, the boundary to another task, a constraint from elsewhere in the request; normally left out" },
          reads: PATHS, writes: PATHS, dependsOn: PATHS, shared: PATHS,
          size: { type: "string", enum: ["small", "medium", "large"] }, difficulty: LEVEL, risk: LEVEL,
          feature: { type: "string" }, contract: { type: "string" },
          findings: { type: "string", description: "at most 5 pointers, one line each: file, symbol, why; nothing the worker sees at once in the files it must read" },
          unverified: { type: "string", description: "what you did not check or could not confirm and the worker must verify before relying on it; leave out when there is nothing" },
          kind: { type: "string", enum: ["code", "bug", "other"], description: "bug: fix wrong behaviour; code: any other change of program code; other: documents, configuration, reading" },
          tdd: { type: "string", enum: [...TDD_REASONS], description: "why this task needs test-driven development; leave out for ordinary code, also when it only checks permissions or adds a new table" },
          sensitive: { type: "boolean", description: "true when the task changes authentication or permissions, money, data deletion or a database migration; otherwise leave out" },
          skills: { type: "array", items: PICK, description: "extra skills from the catalog this task clearly needs; normally left out" },
          mcp: { ...PICK, description: "the one MCP server from the catalog, only when this task needs an external service or the user names the server; normally left out" },
        },
        required: ["id", "title", "refs"],
      },
    },
    findings: { type: "string", description: "what you learned reading the repository that the person doing the work needs: where the code lives, conventions to follow, interfaces to reuse, pitfalls; short, facts only" },
    fullSuite: { type: "array", description: "the repository's full-suite commands (tests, plus type check and build where the project has them), each confirmed in the repository; [] when there is none", items: { type: "object", properties: { cmd: { type: "string", description: "one plain command" }, cwd: { type: "string", description: "repository-relative directory it runs in; leave out for the root" }, kind: { type: "string", enum: [...SUITE_KINDS] }, scoped: { type: "string", description: "test commands: the form that runs only named test files; the same as cmd when it cannot be narrowed" } }, required: ["cmd"] } },
    install: { type: "array", description: "only when a manifest exists and its installed dependencies are missing: the install command, one per such directory; otherwise leave out", items: { type: "object", properties: { cmd: { type: "string" }, cwd: { type: "string" } }, required: ["cmd"] } },
    common: { ...PATHS, description: "references, written like refs, to the parts of the request that apply to every task" },
    fileLines: { type: "integer", description: "request file only: its last line number" },
    requestEnd: { type: "integer", description: "request file only: the last line of the request itself, before any list of attached files or context section" },
    root: { type: "string" }, // repository root as an absolute path, so absolute task paths can be made relative
  },
  required: ["tasks"],
};

const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const str = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : undefined);
// exactOptionalPropertyTypes: drop undefined fields.
const clean = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined)) as Candidate;
const pick = (v: unknown): Pick | undefined => {
  const key = str(isObj(v) ? v.key : v), reason = isObj(v) ? str(v.reason) : undefined;
  return key ? { key, ...(reason && { reason }) } : undefined;
};
const count = (v: unknown) => (Number.isInteger(v) && (v as number) > 0 ? (v as number) : undefined);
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

export function normalizeCandidates(raw: unknown): { ok: true; tasks: Candidate[]; notes: string[]; common?: string[]; requestEnd?: number; fileLines?: number; findings?: string; fullSuite?: SuiteCommand[]; install?: SuiteCommand[]; root?: string; runFullSuite?: true } | { ok: false; error: string[] } {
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
    // a task without a usable reference still runs: its worker gets the whole request
    if (!isObj(item) || !(str(item.title) || str(item.requirement) || (Array.isArray(item.refs) && item.refs.length))) return void notes.push(`dropped candidate ${i + 1}: no title, reference or requirement`);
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
      id, title: str(item.title) ?? id, refs: Array.isArray(item.refs) ? item.refs.map(String) : undefined, requirement: str(item.requirement),
      reads: paths("reads"), writes: paths("writes"), shared: paths("shared"),
      size: oneOf(item.size, ["small", "medium", "large"]), difficulty: oneOf(item.difficulty, ["low", "medium", "high"]), risk: oneOf(item.risk, ["low", "medium", "high"]),
      feature: str(item.feature), contract: str(item.contract), findings: str(item.findings), unverified: str(item.unverified),
      kind: oneOf(item.kind, ["code", "bug", "other"]), tdd: oneOf(item.tdd, TDD_REASONS), sensitive: item.sensitive === true || undefined, skills: Array.isArray(item.skills) ? item.skills.flatMap(s => pick(s) ?? []) : undefined, mcp: pick(item.mcp),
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
  const common = isObj(raw) && Array.isArray(raw.common) && raw.common.length ? raw.common.map(String) : undefined;
  const requestEnd = isObj(raw) ? count(raw.requestEnd) : undefined;
  const fileLines = isObj(raw) ? count(raw.fileLines) : undefined;
  const findings = isObj(raw) ? str(raw.findings) : undefined;
  // agents run these, so only a single plain command in a directory inside the repository gets through
  const commands = (key: "fullSuite" | "install") => {
    const given = isObj(raw) && Array.isArray(raw[key]) ? raw[key] as unknown[] : undefined;
    const out = given?.flatMap((c): SuiteCommand[] => {
      const cmd = isObj(c) ? str(c.cmd) : undefined;
      const dir = isObj(c) ? str(c.cwd) : undefined;
      const cwd = dir ? normPath(rel(dir)) : ".";
      if (!isObj(c) || !cmd || cwd === null || /[;&|<>`${}\r\n]/.test(cmd)) { notes.push(`${key === "install" ? "install" : "full-suite"} command ${JSON.stringify(c)} rejected`); return []; }
      const kind = oneOf(c.kind, SUITE_KINDS), scoped = str(c.scoped);
      return [{ cmd, ...(cwd !== "." && { cwd }), ...(kind && { kind }), ...(scoped && !/[\r\n]/.test(scoped) && { scoped: scoped.slice(0, MAX_REASON) }) }];
    });
    return { out, none: !given?.length };
  };
  const suite = commands("fullSuite"), install = commands("install").out;
  // all rejected: leave the field out, so the lead looks for the suite instead of reporting that there is none
  // a change of access, money or data gets the full suite within the request, not only before the push
  const runFullSuite = tasks.some(t => t.sensitive || (t.tdd && t.tdd !== "user-request"));
  return { ok: true, tasks, notes, ...(runFullSuite && { runFullSuite }), ...(common && { common }), ...(requestEnd && { requestEnd }), ...(fileLines && { fileLines }), ...(findings && { findings }), ...(suite.out && (suite.out.length || suite.none) && { fullSuite: suite.out }), ...(install?.length && { install }), ...(root.startsWith("/") && { root }) };
}

/**
 * Each command as the one string an agent runs: `cd <dir> && <cmd>`. The absolute directory is used only when the
 * request file's checkout is the planner's root; otherwise the directory stays relative.
 */
export function renderSuite(list: SuiteCommand[], root?: string, requestFile?: string | null): SuiteCommand[] {
  const [base, inside] = requestFile?.split("/.jev/requests/") ?? [];
  const absolute = root && inside && base === root ? root : "";
  return list.map(({ cmd, cwd, kind, scoped }) => {
    const dir = absolute ? [absolute, cwd].filter(Boolean).join("/") : cwd ?? ".";
    const run = `cd '${dir.replaceAll("'", "'\\''")}' && ${cmd}`;
    return { cmd: run, ...(kind && { kind }), ...(scoped && { scoped: scoped === cmd ? run : scoped }) };
  });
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
      requirement: ordered.map(t => t.requirement).filter(Boolean).join("\n\n") || undefined,
      contract: uniq(ordered.map(t => t.contract)).join("\n\n") || undefined,
      findings: uniq(ordered.map(t => t.findings)).join("\n") || undefined,
      unverified: uniq(ordered.map(t => t.unverified)).join("\n") || undefined,
      reads: union("reads"), writes: union("writes"), shared: union("shared"),
      dependsOn: uniq(ordered.flatMap(t => t.dependsOn ?? [])).filter(d => !ids.has(d)),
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

type Span = [number, number]; // request lines, 1-based, both included
const union = (spans: Span[]) => [...spans].sort((a, b) => a[0] - b[0]).reduce<Span[]>((out, [a, b]) => {
  const last = out[out.length - 1];
  if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b);
  else out.push([a, b]);
  return out;
}, []);
const show = (spans: Span[]) => `lines ${spans.map(([a, b]) => (a === b ? `${a}` : `${a}-${b}`)).join(", ")}`;

/**
 * Resolves the planner's references against the request: line ranges of a request file, headings (their whole
 * section) of an inline request. A part that cannot be resolved means the whole request, never less of it.
 */
function requestParts(input: Candidate[], opts: PlanOptions) {
  const file = opts.requestFile;
  const lines = file ? [] : opts.request.split(/\r?\n/);
  const heads = new Map<number, number>(); // line -> heading level, outside code fences
  let fence = false;
  lines.forEach((l, i) => {
    if (/^\s*(?:```|~~~)/.test(l)) fence = !fence;
    const level = fence ? 0 : (/^ {0,3}(#{1,6})(?:\s|$)/.exec(l)?.[1]!.length ?? 0);
    if (level) heads.set(i + 1, level);
  });
  const max = opts.fileLines ?? opts.requestEnd;
  const spansOf = (ref: string): Span[] => {
    const want = ref.trim();
    if (file) {
      const m = /^(?:lines? )?(\d+)(?:\s*-\s*(\d+))?$/i.exec(want);
      const a = Number(m?.[1]), b = Number(m?.[2] ?? m?.[1]);
      return m && a >= 1 && b >= a && !(max && b > max) ? [[a, b]] : [];
    }
    return [...heads].flatMap(([n, level]): Span[] => {
      const l = lines[n - 1]!.trim();
      if (l !== want && l.replace(/^#+\s*/, "").replace(/\s+#+$/, "") !== want) return [];
      const next = [...heads].find(([m, other]) => m > n && other <= level);
      return [[n, next ? next[0] - 1 : lines.length]];
    });
  };
  const notes: string[] = [];
  const seen: { owner: string; span: Span }[] = [];
  const overlapping: string[] = [];
  /** The lines these references name, or null when one of them names nothing. */
  const resolveRefs = (owner: string, refs: string[]): Span[] | null => {
    const found = refs.map(ref => ({ ref, spans: spansOf(ref) }));
    for (const { spans } of found) for (const span of spans) {
      for (const o of seen) if (span[0] <= o.span[1] && o.span[0] <= span[1]) overlapping.push(`${o.owner} and ${owner} at ${show([[Math.max(span[0], o.span[0]), Math.min(span[1], o.span[1])]])}`);
      seen.push({ owner, span });
    }
    const bad = found.filter(f => !f.spans.length).map(f => JSON.stringify(f.ref));
    if (bad.length) notes.push(`${owner}: request reference ${bad.join(", ")} matches nothing, so ${owner === "common" ? "every worker" : "its worker"} gets the whole request`);
    return bad.length ? null : union(found.flatMap(f => f.spans));
  };
  const common = resolveRefs("common", opts.common ?? []);
  const own = new Map(input.map(t => {
    if (!t.refs?.length) notes.push(`${t.id}: no request reference, so its worker gets the whole request`);
    return [t.id, t.refs?.length ? resolveRefs(t.id, t.refs) : null] as const;
  }));
  if (overlapping.length) notes.push(`request references overlap (no text is lost): ${[...new Set(overlapping)].join("; ")}`);
  // Line coverage: what no reference names is told to every worker, so nothing disappears silently.
  const covered = union(seen.map(o => o.span));
  const unassigned: Span[] = [];
  const end = file ? (opts.requestEnd ?? 0) : lines.length;
  let open: Span | undefined;
  for (let n = 1; covered.length && n <= end; n++) {
    if (covered.some(([a, b]) => n >= a && n <= b)) open = undefined;
    else if (file || (lines[n - 1]!.trim() && !heads.has(n))) {
      if (open) open[1] = n;
      else unassigned.push((open = [n, n]));
    }
  }
  if (unassigned.length) notes.push(`request text not assigned to any task: ${show(unassigned)}`);
  const unchecked = !!file && !opts.requestEnd;
  if (unchecked) notes.push("the planner did not report where the request ends, so unassigned text could not be checked: workers read the whole request file");

  const cut = (spans: Span[]) => spans.map(([a, b]) => lines.slice(a - 1, b).join("\n").trim()).join("\n\n");
  const whole = (ts: Candidate[]) => unchecked || !common || ts.some(t => !own.get(t.id));
  return {
    notes,
    /** Where this task's part of the request is, when its references resolved. */
    where: (t: Candidate) => own.get(t.id) && (file ? `request ${show(own.get(t.id)!)}` : `request sections ${t.refs!.join(", ")}`),
    /** The request text the code itself holds for these tasks (none in request-file mode). */
    text: (ts: Candidate[]) => (file ? "" : whole(ts) ? opts.request : ts.map(t => cut(own.get(t.id)!)).join("\n\n")),
    /** What a worker (or the lead of a direct plan) is told about its part of the request. */
    block(ts: Candidate[], readOnly: boolean): string {
      const all = whole(ts);
      const out = [file
        ? `Before you ${readOnly ? "start" : "edit anything"}, read ${all ? "the whole request file" : "these lines of the request file"} ${file}. It is the request itself and the authority over the planner's notes.`
        : "Your part of the request, cut from it verbatim; it is the authority over the planner's notes."];
      if (!file && all) out.push(`The planner's references could not be relied on, so this is the whole request:\n${opts.request}`);
      ts.forEach((t, k) => {
        const part = [
          ...(all ? [] : [file ? `Your part: ${show(own.get(t.id)!)}` : cut(own.get(t.id)!)]),
          ...(t.requirement ? [`Planner's note: ${t.requirement}`] : []),
        ];
        if (part.length) out.push([...(ts.length > 1 ? [`Step ${k + 1} (${t.title}):`] : []), ...part].join("\n"));
      });
      if (!all && common?.length) out.push(file ? `Common to every task: ${show(common)}` : `Common to every task:\n${cut(common)}`);
      if (unassigned.length) out.push(`Not assigned to any task (read it too; do what in it concerns your part and name the rest in open):${file ? ` ${show(unassigned)}` : `\n${cut(unassigned)}`}`);
      return out.join("\n\n");
    },
  };
}

export function planRequest(input: Candidate[], opts: PlanOptions): PlanResult {
  const { tasks, weights, members } = mergeFeatures(input.map(t => ({ ...t })));
  const inputById = new Map(input.map(t => [t.id, t]));
  const request = requestParts(input, opts);
  const notes: string[] = [...request.notes];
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
      const why = delegate ? `one self-contained unit of weight ${w(groups[0]!)}, run by one worker` : `total weight ${total} is small or coupled: one unit`;
      return build(groups, delegate ? "delegate" : "single", last ? `${last}${delegate ? "; one worker" : ""}` : why);
    }
    if (total <= SINGLE_TOTAL_MAX) return build([allIds], "single", `total weight ${total} is at most ${SINGLE_TOTAL_MAX}, splitting costs more than one worker`);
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

  /** What the planner selected for these tasks and why; names it made up and picks without a reason are dropped. */
  function selected(ts: Candidate[]) {
    const reasons: Record<string, string> = {};
    const because = (t: Candidate, id: string, reason: string) => {
      const line = `${ts.length > 1 ? `${t.id}: ` : ""}${reason.replace(/\s+/g, " ").slice(0, MAX_REASON)}`;
      reasons[id] = reasons[id] ? `${reasons[id]}; ${line}` : line;
    };
    const known = (t: Candidate, picks: Pick[], cat: Record<string, string> | undefined, what: string) => picks.flatMap(({ key, reason }) => {
      const id = key.replace(/#[^#]*$/, "");
      const real = key === catalogKey(id) || Object.hasOwn(cat ?? {}, id);
      if (real && reason) { because(t, id, reason); return [id]; }
      notes.push(`${t.id}: ${real ? "" : "unknown "}${what} ${JSON.stringify(key)} dropped${real ? ": no reason given" : ""}`);
      return [];
    });
    for (const t of ts) if (t.tdd && t.writes?.length) because(t, TDD, t.tdd);
    return {
      extra: [...new Set(ts.flatMap(t => known(t, t.skills ?? [], opts.catalog?.skills, "skill")))].filter(isExtraSkill),
      servers: [...new Set(ts.flatMap(t => known(t, t.mcp ? [t.mcp] : [], opts.catalog?.servers, "MCP server")))],
      reasons,
    };
  }
  /** The planner's own tasks behind these (feature-merged) ones. */
  function origins(ids: string[]) { return ids.flatMap(id => members.get(id) ?? [id]).map(id => inputById.get(id)!); }

  function handoffFor(ts: Candidate[]): Handoff {
    const tasks = ts.map(t => {
      const { extra, servers, reasons } = selected(origins([t.id]));
      if (reasons[TDD]) extra.unshift(TDD);
      return { id: t.id, title: t.title, requirement: t.requirement ?? "", files: [...new Set([...(t.reads ?? []), ...writes(t)])], ...(t.contract && { contract: t.contract }), ...(extra.length && { skills: extra }), ...(servers[0] && { mcp: servers[0] }) };
    });
    const lines = ["Do this work yourself: the plan is a trivial one-file edit or changes no file, so no worker was started."];
    lines.push(request.block(origins(ts.map(t => t.id)), false));
    tasks.forEach((t, k) => lines.push([`Task ${k + 1} of ${tasks.length}: ${t.id} (${t.title})`, ...(t.contract ? [`Contract (exact, do not rename anything):\n${t.contract}`] : []), ...(t.files.length ? [`Files: ${t.files.join(", ")}`] : []), ...(t.skills ? [`Skills that fit: ${t.skills.join(", ")}`] : []), ...(t.mcp ? [`MCP server that fits: ${t.mcp}`] : [])].join("\n")));
    if (opts.findings) lines.push(`Findings from reading the repository:\n${opts.findings}`);
    if (opts.requestFile) lines.push(`The complete original request is in ${opts.requestFile}; read it whenever a name, path or shape is unclear.`);
    return { text: lines.join("\n\n"), tasks };
  }

  // The only work a lead keeps: no file change, or one small ordinary task writing one plain file.
  function trivial(g: string[]) {
    const files = g.flatMap(id => writes(byId.get(id)!));
    if (!files.length) return w(g) < DELEGATE_MIN_WEIGHT;
    const t = byId.get(g[0]!)!;
    return g.length === 1 && !members.has(t.id) && w(g) <= SMALL_WEIGHT && t.difficulty !== "high" && t.risk !== "high"
      && files.length === 1 && /[^/]\.[^/.]+$/.test(files[0]!) && !/[*?[{]/.test(files[0]!);
  }

  function build(gs: string[][], given: Strategy, why: string): PlanResult {
    // one bundle goes to one worker unless it is trivial
    const direct = gs.length === 1 && trivial(gs[0]!);
    const strategy: Strategy = direct ? "direct" : gs.length === 1 ? "delegate" : given;
    if (direct) why = `${why}; trivial edit or no file change: the lead does it itself`;
    else if (gs.length === 1) why = `${why}; run by one worker`;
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
      const sources = origins(topo(g));
      const contract = [...new Set(ts.map(t => t.contract).filter(Boolean))].join("\n\n");
      const lines = [request.block(sources, readOnly)];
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
      // one criterion per writing task, made here so the planner cannot add requirements the request does not have
      const criteria: Criterion[] = sources.filter(t => t.writes?.length).map(t => ({ id: `${t.id}.1`, text: [t.title, request.where(t)].filter(Boolean).join(": ") }));
      if (criteria.length) lines.push(`Done when the request's requirements for these hold: ${criteria.map(c => `${c.text} [${c.id}]`).join("; ")}\nReport one check per requirement: set checks[].criterion to that [id], name the requirement in checks[].note (and why, when it is not pass) and set checks[].state to pass, fail, not-run or env-blocked. For a requirement proved by reading the code, checks[].cmd is "read <file:line>".`);
      lines.push(readOnly ? "Report findings only; leave all files as they are." : `Edit only these files: ${files.join(", ")}`);
      const { extra, servers, reasons: why } = selected(sources);
      const writing = sources.filter(t => t.writes?.length);
      const strict = writing.filter(t => t.tdd);
      const policy = [...(writing.some(t => t.kind === "bug") ? [DEBUGGING] : []), ...(strict.length ? [TDD] : [])];
      if (writing.some(t => !t.tdd && (t.kind ?? "code") === "code")) lines.push(`Tests: ${strict.length ? `test-driven development is only for ${strict.map(t => `"${t.title}"`).join(", ")}; for the rest, ` : ""}write the tests the change needs.`);
      // shortcut: one MCP server per piece, because each needs its own agent definition; generate definitions for pairs if real plans need two
      const mcp = readOnly ? undefined : servers[0];
      if (readOnly && servers.length) notes.push(`${ids[i]}: read-only work gets no MCP server, ${servers.join(", ")} not granted`);
      else if (servers.length > 1) notes.push(`${ids[i]}: one MCP server per worker, ${servers.slice(1).join(", ")} not granted`);
      const reasons = Object.fromEntries([...policy, ...extra, ...(mcp ? [mcp] : [])].flatMap(id => (why[id] ? [[id, why[id]]] : [])));
      const skills: Skills = { ...(!readOnly && { role: ROLE_SKILLS }), ...(policy.length && { policy }), ...(extra.length && { extra }) };
      if (policy.length || extra.length || mcp) {
        // capabilityUse in claude-agent-tools.ts reads the first two lines back from the transcript
        lines.push([
          `[JEV skills] ${[...Object.entries(skills), ...(mcp ? [["mcp", [mcp]] as const] : [])].map(([k, v]) => `${k}: ${v.join(", ")}`).join(" | ")}`,
          ...(Object.keys(reasons).length ? [`[JEV reasons] ${JSON.stringify(reasons)}`] : []),
          ...(policy.length || extra.length ? [`Before you start, call the Skill tool once for each ${[policy.length && "policy", extra.length && "extra"].filter(Boolean).join(" and ")} skill that is not in your context yet; skip one that is not installed.${readOnly ? "" : " The role skill is already loaded: do not call it."}`] : []),
          ...(mcp ? [`The tools of the MCP server are named ${mcp}__*: use them where this work needs them. You have no other MCP server.`] : []),
        ].join("\n"));
      }
      if (opts.requestFile) lines.push(`The complete original request is in ${opts.requestFile}; read it whenever a name, path or shape here is unclear instead of guessing.`);
      const agentType = readOnly ? "jev-explorer" : "jev-builder";
      const known = request.text(sources);
      const r = routeModel({ agent: agentType, prompt: [known, ...sources.map(t => t.requirement)].filter(Boolean).join("\n\n"), readOnly, explicitModel: locks.model, explicitEffort: locks.effort, env: {} });
      // with a request file the code sees only the planner's note, which cannot show that a larger task is mechanical
      if (!known && !locks.effort && r.effort === "low" && w(g) > SMALL_WEIGHT) { delete r.effort; r.reason = "default tier"; }
      // the bundle is as hard as its hardest member: the planner's high difficulty or risk raises a builder's effort, never its model
      if (!readOnly && !locks.effort && !r.effort && (difficulty[i] === "high" || risk[i] === "high")) r.effort = "high";
      pieces.push({
        id: ids[i]!, title: ts.map(t => t.title).join(" + "), prompt: lines.join("\n\n"), agentType,
        ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }),
        readOnly, files, dependsOn: bd[i]!.map(j => ids[j]!), ...(criteria.length && { criteria }), ...(Object.keys(skills).length && { skills }), ...(mcp && { mcp }),
      });
      routing.push({ id: ids[i]!, ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }), reason: r.reason, ...(Object.keys(skills).length && { skills }), ...(mcp && { mcp }), ...(Object.keys(reasons).length && { reasons }) });
    });
    const handoff = direct ? handoffFor(topo(gs[0]!).map(id => byId.get(id)!)) : undefined;
    return { strategy, candidateStrategy, reason: why, ...(handoff && { handoff }), bundles: gs.map((g, i) => ({ id: ids[i]!, taskIds: topo(g).flatMap(id => members.get(id) ?? [id]), weight: w(g), ...(difficulty[i] && { difficulty: difficulty[i] }), ...(risk[i] && { risk: risk[i] }) })), pieces, routing, notes };
  }
}

/** One bounded retry: only a capability or implementation failure, and only a capability failure moves a builder to opus; the effort stays the piece's own. `attempts` counts retries already made. */
export function recoveryFor(input: { text: string; agentType: string; attempts: number; locks?: { model?: string; effort?: string } }): { retry: boolean; model?: string; reason: string } {
  const kind = classifyFailure(input.text);
  if (input.attempts >= 1) return { retry: false, reason: `already retried once (${kind})` };
  if (kind !== "capability" && kind !== "implementation") return { retry: false, reason: `${kind} failure: a stronger model or retry would not help` };
  const l = input.locks ?? {};
  const r = routeModel({ agent: input.agentType, prompt: "", failStreak: kind === "capability" ? 1 : 0, explicitModel: l.model, env: {} });
  return { retry: true, ...(r.model && { model: r.model }), reason: `${kind} failure: one retry${r.model ? ` on ${r.model}` : ""}` };
}

type Row = { id: string; status: string; checks?: unknown[]; result?: string; reason?: string; contract?: string; assumptions?: string[] };
const STATES: CheckState[] = ["pass", "fail", "not-run", "env-blocked"];
/** Joins each piece's criteria to the checks its worker reported (checks[].criterion). Pure: runs nothing, asks no agent. */
export function summarizeVerification(pieces: Piece[], rows: Row[]): Verification {
  const unverified: Verification["unverified"] = [];
  const clean = new Set<string>(); // rows with every criterion passed
  for (const p of pieces) {
    const row = rows.find(r => r.id === p.id);
    const finished = !!row && row.status === "ok";
    // a row that did not finish ok: failed (env when the text says so) or held / unknown / missing = not run
    const rowState: Exclude<CheckState, "pass"> = row?.status === "failed" ? (classifyFailure(`${row.result ?? ""} ${row.reason ?? ""}`) === "env" ? "env-blocked" : "fail") : "not-run";
    const stateOf = (k: Record<string, unknown>): CheckState => oneOf(k.state, STATES) ?? (k.pass === true ? "pass" : classifyFailure(String(k.note ?? "")) === "env" ? "env-blocked" : "fail");
    const checks = (row?.checks ?? []).filter(isObj);
    const before = unverified.length;
    const add = (id: string, criterion: string, state: Exclude<CheckState, "pass">, note?: string) => unverified.push({ task: p.id, id, criterion, state, ...(note && { note: note.slice(0, 300) }) });
    const addCheck = (k: Record<string, unknown>, id: string, criterion: string) => {
      const state = stateOf(k);
      if (state !== "pass") add(id, criterion, state, str(k.note) ?? str(k.cmd));
    };
    for (const c of p.criteria ?? []) {
      const own = checks.filter(k => k.criterion === c.id);
      own.forEach(k => addCheck(k, c.id, c.text));
      if (own.every(k => stateOf(k) === "pass") && (!finished || !own.length)) add(c.id, c.text, finished ? "not-run" : rowState);
    }
    // a failure reported under a missing or unknown id is listed too, never dropped
    for (const k of checks) if (!(p.criteria ?? []).some(c => c.id === k.criterion)) addCheck(k, str(k.criterion) ?? p.id, p.title);
    // without criteria a failed or unfinished row would leave the lead nothing to look at, so the task itself is listed
    if (!finished && unverified.length === before) add(p.id, `${p.title}: ${(row?.reason ?? row?.result ?? "no result").slice(0, 160)}`, rowState);
    if (finished && unverified.length === before) clean.add(p.id);
  }
  const interfaces: Verification["interfaces"] = [];
  for (const q of pieces) for (const d of q.dependsOn) {
    const contract = rows.find(r => r.id === d)?.contract;
    if (contract && !(clean.has(d) && clean.has(q.id))) interfaces.push({ from: d, to: q.id, contract });
  }
  return { unverified, interfaces, assumptions: rows.flatMap(r => (r.assumptions ?? []).map(assumption => ({ task: r.id, assumption }))) };
}
