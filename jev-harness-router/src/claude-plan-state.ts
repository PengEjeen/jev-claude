import { createHash } from "node:crypto";
import { closeSync, fstatSync, mkdirSync, openSync, readFileSync, readSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";
import { checkoutOf } from "./claude-telemetry.ts";
import { validId } from "./claude-turn.ts";
import type { Plan, PlanState, PlanTask } from "./claude-plan-types.ts";

const KEEP_MS = 7 * 86_400_000;
const LATEST_MS = 24 * 3_600_000;
const dir = () => join(claudeConfigDir(), "jev-router", "plans");
const stateFile = (sessionId: string) => join(dir(), `${sessionId}.json`);
const latestFile = (cwd: string) => join(dir(), "latest", `${createHash("sha1").update(checkoutOf(cwd)).digest("hex").slice(0, 12)}.json`);

function write(path: string, value: unknown) {
  mkdirSync(join(path, ".."), { recursive: true });
  const temp = `${path}.${process.pid}.tmp`;
  writeFileSync(temp, JSON.stringify(value), { mode: 0o600 });
  renameSync(temp, path);
}

function prune(folder: string) {
  try {
    for (const name of readdirSync(folder)) {
      try {
        const file = join(folder, name);
        const info = statSync(file);
        if (info.isFile() && Date.now() - info.mtimeMs > KEEP_MS) rmSync(file, { force: true });
      } catch { /* one bad entry must not stop the rest */ }
    }
  } catch { /* nothing to prune */ }
}

export function readPlanState(sessionId: string): PlanState | undefined {
  if (!validId(sessionId)) return;
  try {
    const state = JSON.parse(readFileSync(stateFile(sessionId), "utf8"));
    return typeof state?.sessionId === "string" && typeof state.needsPlan === "boolean" ? state : undefined;
  } catch { return; }
}

/**
 * Called by the prompt hook for every typed prompt.
 * true: a complex request starts, so a new plan is wanted (the old plan and the denial count reset).
 * false: a small, read-only or no-delegation request: nothing is wanted now, a confirmed plan stays.
 * null: unclear (for example "ok, go on"): the state stays as it was.
 * `turn` describes this prompt alone; whatever the last one still awaited is dropped.
 */
export function beginPlanTurn(sessionId: string, cwd: string, needsPlan: boolean | null, turn: { transcript?: string | undefined; routed?: boolean; requestFile?: string | undefined } = {}): PlanState | undefined {
  if (!validId(sessionId)) return;
  try {
    const before = readPlanState(sessionId);
    const base: PlanState = before ?? { sessionId, cwd, needsPlan: false, denials: 0, updatedAt: 0 };
    const next: PlanState = needsPlan === true
      ? { sessionId, cwd, needsPlan: true, denials: 0, history: [base.plan, ...(base.history ?? [])].filter((p): p is Plan => !!p).slice(0, 3), updatedAt: Date.now() }
      : { ...base, cwd, needsPlan: needsPlan === false ? false : base.needsPlan, updatedAt: Date.now() };
    delete next.turn;
    if (turn.transcript) {
      let since = 0;
      try { since = statSync(turn.transcript).size; } catch { /* no transcript yet */ }
      next.turn = { transcript: turn.transcript, since, ...(turn.routed && { await: "workflow" as const }), ...(turn.requestFile && { requestFile: turn.requestFile }) };
    }
    write(stateFile(sessionId), next);
    write(latestFile(cwd), { sessionId, cwd, at: Date.now() });
    prune(dir());
    return next;
  } catch { return; }
}

/** The session whose prompt hook last ran in this checkout, for commands that run without a session id. */
export function latestPlanSession(cwd: string): string | undefined {
  try {
    const latest = JSON.parse(readFileSync(latestFile(cwd), "utf8"));
    return validId(latest?.sessionId) && Date.now() - Number(latest.at) < LATEST_MS ? latest.sessionId : undefined;
  } catch { return; }
}

/** Stores the confirmed plan; the first-edit checkpoint stops asking. */
export function savePlan(sessionId: string, cwd: string, plan: Plan): PlanState | undefined {
  if (!validId(sessionId)) return;
  try {
    const before = readPlanState(sessionId);
    // A plan with writing workers and no lead writer is dispatched before the lead edits anything.
    const writers = plan.tasks.filter(t => !t.readOnly);
    const toWorker = plan.strategy !== "direct" && writers.length > 0 && writers.every(t => t.owner !== "lead");
    const turn = before?.turn && (before.turn.await === "workflow" || !toWorker ? before.turn : { ...before.turn, await: "plan" as const });
    const next: PlanState = { sessionId, cwd, needsPlan: false, denials: before?.denials ?? 0, plan, ...(before?.history ? { history: before.history } : {}), ...(turn && { turn }), updatedAt: Date.now() };
    write(stateFile(sessionId), next);
    return next;
  } catch { return; }
}

export type CheckpointWhy = "no-state" | "not-needed" | "planned" | "denied" | "bypassed" | "error";
export interface CheckpointResult { action: "allow" | "deny"; why: CheckpointWhy }

/**
 * The first-edit checkpoint. It denies at most once per request, and only while a complex request has no confirmed plan.
 * Every error answers allow: a broken checkpoint must never stop ordinary work.
 */
export function checkpoint(sessionId: string): CheckpointResult {
  try {
    const state = readPlanState(sessionId);
    if (!state) return { action: "allow", why: "no-state" };
    if (state.plan) return { action: "allow", why: "planned" };
    if (!state.needsPlan) return { action: "allow", why: "not-needed" };
    if (state.denials >= 1) return { action: "allow", why: "bypassed" };
    if (readPlanState(sessionId)?.plan) return { action: "allow", why: "planned" }; // a plan saved in the meantime must not be overwritten
    write(stateFile(sessionId), { ...state, denials: state.denials + 1, updatedAt: Date.now() });
    return { action: "deny", why: "denied" };
  } catch { return { action: "allow", why: "error" }; }
}

/** A lead tool_use since the prompt that hands the work over. Called is enough: a declined or failed call counts too. */
function handedOver(turn: NonNullable<PlanState["turn"]>): boolean {
  const fd = openSync(turn.transcript, "r");
  try {
    const buffer = Buffer.alloc(Math.max(0, fstatSync(fd).size - turn.since));
    readSync(fd, buffer, 0, buffer.length, turn.since);
    return buffer.toString("utf8").split("\n").some(line => {
      if (!line.includes('"tool_use"')) return false;
      let row;
      try { row = JSON.parse(line); } catch { return false; }
      if (row?.type !== "assistant" || row.isSidechain || !Array.isArray(row.message?.content)) return false;
      return row.message.content.some((b: { type?: string; name?: string; input?: { subagent_type?: string } }) => b?.type === "tool_use" && (turn.await === "workflow"
        ? b.name === "Workflow" && JSON.stringify(b.input ?? {}).includes("jev-fanout")
        : b.name === "Workflow" || (/^(?:Agent|Task)$/.test(b.name ?? "") && /(?:^|:)jev-builder$/.test(b.input?.subagent_type ?? ""))));
    });
  } finally { closeSync(fd); }
}

/**
 * Why the lead may not edit (or, on a routed turn, start a builder) yet; undefined when it may.
 * The caller excludes subagents. Any error answers undefined: a broken guard must never stop work.
 * shortcut: the first call lifts it, so edits while a background workflow still runs pass, and Bash writes are not seen.
 */
export function pendingHandover(sessionId: string): { kind: "workflow" | "plan"; reason: string } | undefined {
  try {
    const turn = readPlanState(sessionId)?.turn;
    if (!turn?.await || handedOver(turn)) return;
    const args = turn.requestFile ? ` and args ${JSON.stringify({ requestFile: turn.requestFile })}` : "";
    return { kind: turn.await, reason: turn.await === "workflow"
      ? `This turn is routed to jev-fanout, and the lead neither edits files nor starts jev-builder before that. Call the Workflow tool with name "jev-fanout"${args}. After that call, or after the user's next message, this is allowed.`
      : "The registered plan gives this work to a worker. Run the jev-fanout Workflow call that jev-plan printed, then fix only what it leaves." };
  } catch { return; }
}

export function planTask(sessionId: string, planId: string, taskId: string): PlanTask | undefined {
  const state = readPlanState(sessionId);
  return [state?.plan, ...(state?.history ?? [])].find(p => p?.id === planId)?.tasks.find(t => t.id === taskId);
}
