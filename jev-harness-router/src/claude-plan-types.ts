// The plan a lead confirms for a complex request, and the link from a plan task to the call that runs it.
// shortcut: levels and field set are a starting point; widen from logged plans.

export type PlanStrategy = "direct" | "delegate" | "parallel" | "pipeline";
export type Level = "low" | "medium" | "high";

export interface PlanTask {
  id: string;
  title: string;
  /** The requirement text this task answers, quoted from the request, not re-summarised. */
  requirement: string;
  /** Paths the request names (regex or lead guess). Unverified. */
  expectedFiles: string[];
  /** Paths the lead confirmed in the repository (existing files or new files under an existing directory). */
  files: string[];
  readOnly: boolean;
  /** Ids of tasks whose output this one needs. A missing output blocks it; a mere shared file does not. */
  dependsOn: string[];
  deliverable?: string;
  /** How to tell the task is done: usually the check to run. */
  done?: string;
  difficulty?: Level;
  risk?: Level;
  /** "lead" tasks run in the lead's own session and are not sent to a worker. Default "worker". */
  owner?: "lead" | "worker";
  agent?: string;
  model?: string;
  effort?: string;
  skills?: string[];
  mcp?: string[];
  /** Set by registration when a writer was ordered after another writer to avoid a shared file. */
  serializedBy?: string[];
}

export interface Plan {
  id: string;
  strategy: PlanStrategy;
  /** One line: why this strategy. Required, also for direct. */
  reason: string;
  tasks: PlanTask[];
  createdAt: number;
  /** "lead": registered by the lead after exploring. "extracted": candidate areas found in the prompt, not yet confirmed. */
  origin: "lead" | "extracted";
  warnings?: string[];
}

export interface PlanState {
  sessionId: string;
  cwd: string;
  /** This user turn: where the transcript stood at the prompt, and the worker call the lead still owes. */
  turn?: { transcript: string; since: number; await?: "workflow" | "plan"; requestFile?: string };
  /** A complex request is waiting for a confirmed plan before the first edit. */
  needsPlan: boolean;
  /** How many times the first-edit checkpoint has asked for a plan. It asks once, then lets work continue. */
  denials: number;
  plan?: Plan;
  /** Earlier plans (last 3), so workers of a replaced plan still resolve. */
  history?: Plan[];
  updatedAt: number;
}

/** The first line of every planned worker prompt: links the call back to its plan task. */
export const planMarker = (planId: string, taskId: string): string => `[jev-plan:${planId}/${taskId}]`;
export const PLAN_MARKER = /\[jev-plan:([A-Za-z0-9_-]+)\/([A-Za-z0-9_.-]+)\]/;
export const parsePlanMarker = (text: unknown): { planId: string; taskId: string } | undefined => {
  const m = typeof text === "string" ? PLAN_MARKER.exec(text) : null;
  return m?.[1] && m[2] ? { planId: m[1], taskId: m[2] } : undefined;
};
