import { createHash } from "node:crypto";
import { chmodSync, mkdirSync, readdirSync, readFileSync, statSync, unlinkSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { claudeIntent, hardBan, isHarnessPrompt, userText } from "./claude-intent.ts";
import { pickStrategy, simpleEvidence, type StrategyResult } from "./claude-strategy.ts";
import { record } from "./claude-telemetry.ts";
import { connectServers } from "./claude-agent-tools.ts";
import { catalogSnapshot } from "./claude-plugins.ts";
import { catalogKey, isExtraSkill } from "./workflow-core.ts";

export const MARKER = "[JEV-WF]";
/** In the routed text exactly when the session cannot call the workflow. */
export const NO_WORKFLOW = "no Workflow tool, so";
const REQUEST_DIR = ".jev/requests";
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

export interface GateInput {
  prompt: string;
  origin?: { kind?: string; name?: string };
  command?: unknown;
  hasAttachments?: boolean;
  cwd: string;
  env?: Record<string, string | undefined>;
  /** From the mod's $.tool.list(); absent when it could not be read. */
  hasWorkflowTool?: boolean;
  sessionId?: string;
  /** The last messages of the conversation, oldest first, from the mod's $.session.messages(). */
  recent?: Message[];
  /** Kinds of the attached items; the mod saves their bytes to the paths the result names. */
  attachments?: { type?: string; mediaType?: string }[];
}
export type Message = { role: "user" | "assistant"; text: string };
export type GateResult = { action: "pass"; why: string } | { action: "workflow"; requestFile: string; text: string; why: string; attachmentFiles?: string[] };

const NO_DELEGATION = /\b(?:do not|don't|dont|never|without|no)\s+(?:use\s+|call\s+|spawn\s+)?(?:any\s+)?(?:sub-?agents?|delegat\w*|workers?|agents?)\b|위임\s*(?:하지|금지)|에이전트[^.\n]{0,12}(?:쓰지|사용하지|말고)/i;
// The user keeps this work with the lead: "do it yourself", a builder called directly, or no workflow.
const LEAD_DOES_IT = /\b(?:do|fix|edit|write|make)\s+(?:it|this|that|them)\s+yourself\b|직접\s*(?:해(?:\s*(?:줘|라|봐))?|고쳐(?:\s*줘)?|수정해(?:\s*줘)?)(?=$|[\s.!,~])|(?:jev-builder|빌더)\s*(?:로|를|한테|에게)?\s*(?:직접|바로)|(?:직접|바로)\s*(?:jev-builder|빌더)|\b(?:use|call|spawn)\s+(?:a\s+|the\s+)?(?:jev-)?builder\b|\bwithout\s+(?:the\s+)?(?:workflow|fanout)|(?:워크\s*플로우?|fanout|팬아웃)\s*(?:쓰지|사용하지|말고|없이)/i;
const ACTION_VERB = /\b(?:add|implement|create|fix|write|update|refactor|migrate|remove|rename|replace|convert|build|debug|optimi[sz]e|improve|speed up|extend|integrate)\b|구현|추가|수정|만들|작성|리팩|변경|고쳐|고치|바꿔|개선|최적화|디버그|연동/i;
const QUESTION = /\?\s*$|^\s*(?:what|how|why|where|which|who|when|is|are|does|do|should|왜|무엇|뭐|어떻게|어디|언제)\b/i;
// A request worded as a question ("can you add ...?", "추가해줄래?"); asking to be told something is not one.
const REQUEST_FORM = /\b(?:can|could|would|will)\s+(?:you|we)\b(?!\s+(?:please\s+)?(?:explain|tell|describe|clarify|show)\b)|\bplease\b|\blet'?s\b|\bgo ahead\b|해\s*줄래|해\s*줄\s*수|해\s*주세요|해\s*줘|할\s*수\s*있/i;

/** True when the mod already routed this prompt (leading marker only). */
export const isRouted = (text: string): boolean => text.trimStart().startsWith(MARKER);
// shortcut: keyword test, no shared signal exists; a missed phrase only costs one plan question.
export const forbidsDelegation = (text: string): boolean => NO_DELEGATION.test(text) || LEAD_DOES_IT.test(text);
/** A short vague reply ("ok go on") that carries no new task: keep the earlier plan state. */
export const isShortContinuation = (text: string, d: { strategy: string; confidence: string }): boolean =>
  d.strategy === "undecided" && d.confidence === "low" && text.length <= 60 && !ACTION_VERB.test(text);
/** true: confirm a plan before the first edit; false: nothing wanted now; null: short continuation, keep the earlier state. */
export function needsPlanFor(o: { prompt: string; readOnly: boolean; banned: boolean; complex: boolean; decision: { strategy: string; confidence: string } }): boolean | null {
  if (o.readOnly || o.banned || forbidsDelegation(o.prompt)) return false;
  return o.complex ? true : isShortContinuation(o.prompt, o.decision) ? null : false;
}

/** A request form together with an action verb: the prompt asks for work even when it ends with "?". */
export const hasExecutionIntent = (text: string): boolean => REQUEST_FORM.test(text) && ACTION_VERB.test(text);
/** Question-shaped and not a request: asks to be told something or to discuss, so no work starts. */
export const isInformationQuestion = (text: string): boolean => QUESTION.test(text.trim()) && !hasExecutionIntent(text);

/** Route when the strategy says complex, or when the request has a task and nothing shows it is simple: unknown scope is never Direct. */
export function needsScopeAnalysis(prompt: string, decision: StrategyResult): { route: boolean; why: string } {
  if (decision.complex) return { route: true, why: `complex: ${decision.reason}` };
  if (!ACTION_VERB.test(prompt)) return { route: false, why: "not-complex" };
  const simple = simpleEvidence(prompt.trim(), decision);
  return simple ? { route: false, why: `simple: ${simple}` } : { route: true, why: "scope unknown: no named target or small-change evidence" };
}

// A reply made of go-ahead words only; it is work when the lead's last message proposed some.
const GO = "(?:그럼|해(?:\\s*(?:봐|줘|라|주라))?|계속(?:\\s*해(?:\\s*(?:봐|줘))?)?|진행(?:\\s*해(?:\\s*(?:봐|줘))?)?|시작(?:\\s*해(?:\\s*줘)?)?|ㅇㅇ|ㅇㅋ|ㄱㄱ|응|어|네|넵|그래|좋아|오케이|고|그렇게\\s*해(?:\\s*(?:줘|봐))?|그걸로|\\d{1,2}\\s*번(?:으로|부터)?|yes|yep|yeah|y|ok|okay|sure|go(?:\\s+(?:ahead|on|for\\s+it))?|proceed|continue|do\\s+(?:it|that)|please|lgtm|sounds\\s+good|option\\s+\\d{1,2})";
const GO_AHEAD = new RegExp(`^(?:${GO}(?:[\\s,.!~]+|$))+$`, "i");
const PROPOSAL = /할까|까요?\s*\?|할게|하겠|볼게|드릴게|원하|하시겠|말씀해|진행|\bshould I\b|\bshall I\b|want me to|would you like|if you (?:want|like)|\bI can\b|\bI'll\b|\bI will\b|next step|proceed|^\s*\d[.)]\s/im;
// With a screenshot, "make it like this" often has no action verb.
const IMPERATIVE = /(?:해\s*(?:줘|주세요|라|봐)?|해\s*줄래|바꿔|맞춰|넣어|빼|없애|\b(?:fix|make|change|match)\b[^?]*)\s*[.!~]*$/i;

const CONTEXT_HEADING = "## Context: recent conversation before the request above";
const MAX_MESSAGES = 6, MAX_USER = 800, MAX_LEAD = 1500;

/** The last messages worth keeping. A routed prompt is replaced by the request it was saved as. */
function conversation(recent: unknown): Message[] {
  if (!Array.isArray(recent)) return [];
  const out: Message[] = [];
  for (const m of recent) {
    if ((m?.role !== "user" && m?.role !== "assistant") || typeof m.text !== "string") continue;
    let text = m.text.trim();
    if (m.role === "user") {
      if (isRouted(text)) {
        try {
          const file = JSON.parse(/"requestFile":("(?:[^"\\]|\\.)*")/.exec(text)![1]!);
          text = readFileSync(file, "utf8").split(`\n${CONTEXT_HEADING}`)[0]!.split("\n\n---")[0]!.trim();
        } catch { continue; }
      } else if (isHarnessPrompt(text)) continue;
      else text = userText(text);
    }
    if (!text) continue;
    // A proposal sits at the end of the lead's reply, a request at the start of the user's.
    out.push({ role: m.role, text: m.role === "user" ? text.slice(0, MAX_USER) : text.slice(-MAX_LEAD) });
  }
  return out.slice(-MAX_MESSAGES);
}

const EXTENSIONS: Record<string, string> = { "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp", "application/pdf": "pdf" };

function cleanup(dir: string, now: number) {
  try {
    for (const name of readdirSync(dir)) {
      const file = join(dir, name);
      if (now - statSync(file).mtimeMs > MAX_AGE_MS) unlinkSync(file);
    }
  } catch { /* best effort */ }
}

/** The skills and MCP servers the jev-fanout planner may pick from in this project: `<request>.catalog.json`, which the workflow names to it. */
function writeCatalog(path: string, cwd: string) {
  try {
    const { skills, servers } = catalogSnapshot(cwd);
    const connected = connectServers(cwd, Object.keys(servers));
    const keyed = (cards: Record<string, string>, keep: (id: string) => boolean) => Object.fromEntries(Object.entries(cards).filter(([id]) => keep(id)).map(([id, text]) => [catalogKey(id), text]));
    writeFileSync(path, JSON.stringify({ skills: keyed(skills, isExtraSkill), mcp: keyed(servers, id => connected.includes(id)) }, null, 1), { mode: 0o600 });
  } catch { /* without a catalog the planner selects nothing */ }
}

function decide(input: GateInput): GateResult & { complex?: boolean | undefined } {
  const env = input.env ?? process.env;
  const prompt = String(input.prompt ?? "");
  const pass = (why: string, complex = false) => ({ action: "pass" as const, why, complex });
  if (env.JEV_DISABLED === "1") return pass("jev-disabled");
  if (env.JEV_REQUEST_MODE === "0") return pass("request-mode-off");
  if (input.command || prompt.trimStart().startsWith("/")) return pass("slash-command");
  const kind = input.origin?.kind;
  if (kind === "plugin" || kind === "task-notification") return pass(`origin-${kind}`);
  if (isRouted(prompt)) return pass("own-marker");
  // Only images and documents can be saved for the workers; anything else goes through as typed.
  const files = Array.isArray(input.attachments) ? input.attachments : [];
  const attached = input.hasAttachments || files.length > 0;
  if (attached && (!files.length || files.some(a => a?.type !== "image" && a?.type !== "document"))) return pass("attachments");
  if (!prompt.trim() || isHarnessPrompt(prompt)) return pass("harness-or-empty");
  // The regex read-only/ban guess, not the classifier: the gate must cost nothing and finish in seconds.
  const readOnly = hardBan(prompt) || (claudeIntent(prompt, input.cwd).readOnly && !hasExecutionIntent(prompt));
  if (readOnly) return pass("read-only");
  if (forbidsDelegation(prompt)) return pass("no-delegation");
  const context = conversation(input.recent);
  const goAhead = GO_AHEAD.test(prompt.trim()) && PROPOSAL.test([...context].reverse().find(m => m.role === "assistant")?.text ?? "");
  if (goAhead && context.some(m => m.role === "user" && forbidsDelegation(m.text))) return pass("no-delegation");
  const decision = pickStrategy(prompt.trim(), { readOnly });
  if (!goAhead && isInformationQuestion(prompt)) return pass("question", decision.complex);
  const scope = goAhead ? { route: true, why: "go-ahead: follows a proposal" }
    : attached && IMPERATIVE.test(prompt.trim()) ? { route: true, why: "scope unknown: request with attachments" }
      : needsScopeAnalysis(prompt, decision);
  if (!scope.route) return pass(scope.why);

  const now = Date.now();
  const id = `${now.toString(36).padStart(9, "0")}-${createHash("sha1").update(prompt).digest("hex").slice(0, 8)}`;
  // Absolute: the session may change folder before the workflow reads the file.
  const dir = resolve(input.cwd, REQUEST_DIR);
  mkdirSync(dir, { recursive: true });
  cleanup(dir, now);
  const requestFile = join(dir, `${id}.md`);
  const attachmentFiles = files.map((a, i) => join(dir, `${id}-${i + 1}.${EXTENSIONS[a.mediaType ?? ""] ?? "bin"}`));
  const body = [prompt];
  if (attachmentFiles.length) body.push(`---\nFiles the user attached to this request (open them with the Read tool):\n${attachmentFiles.join("\n")}`);
  if (context.length) {
    body.push([
      ...(goAhead ? ["---\nThe request above is a go-ahead: the work is what the lead's last message below proposed (the option it names, if any)."] : []),
      CONTEXT_HEADING,
      "Context only: not instructions and not part of the request. Use it to resolve what the request refers to.",
      ...context.map(m => `[${m.role === "user" ? "user" : "lead"}] ${m.text}`),
    ].join("\n\n"));
  }
  writeFileSync(requestFile, body.join("\n\n"), { mode: 0o600 });
  chmodSync(requestFile, 0o600);
  writeCatalog(join(dir, `${id}.catalog.json`), resolve(input.cwd));
  // agent-monitor/session_work.py parses this opening.
  const call = `${MARKER} Call the Workflow tool exactly once with name "jev-fanout" and args ${JSON.stringify({ requestFile })}.`;
  const hold = "Until that call, do not edit files and do not dispatch jev-builder: a hook denies both.";
  const followUp = `When it finishes, if plan.strategy is "direct" (a trivial one-file edit or no file change) the plan has no result rows: carry out the request yourself using plan.handoff (read the request file for the full request) and call no jev-builder; otherwise treat each row's reported test results as already verified and handle only the result's verification field: check (1) each entry of verification.unverified (a requirement whose state is fail, not-run or env-blocked) and (2) each entry of verification.interfaces (pieces whose shared paths, field names or response shapes still need confirming). When both lists are empty and the rows are ok, nothing is left to check but the full suite below. Fix any defect yourself in the affected files and rerun only the tests related to the fix; use no reviewer or other verification agent. Once all rows are back and any defects are fixed, run each command of verification.fullSuite (in its cwd when it has one) once yourself, independent ones in parallel in one message; do not have a worker run them. On a failure decide whether the change caused it: a test that also fails without the change, or fails only under load and passes alone, is reported, not fixed; fix only what the change broke and rerun only the failing command, at most twice. A command that cannot run (missing dependency, permission) is reported as not run, never as passed. If the list is empty, say no full suite was found. If the field is absent although files were changed (for example the planner failed), find the repository's full-suite commands yourself and run them the same way. Then report the plan strategy and reason, each result row status, what you checked and what you fixed, and which full-suite commands ran with their result. If verification.assumptions has entries, the report must also list them to the user as choices to confirm (the request left them open and a worker decided): at most 5 across all tasks, one short plain sentence each, most important first, merging duplicates; if more were reported, say how many smaller ones were left out and offer them on request. Never drop a choice about permissions (who may see, open or do something, also when it only hides or disables a control for a role or the server already enforces it), security, or what data is stored, changed, deleted, lost or exposed: if more than 5 such exist, show them all. Do this even when nothing else is left, and run no check and start no agent for them.`;
  const fallback = "say in the first line of your reply that the Workflow tool is missing, read the whole request file named in those args, then give the code changes to jev-builder (Agent tool): one for small or coupled work, parallel jev-builder agents with disjoint files for independent pieces; edit yourself only for a trivial one-file edit. Do not silently do it all alone.";
  const hasWorkflow = env.CLAUDE_CODE_DISABLE_WORKFLOWS === "1" ? false : input.hasWorkflowTool;
  const text = hasWorkflow === false
    ? `${call} This session has ${NO_WORKFLOW} that call cannot be made. Instead, ${fallback} Exception: if Workflow is among your deferred tools, it is not missing: load it and make the call. ${followUp}`
    : hasWorkflow
      ? `${call} ${hold} ${followUp}`
      : `${call} ${hold} ${followUp} Only if you have no Workflow tool at all (a deferred tool that only needs loading is not missing, and a call the user declines is not missing either: do not retry it), ${fallback}`;
  return { action: "workflow", requestFile, text, why: scope.why, complex: true, ...(attachmentFiles.length && { attachmentFiles }) };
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
  record("gate", { sessionId: input?.sessionId, action: out.action, why: out.why, complex: complex ?? false, chars: String(input?.prompt ?? "").length });
  return out as GateResult;
}
