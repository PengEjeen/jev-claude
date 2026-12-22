import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { routeModel } from "./claude-model-route.ts";
import { cachedCapabilities, recommendServers, recommendSkills } from "./claude-plugins.ts";
import { savePlan } from "./claude-plan-state.ts";
import { planMarker, type Level, type Plan, type PlanStrategy, type PlanTask } from "./claude-plan-types.ts";
import { checkoutOf, record } from "./claude-telemetry.ts";
import { validId } from "./claude-turn.ts";

const STRATEGIES: readonly string[] = ["direct", "delegate", "parallel", "pipeline"];
const MIN_TASKS: Record<string, number> = { delegate: 1, parallel: 2, pipeline: 2 };
const ID = /^[A-Za-z0-9_.-]{1,40}$/;
const LEVELS: readonly string[] = ["low", "medium", "high"];

/** The exact fields workflows/jev-fanout.js reads from a piece. */
export interface Piece { id: string; title: string; prompt: string; agentType: string; model?: string; effort?: string; readOnly: boolean; files: string[]; dependsOn: string[] }
export interface AgentCall { taskId: string; tool_input: { subagent_type: string; description: string; prompt: string; model?: string; effort?: string } }
export interface PlanResult {
  planId: string; strategy: PlanStrategy; effective: PlanStrategy; reason: string;
  lead: string[]; waves: string[][]; tasks: PlanTask[];
  workflow: { name: "jev-fanout"; args: { mode: "parallel" | "pipeline"; planId: string; pieces: Piece[] } } | null;
  agents: AgentCall[]; warnings: string[];
}
export type RegisterOutcome = { ok: true; result: PlanResult } | { ok: false; errors: string[] };

const str = (v: unknown) => typeof v === "string" ? v : "";
const strs = (v: unknown) => Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
/** The Agent tool and jev-fanout take an alias; a full model id is reduced to its tier. */
const alias = (m: string) => /opus|sonnet|haiku/i.exec(m)?.[0].toLowerCase() ?? m;

