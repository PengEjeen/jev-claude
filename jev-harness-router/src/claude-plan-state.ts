import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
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
 */
export function beginPlanTurn(sessionId: string, cwd: string, needsPlan: boolean | null): PlanState | undefined {
  if (!validId(sessionId)) return;
  try {
    const before = readPlanState(sessionId);
    const base: PlanState = before ?? { sessionId, cwd, needsPlan: false, denials: 0, updatedAt: 0 };
    const next: PlanState = needsPlan === true
      ? { sessionId, cwd, needsPlan: true, denials: 0, history: [base.plan, ...(base.history ?? [])].filter((p): p is Plan => !!p).slice(0, 3), updatedAt: Date.now() }
      : { ...base, cwd, needsPlan: needsPlan === false ? false : base.needsPlan, updatedAt: Date.now() };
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
    const next: PlanState = { sessionId, cwd, needsPlan: false, denials: before?.denials ?? 0, plan, ...(before?.history ? { history: before.history } : {}), updatedAt: Date.now() };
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

export function planTask(sessionId: string, planId: string, taskId: string): PlanTask | undefined {
  const state = readPlanState(sessionId);
  return [state?.plan, ...(state?.history ?? [])].find(p => p?.id === planId)?.tasks.find(t => t.id === taskId);
}
