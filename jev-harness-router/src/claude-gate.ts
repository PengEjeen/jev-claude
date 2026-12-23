import { createHash } from "node:crypto";
import { chmodSync, mkdirSync, readdirSync, statSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { claudeIntent, hardBan, isHarnessPrompt } from "./claude-intent.ts";
import { pickStrategy, simpleEvidence, type StrategyResult } from "./claude-strategy.ts";
import { record } from "./claude-telemetry.ts";

export const MARKER = "[JEV-WF]";
const REQUEST_DIR = ".jev/requests";
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

export interface GateInput {
  prompt: string;
  origin?: { kind?: string; name?: string };
  command?: unknown;
  hasAttachments?: boolean;
  cwd: string;
  env?: Record<string, string | undefined>;
}
export type GateResult = { action: "pass"; why: string } | { action: "workflow"; requestFile: string; text: string; why: string };

const NO_DELEGATION = /\b(?:do not|don't|dont|never|without|no)\s+(?:use\s+|call\s+|spawn\s+)?(?:any\s+)?(?:sub-?agents?|delegat\w*|workers?|agents?)\b|위임\s*(?:하지|금지)|에이전트[^.\n]{0,12}(?:쓰지|사용하지|말고)/i;
const ACTION_VERB = /\b(?:add|implement|create|fix|write|update|refactor|migrate|remove|rename|replace|convert|build|debug|optimi[sz]e|improve|speed up|extend|integrate)\b|구현|추가|수정|만들|작성|리팩|변경|고쳐|고치|바꿔|개선|최적화|디버그|연동/i;
const QUESTION = /\?\s*$/;

/** True when the mod already routed this prompt (leading marker only). */
export const isRouted = (text: string): boolean => text.trimStart().startsWith(MARKER);
// shortcut: keyword test, no shared signal exists; a missed phrase only costs one plan question.
export const forbidsDelegation = (text: string): boolean => NO_DELEGATION.test(text);
/** A short vague reply ("ok go on") that carries no new task: keep the earlier plan state. */
export const isShortContinuation = (text: string, d: { strategy: string; confidence: string }): boolean =>
  d.strategy === "undecided" && d.confidence === "low" && text.length <= 60 && !ACTION_VERB.test(text);
/** true: confirm a plan before the first edit; false: nothing wanted now; null: short continuation, keep the earlier state. */
export function needsPlanFor(o: { prompt: string; readOnly: boolean; banned: boolean; complex: boolean; decision: { strategy: string; confidence: string } }): boolean | null {
  if (o.readOnly || o.banned || forbidsDelegation(o.prompt)) return false;
  return o.complex ? true : isShortContinuation(o.prompt, o.decision) ? null : false;
}

/** Route when the strategy says complex, or when the request has a task and nothing shows it is simple: unknown scope is never Direct. */
export function needsScopeAnalysis(prompt: string, decision: StrategyResult): { route: boolean; why: string } {
  if (decision.complex) return { route: true, why: `complex: ${decision.reason}` };
  if (!ACTION_VERB.test(prompt)) return { route: false, why: "not-complex" };
  const simple = simpleEvidence(prompt.trim(), decision);
  return simple ? { route: false, why: `simple: ${simple}` } : { route: true, why: "scope unknown: no named target or small-change evidence" };
}

function cleanup(dir: string, now: number) {
  try {
    for (const name of readdirSync(dir)) {
      const file = join(dir, name);
      if (now - statSync(file).mtimeMs > MAX_AGE_MS) unlinkSync(file);
    }
  } catch { /* best effort */ }
}

function decide(input: GateInput): GateResult & { complex?: boolean | undefined } {
  const env = input.env ?? process.env;
  const prompt = String(input.prompt ?? "");
  const pass = (why: string, complex = false) => ({ action: "pass" as const, why, complex });
  if (env.JEV_DISABLED === "1") return pass("jev-disabled");
  if (env.JEV_REQUEST_MODE === "0") return pass("request-mode-off");
  if (env.CLAUDE_CODE_DISABLE_WORKFLOWS === "1") return pass("workflows-disabled");
  if (input.command || prompt.trimStart().startsWith("/")) return pass("slash-command");
  const kind = input.origin?.kind;
  if (kind === "plugin" || kind === "task-notification") return pass(`origin-${kind}`);
  if (isRouted(prompt)) return pass("own-marker");
  if (input.hasAttachments) return pass("attachments");
  if (!prompt.trim() || isHarnessPrompt(prompt)) return pass("harness-or-empty");
  // The regex read-only/ban guess, not the classifier: the gate must cost nothing and finish in seconds.
  const readOnly = claudeIntent(prompt, input.cwd).readOnly || hardBan(prompt);
  if (readOnly) return pass("read-only");
  if (forbidsDelegation(prompt)) return pass("no-delegation");
  const decision = pickStrategy(prompt.trim(), { readOnly });
  if (QUESTION.test(prompt.trim())) return pass("question", decision.complex);
  const scope = needsScopeAnalysis(prompt, decision);
  if (!scope.route) return pass(scope.why);

  const now = Date.now();
  const id = `${now.toString(36).padStart(9, "0")}-${createHash("sha1").update(prompt).digest("hex").slice(0, 8)}`;
  const dir = join(input.cwd, REQUEST_DIR);
  mkdirSync(dir, { recursive: true });
  cleanup(dir, now);
  const requestFile = `${REQUEST_DIR}/${id}.md`;
  const abs = join(input.cwd, requestFile);
  writeFileSync(abs, prompt, { mode: 0o600 });
  chmodSync(abs, 0o600);
  const text = `${MARKER} Call the Workflow tool exactly once with name "jev-fanout" and args {"requestFile":"${requestFile}"}. When it finishes, report the plan strategy and reason and each result row status. Nothing else.`;
  return { action: "workflow", requestFile, text, why: scope.why, complex: true };
}

/** Whether a plain prompt should become a jev-fanout request. Never throws; never logs prompt text. */
export function gate(input: GateInput): GateResult {
  let result: GateResult & { complex?: boolean | undefined };
  try {
    result = decide(input);
  } catch {
    result = { action: "pass", why: "error" };
  }
  const { complex, ...out } = result;
  record("gate", { action: out.action, why: out.why, complex: complex ?? false, chars: String(input?.prompt ?? "").length });
  return out as GateResult;
}
