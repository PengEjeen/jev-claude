import { roleOf } from "./claude-roles.ts";

export type Effort = "low" | "medium" | "high" | "xhigh" | "max";
export type Tier = "haiku" | "sonnet" | "opus";
export type ModelRoute = { model?: Tier; effort?: Effort; reason: string; applied: boolean; direction: "up" | "down" | "none" };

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
  /\b(?:money|payment\w*|billing|price|pricing|delet\w*|public api)\b|결제|금액|삭제/i,
  /\bcross[- ]module\b|\brefactor\w*\b.*\b(?:modules|across)\b|모듈 ?(?:전반|간)/i,
];
const MECHANICAL = /\b(?:renam\w*|typo|reformat\w*|formatting|comment|docs?|readme|version bump|bump version|simple|trivial)\b|단순|오타|주석|문서/i;
// Listing, grep-like lookup or structured extraction: the work a small model does as well.
const LOOKUP = /\b(?:find|where|locate|list|grep|enumerate|extract|which files?)\b|찾|목록|어디/i;
const SHORT = 400;
const TRIVIAL = 160;

const TIER: Record<string, Tier> = { "jev-explorer": "haiku", "jev-researcher": "sonnet", "jev-builder": "sonnet", "jev-architect": "opus", "jev-reviewer": "opus" };
const RANK: Record<Tier, number> = { haiku: 0, sonnet: 1, opus: 2 };

// The Workflow sandbox has no process object; the hooks do.
const hostEnv = (): Record<string, string | undefined> => (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
const skip = (reason: string): ModelRoute => ({ reason, applied: false, direction: "none" });

export type FailureKind = "capability" | "spec" | "env" | "implementation" | "unknown";

/** Only "capability" (a test or logic failure that stays after a fix) is a reason for a stronger model. */
export function classifyFailure(text: string): FailureKind {
  if (/permission denied|\bEACCES\b|\bEPERM\b|command not found|\bENOENT\b|cannot find module|missing dependenc|\bECONN\w*|\bETIMEDOUT\b|\bENOTFOUND\b|time[sd]? ?out|network|rate limit|\b429\b|no space left|권한|네트워크|시간 ?초과/i.test(text)) return "env";
  if (/ambiguous|unclear|under-?specified|not specified|missing requirement|needs? clarification|명세|요구 ?사항|불명확|모호/i.test(text)) return "spec";
  if (/assert|expected .+ (?:to|but|received)|tests? (?:still )?fail|wrong result|logic|regress|테스트.*실패|로직/i.test(text)) return "capability";
  if (/syntax ?error|type ?error|\bTS\d{4}\b|compil|build failed|lint|타입 ?오류|컴파일/i.test(text)) return "implementation";
  return "unknown";
}

/** Pure choice of per-call model and effort. Defaults stay: no field means no override. */
export function routeModel(input: ModelRouteInput): ModelRoute {
  const { agent, prompt, failStreak = 0, readOnly = false, env = hostEnv() } = input;
  if (!agent.startsWith("jev-")) return skip("not a jev agent");
  const role = roleOf(agent);
  const modelLocked = input.explicitModel != null || env.CLAUDE_CODE_SUBAGENT_MODEL_FORCE === "1";
  const effortLocked = input.explicitEffort != null || !!env.CLAUDE_CODE_EFFORT_LEVEL;

  const text = prompt.trim();
  const hard = HARD.filter(re => re.test(text)).length;
  const mechanical = MECHANICAL.test(text) && hard === 0;
  const multi = text.length > 800 || (text.match(/\?/g)?.length ?? 0) >= 3;
  const lookup = LOOKUP.test(text) && hard === 0 && text.length < TRIVIAL;
  const base = TIER[role];
  let model: Tier | undefined;
  let effort: Effort | undefined;
  let why = "default tier";

  // Role and model are judged apart: a model is set only when it differs from the role's default tier.
  if (role === "jev-builder" && !readOnly) {
    if (failStreak >= 1) [model, why] = ["opus", "repeated capability failure"];
    else if (hard >= 2) [model, effort, why] = ["opus", "high", `${hard} independent hard signals`];
    else if (hard === 1) [effort, why] = ["high", "one hard signal: effort only"];
    else if (mechanical && text.length < SHORT) [effort, why] = ["low", "mechanical task"];
  } else if (role === "jev-explorer") {
    if (hard >= 2 || (hard >= 1 && multi)) [model, effort, why] = ["sonnet", "high", "hard multi-signal lookup"];
    else if (multi) [effort, why] = ["high", "long or multi-question lookup"];
    else if (text.length < TRIVIAL && hard === 0) [effort, why] = ["low", "trivial lookup"];
  } else if (role === "jev-researcher") {
    if (hard >= 2 && multi) [model, effort, why] = ["opus", "xhigh", "hard multi-signal research"];
    else if (hard >= 1) [effort, why] = ["xhigh", "hard signal"];
    else if (lookup) [model, effort, why] = ["haiku", "low", "trivial lookup"];
    else if (mechanical && text.length < SHORT) [effort, why] = ["medium", "trivial task"];
  } else if (role === "jev-architect" || role === "jev-reviewer") {
    if (hard >= 1) [effort, why] = ["xhigh", "hard signal"];
    else if (mechanical && text.length < SHORT) [model, effort, why] = ["sonnet", "medium", "trivial task"];
  }

  if (model === base) model = undefined;
  if (modelLocked) model = undefined;
  if (effortLocked) effort = undefined;
  const applied = !!(model || effort);
  const direction = !model || !base ? "none" : RANK[model] > RANK[base] ? "up" : "down";
  return { ...(model && { model }), ...(effort && { effort }), reason: applied ? why : modelLocked || effortLocked ? "caller or env fixed it" : why, applied, direction };
}
