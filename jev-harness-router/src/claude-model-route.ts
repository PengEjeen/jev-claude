import { roleOf } from "./claude-agent-tools.ts";

export type Effort = "low" | "medium" | "high" | "xhigh" | "max";
export type ModelRoute = { model?: "opus"; effort?: Effort; reason: string; applied: boolean };

export type ModelRouteInput = {
  agent: string;
  prompt: string;
  failStreak?: number;
  readOnly?: boolean;
  explicitModel?: unknown;
  explicitEffort?: unknown;
  env?: Record<string, string | undefined>;
};

// Heuristic starting points, not benchmarks: each pattern is one signal.
const HARD = [
  /\b(?:concurren\w*|race condition|deadlock|thread[- ]safe)\b|동시성|경쟁 ?상태/i,
  /\b(?:security|auth\w*|crypto\w*|vulnerab\w*|injection)\b|보안|인증|암호/i,
  /\b(?:migrat\w*|data loss|backfill)\b|마이그레이션|데이터 ?손실/i,
  /\broot[- ]cause\b|원인/i,
  /\balgorithm\w*\b|알고리즘/i,
  /\bcross[- ]module\b|\brefactor\w*\b.*\b(?:modules|across)\b|모듈 ?(?:전반|간)/i,
];
const MECHANICAL = /\b(?:renam\w*|typo|format\w*|comment|docs?|readme|version bump|bump version|simple|trivial)\b|단순|오타|주석|문서/i;
const SHORT = 400;
const TRIVIAL = 160;

const skip = (reason: string): ModelRoute => ({ reason, applied: false });

/** Pure choice of per-call model and effort. Defaults stay: no field means no override. */
export function routeModel(input: ModelRouteInput): ModelRoute {
  const { agent, prompt, failStreak = 0, readOnly = false, env = process.env } = input;
  if (!agent.startsWith("jev-")) return skip("not a jev agent");
  const role = roleOf(agent);
  const modelLocked = input.explicitModel != null || env.CLAUDE_CODE_SUBAGENT_MODEL_FORCE === "1";
  const effortLocked = input.explicitEffort != null || !!env.CLAUDE_CODE_EFFORT_LEVEL;

  const text = prompt.trim();
  const hard = HARD.filter(re => re.test(text)).length;
  const mechanical = MECHANICAL.test(text) && hard === 0;
  const multi = text.length > 800 || (text.match(/\?/g)?.length ?? 0) >= 3;
  let model: ModelRoute["model"];
  let effort: Effort | undefined;
  let why = "default tier";

  if (role === "jev-builder" && !readOnly) {
    if (failStreak >= 1) [model, why] = ["opus", "QA failure streak"];
    else if (hard >= 2) [model, effort, why] = ["opus", "high", `${hard} hard signals`];
    else if (hard === 1) [effort, why] = ["high", "hard signal"];
    else if (mechanical && text.length < SHORT) [effort, why] = ["low", "mechanical task"];
  } else if (role === "jev-explorer") {
    if (multi) [effort, why] = ["high", "long or multi-question lookup"];
    else if (text.length < TRIVIAL && hard === 0) [effort, why] = ["low", "trivial lookup"];
  } else if (["jev-researcher", "jev-architect", "jev-reviewer"].includes(role)) {
    if (hard >= 1) [effort, why] = ["xhigh", "hard signal"];
    else if (mechanical && text.length < SHORT) [effort, why] = ["medium", "trivial task"];
  }

  if (modelLocked) model = undefined;
  if (effortLocked) effort = undefined;
  const applied = !!(model || effort);
  return { ...(model && { model }), ...(effort && { effort }), reason: applied ? why : modelLocked || effortLocked ? "caller or env fixed it" : why, applied };
}