// Same comparison as workflows/jev-fanout.js: a glob counts as the directory before its first wildcard.
const GLOB = /[*?[{]/;
const norm = (f: string) => {
  let s = f.replace(/\\/g, "/");
  const w = s.search(GLOB);
  if (w >= 0) s = s.slice(0, Math.max(0, s.lastIndexOf("/", w)));
  return s.split("/").filter(x => x && x !== ".").join("/"); // "." is the whole checkout: ""
};
const overlap = (x: string, y: string) => x === y || x === "" || y === "" || x.startsWith(`${y}/`) || y.startsWith(`${x}/`);

function parseTask(raw: unknown, i: number, errors: string[]): PlanTask | undefined {
  const t = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const id = str(t.id);
  const at = `task ${i + 1}${id ? ` "${id}"` : ""}`;
  if (!ID.test(id)) errors.push(`${at}: id must match ${ID}`);
  if (!str(t.title).trim()) errors.push(`${at}: title is required`);
  if (!str(t.requirement).trim()) errors.push(`${at}: requirement is required`);
  for (const k of ["difficulty", "risk"]) if (t[k] != null && !LEVELS.includes(t[k] as string)) errors.push(`${at}: ${k} must be low, medium or high`);
  if (t.owner != null && t.owner !== "lead" && t.owner !== "worker") errors.push(`${at}: owner must be lead or worker`);
  return {
    id, title: str(t.title), requirement: str(t.requirement), expectedFiles: strs(t.expectedFiles), files: strs(t.files),
    readOnly: t.readOnly === true, dependsOn: strs(t.dependsOn), owner: t.owner === "lead" ? "lead" : "worker",
    ...(str(t.deliverable) && { deliverable: str(t.deliverable) }), ...(str(t.done) && { done: str(t.done) }),
    ...(LEVELS.includes(t.difficulty as string) && { difficulty: t.difficulty as Level }), ...(LEVELS.includes(t.risk as string) && { risk: t.risk as Level }),
    ...(str(t.agent) && { agent: str(t.agent) }), ...(str(t.model) && { model: str(t.model) }), ...(str(t.effort) && { effort: str(t.effort) }),
  };
}

/** Each path must be repo-relative; an existing path is confirmed, a new file needs an existing parent directory. */
function checkFiles(t: PlanTask, root: string, errors: string[], warnings: string[]) {
  for (const f of t.files) {
    const p = f.replace(/\\/g, "/");
    if (/^([/]|[A-Za-z]:)/.test(p)) { errors.push(`task "${t.id}": file "${f}" is absolute`); continue; }
    if (p.split("/").includes("..")) { errors.push(`task "${t.id}": file "${f}" must not contain ".."`); continue; }
    const n = norm(p);
    if (GLOB.test(p)) { // glob: its directory must exist
      if (!existsSync(join(root, n))) errors.push(`task "${t.id}": directory "${n}" of "${f}" does not exist`);
    } else if (!existsSync(join(root, n))) {
      if (existsSync(dirname(join(root, n)))) warnings.push(`task "${t.id}": "${f}" does not exist yet, accepted as a new file`);
      else errors.push(`task "${t.id}": "${f}" does not exist and neither does its directory "${dirname(n)}"`);
    }
  }
}

function hasCycle(tasks: PlanTask[]): boolean {
  const left = new Set(tasks.map(t => t.id));
  for (let moved = true; moved && left.size;) {
    moved = false;
    for (const t of tasks) if (left.has(t.id) && t.dependsOn.every(d => !left.has(d))) { left.delete(t.id); moved = true; }
  }
  return left.size > 0;
}

function waveList(tasks: PlanTask[], deps: (t: PlanTask) => string[]): string[][] {
  const waves: string[][] = [];
  const done = new Set<string>();
  for (let rest = tasks; rest.length;) {
    const ready = rest.filter(t => deps(t).every(d => done.has(d)));
    waves.push(ready.map(t => t.id));
    ready.forEach(t => done.add(t.id));
    rest = rest.filter(t => !done.has(t.id));
  }
  return waves;
}

function route(t: PlanTask, cwd: string): PlanTask {
  const agent = t.agent ?? (t.readOnly ? "jev-explorer" : "jev-builder");
  const text = `${t.title}\n${t.requirement}`;
  const r = routeModel({ agent, prompt: text, readOnly: t.readOnly, explicitModel: t.model, explicitEffort: t.effort });
  const model = t.model ? alias(t.model) : r.model;
  const effort = t.effort ?? r.effort;
  let skills: string[] = [], mcp: string[] = [];
  try {
    const found = cachedCapabilities(cwd);
    skills = recommendSkills(found.skills, text);
    mcp = recommendServers(found.servers, text);
  } catch { /* candidates are optional */ }
  const { model: _m, effort: _e, ...rest } = t;
  return { ...rest, agent, ...(model && { model }), ...(effort && { effort }), ...(skills.length && { skills }), ...(mcp.length && { mcp }) };
}

export const printedPrompt = (planId: string, t: PlanTask) => [
  planMarker(planId, t.id), t.requirement,
  // agent() in a Workflow and auto mode bypass the Agent hook, so the candidates travel in the prompt
  ...(t.skills?.length ? [`Skill to use: ${t.skills[0]}`] : []), ...(t.mcp?.length ? [`MCP servers: ${t.mcp.join(", ")}`] : []),
  ...(t.done ? [`Done when: ${t.done}`] : []),
  t.readOnly ? "Report findings only; leave all files as they are." : `Edit only these files: ${t.files.join(", ")}`,
].join("\n");

export function registerPlan(input: unknown, ctx: { sessionId?: string; cwd: string }): RegisterOutcome {
  const errors: string[] = [], warnings: string[] = [];
  const body = (input && typeof input === "object" ? input : {}) as Record<string, unknown>;
  const declared = str(body.strategy);
  if (!STRATEGIES.includes(declared)) errors.push(`strategy must be one of ${STRATEGIES.join(", ")}`);
  const reason = str(body.reason).trim();
  if (!reason) errors.push("reason is required, one line, also for direct");
  const rawTasks = Array.isArray(body.tasks) ? body.tasks : [];
  if (body.tasks != null && !Array.isArray(body.tasks)) errors.push("tasks must be an array");
  const tasks = rawTasks.map((r, i) => parseTask(r, i, errors)!);
  if (declared === "direct" && tasks.length) errors.push("direct needs no tasks");
  if (MIN_TASKS[declared] && tasks.length < MIN_TASKS[declared]!) errors.push(`${declared} needs at least ${MIN_TASKS[declared]} task(s)`);
  if (!ctx.sessionId || !validId(ctx.sessionId)) errors.push("no valid session id (use --session, CLAUDE_SESSION_ID or a recent prompt in this checkout)");

  const ids = new Set<string>();
  for (const t of tasks) { if (ids.has(t.id)) errors.push(`duplicate task id "${t.id}"`); ids.add(t.id); }
  const root = checkoutOf(ctx.cwd);
  for (const t of tasks) {
    for (const d of t.dependsOn) if (!ids.has(d)) errors.push(`task "${t.id}": dependsOn "${d}" is not a task id`);
    if (t.owner !== "lead" && !t.readOnly && !t.files.length) errors.push(`task "${t.id}": a writer worker must list files (or be readOnly)`);
    checkFiles(t, root, errors, warnings);
  }
  if (!errors.length && hasCycle(tasks)) errors.push("dependsOn has a cycle");
  const byId = new Map(tasks.map(t => [t.id, t]));
  const needsWorker = (id: string, seen = new Set<string>()): string | undefined => {
    for (const d of byId.get(id)!.dependsOn) {
      if (seen.has(d)) continue;
      seen.add(d);
      if (byId.get(d)!.owner !== "lead") return d;
      const w = needsWorker(d, seen);
      if (w) return w;
    }
  };
  if (!errors.length) for (const t of tasks) if (t.owner !== "lead") for (const d of t.dependsOn) {
    const w = byId.get(d)!.owner === "lead" ? needsWorker(d) : undefined;
    if (w) errors.push(`worker ${t.id} depends on lead task ${d}, which needs worker ${w}: make ${d} a worker task or split the plan`);
  }
  if (errors.length) return { ok: false, errors };

  // Writers on overlapping files get an order, by array position, unless a dependency already orders them.
  const reaches = (from: string, to: string, seen = new Set<string>()): boolean =>
    from === to || (!seen.has(from) && (seen.add(from), byId.get(from)!.dependsOn.some(d => reaches(d, to, seen))));
  const writers = tasks.filter(t => t.owner !== "lead" && !t.readOnly);
  for (let j = 1; j < writers.length; j++) for (let i = 0; i < j; i++) {
    const e = writers[i]!, l = writers[j]!;
    if (!e.files.some(f => l.files.some(g => overlap(norm(f), norm(g)))) || reaches(l.id, e.id) || reaches(e.id, l.id)) continue;
    l.dependsOn.push(e.id);
    (l.serializedBy ||= []).push(e.id);
    warnings.push(`"${l.id}" runs after "${e.id}": they share files, serialized by array position`);
  }

  // A lead writer is not ordered against workers (the lead acts first or last), only reported.
  for (const x of tasks.filter(t => t.owner === "lead" && !t.readOnly)) for (const y of writers) {
    const hit = x.files.flatMap(f => y.files.filter(g => overlap(norm(f), norm(g))).map(() => norm(f) || "."))[0];
    if (hit) warnings.push(`lead task ${x.id} and worker ${y.id} both write ${hit}`);
  }
  const workers = tasks.filter(t => t.owner !== "lead");
  const lead = tasks.filter(t => t.owner === "lead").map(t => t.id);
  const workerDeps = (t: PlanTask) => t.dependsOn.filter(d => byId.get(d)!.owner !== "lead");
  for (const t of workers) for (const d of t.dependsOn) if (byId.get(d)!.owner === "lead") warnings.push(`lead does ${d} first: "${t.id}" does not wait for a worker`);
  const waves = waveList(workers, workerDeps);
  const edges = workers.reduce((n, t) => n + workerDeps(t).length, 0);
  const chain = workers.length >= 2 && waves.every(w => w.length === 1);
  let effective = declared as PlanStrategy;
  if (declared === "parallel" && chain) { effective = "pipeline"; warnings.push("declared parallel, but the tasks form one chain: effective strategy is pipeline"); }
  if (declared === "pipeline" && workers.length >= 2 && !edges) { effective = "parallel"; warnings.push("declared pipeline, but no task depends on another: effective strategy is parallel"); }

  const planId = `p-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5).padEnd(3, "0")}`;
  const routed = tasks.map(t => route(t, ctx.cwd));
  const sent = routed.filter(t => t.owner !== "lead");
  const pieces: Piece[] = sent.map(t => ({
    id: t.id, title: t.title, prompt: printedPrompt(planId, t), agentType: t.agent!, ...(t.model && { model: t.model }), ...(t.effort && { effort: t.effort }),
    readOnly: t.readOnly, files: t.files, dependsOn: workerDeps(t),
  }));
  // jev-fanout's pipeline mode chains the pieces in array order, so it is used only when the plan is exactly that chain.
  const inOrder = pieces.length >= 2 && pieces.every((p, i) => i === 0 ? !p.dependsOn.length : p.dependsOn.length === 1 && p.dependsOn[0] === pieces[i - 1]!.id);
  const agents: AgentCall[] = pieces.map(p => ({ taskId: p.id, tool_input: {
    subagent_type: p.agentType, description: p.title, prompt: p.prompt, ...(p.model && { model: p.model }), ...(p.effort && { effort: p.effort }),
  } }));
  const plan: Plan = { id: planId, strategy: effective, reason, tasks: routed, createdAt: Date.now(), origin: "lead", ...(warnings.length && { warnings }) };
  const sessionId = ctx.sessionId!;
  if (!savePlan(sessionId, ctx.cwd, plan)) return { ok: false, errors: ["could not store the plan"] };
  record("plan_registered", {
    sessionId, planId, strategy: declared, effective, reason, warnings,
    tasks: routed.map(t => ({ id: t.id, agent: t.agent, model: t.model, effort: t.effort, owner: t.owner, dependsOn: t.dependsOn, fileCount: t.files.length, serializedBy: t.serializedBy })),
  });
  return { ok: true, result: {
    planId, strategy: declared as PlanStrategy, effective, reason, lead, waves, tasks: routed, warnings, agents,
    workflow: effective === "direct" || !pieces.length ? null : { name: "jev-fanout", args: { mode: inOrder ? "pipeline" : "parallel", planId, pieces } },
  } };
}
