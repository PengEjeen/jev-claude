import { mkdirSync, readdirSync, readFileSync, renameSync, statSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";
import { validId } from "./claude-turn.ts";
import { claimFork } from "./claude-fork-claim.ts";

export type Strategy = "direct" | "delegate" | "parallel" | "pipeline";
export interface StrategyResult { strategy: Strategy; pieces: string[]; confidence: "high" | "low"; reason: string; workflow: boolean; explicitDelegation: boolean; turnId?: string; savedAt?: number; denied?: boolean }

// shortcut: every number and word list here is a starting heuristic, not a rule; the lead's judgment decides. Tune from logged `strategy` fields.
const LIST_ITEM = /^\s*(?:\d+[.)]|[-*•])\s+(\S.*)$/gm;
const SEQUENTIAL = /\b(?:then|after that|afterwards|based on (?:the )?(?:result|output|finding)s?)\b|먼저|그다음|그 다음|이후|한 뒤|그런 뒤|하고 나서|결과를 (?:바탕|토대)/i;
const SEQ_SPLIT = /\s*(?:,\s*)?(?:\bthen\b|\bafter that\b|\bafterwards\b|먼저|그다음|그 다음|이후(?:에)?|한 뒤(?:에)?|그런 뒤(?:에)?)\s*/i;
const QUESTION = /\?\s*$|^\s*(?:what|how|why|where|which|who|when|is|are|does|do|can|왜|무엇|뭐|어떻게|어디|언제|어느)\b/i;
const HEAVY_READ = /\b(?:investigate|analy[sz]e|audit|survey|research)\b|조사|분석|리서치|감사/i;
const ACTION = /\b(?:add|implement|create|fix|write|build|update|refactor|migrate|remove)\b|rename|구현|추가|수정|만들|작성|리팩|변경|고쳐|고치|바꿔/i;
// direct/high needs a small named target and no sign of real work; shortcut: word lists, widen from logged strategies.
const SMALL = /\b(?:typo|rename|comment|variable|import|spelling|wording|version)\b|오타|이름|주석|변수|문구|버전|철자|\w\.\w{1,5}\b/i;
const BROAD = /\b(?:bugs?|fail\w*|flak\w*|crash\w*|errors?|perf\w*|faster|slow\w*|rewrite|refactor|feature|migrate|sdk|service)\b|버그|에러|오류|성능|느[리려]|빠르|재작성|기능|서비스/i;
const ENDS_WITH_VERB = /\b(?:add|implement|create|fix|write|build|update|refactor|migrate|remove|rename)$/i;
const SCOPE = /\b(?:implement|refactor|migrate|multiple|several|all|every|across|files?)\b|구현|리팩|여러|모든|전체|파일/i;
const INLINE_SPLIT = /\s*(?:,|;|\band\b|및|그리고|[와과](?=\s))\s*/i;
const EXPLICIT = /\bagents?\b|에이전트|subagent|jev-|병렬|parallel|delegat|위임|workflow|워크플로우|팀/i;
const STALE = 10 * 60 * 1000; // not above the claimFork TTL
const PRUNE = 24 * 60 * 60 * 1000;
const MANY = 10;
const SHORT = 120;

const clean = (items: (string | undefined)[]) => items.map(s => s?.replace(/[.\s]+$/, "").replace(/[,\s]+(?:and|및|그리고)$/i, "").trim()).filter((s): s is string => !!s && s.length >= 3);

export function pickStrategy(prompt: string, opts: { readOnly?: boolean } = {}): StrategyResult {
  const text = prompt.trim();
  const make = (strategy: Strategy, confidence: "high" | "low", reason: string, pieces: string[] = [], workflow = false): StrategyResult =>
    ({ strategy, pieces, confidence, reason, workflow, explicitDelegation: EXPLICIT.test(text) });
  if (opts.readOnly) return make("direct", "high", "read-only turn");

  const listed = clean([...text.matchAll(LIST_ITEM)].map(m => m[1]));
  const sequential = SEQUENTIAL.test(text);
  if (listed.length >= 2) {
    return sequential && !/^\s*(?:\d+[.)])/m.test(text) ? make("pipeline", "high", "sequential markers", listed)
      : make("parallel", "high", `${listed.length} listed items`, listed, listed.length >= MANY);
  }
  if (sequential) {
    const steps = clean(text.split(SEQ_SPLIT));
    if (steps.length >= 2) return make("pipeline", "high", "sequential markers", steps);
  }
  const bulk = text.match(/\b(\d{2,})\s+(?:files|modules|components|endpoints|tests|pages|items)\b|(\d{2,})\s*개\s*(?:의\s*)?(?:파일|모듈|컴포넌트|엔드포인트|테스트|페이지)/i);
  if (bulk && Number(bulk[1] ?? bulk[2]) >= MANY) return make("parallel", "high", `${bulk[1] ?? bulk[2]} same-kind items`, [], true);
  if (QUESTION.test(text) && !ACTION.test(text)) return make("direct", "high", "question");
  if (HEAVY_READ.test(text)) return make("delegate", "high", "self-contained investigation");
  if (ACTION.test(text)) {
    const parts = clean(text.split(INLINE_SPLIT));
    if (parts.filter(x => ACTION.test(x) && !ENDS_WITH_VERB.test(x)).length >= 2) return make("parallel", "low", "enumerated items", parts);
  }
  if (ACTION.test(text) && SMALL.test(text) && !BROAD.test(text) && text.length < SHORT && !SCOPE.test(text)) return make("direct", "high", "short and small");
  return make("direct", "low", "unclear");
}

/** The one policy line for a decision; undefined when the generic paragraph should stay. */
export function strategyLine(r: StrategyResult): string | undefined {
  if (r.confidence === "low") return;
  const shown = r.pieces.slice(0, 4).map(p => p.slice(0, 40)).join("; ");
  const n = r.pieces.length;
  if (r.strategy === "direct") return "Strategy: direct, do not call agents.";
  if (r.strategy === "delegate") return "Strategy: delegate, one jev-explorer or jev-researcher for the read-heavy part; use its report.";
  const mode = r.strategy;
  if (r.workflow || n >= 3) {
    return `Strategy: ${mode} via workflow${n ? `, ${n} pieces (${shown})` : ""}: Workflow({name:"jev-fanout", args:{mode:"${mode}", pieces:[{title,prompt,files}]}}).`;
  }
  return mode === "parallel"
    ? `Strategy: parallel, ${n} pieces (${shown}): one jev-builder each in one message, disjoint files, you write shared files last.`
    : `Strategy: pipeline${n ? ` (${shown})` : ""}: run in order, pass each report on.`;
}

const strategyPath = (sessionId: string) => join(claudeConfigDir(), "jev-router", "strategy", `${sessionId}.json`);

function writeStrategy(sessionId: string, data: object): void {
  const path = strategyPath(sessionId);
  mkdirSync(join(path, ".."), { recursive: true });
  const temp = `${path}.${process.pid}.tmp`;
  writeFileSync(temp, JSON.stringify(data), { mode: 0o600 });
  renameSync(temp, path);
}

/** Verdict that never triggers the guard: for turns that are not routed. */
export const unrouted = (reason: string): StrategyResult => ({ strategy: "direct", pieces: [], confidence: "low", reason, workflow: false, explicitDelegation: false });

export function saveStrategy(sessionId: string, result: StrategyResult): void {
  if (!validId(sessionId)) return;
  try {
    const savedAt = Date.now();
    writeStrategy(sessionId, { ...result, savedAt, turnId: `${savedAt}-${process.pid}`, denied: false });
    const dir = join(strategyPath(sessionId), "..");
    for (const f of readdirSync(dir)) {
      try { if (savedAt - statSync(join(dir, f)).mtimeMs > PRUNE) unlinkSync(join(dir, f)); } catch { /* raced */ }
    }
  } catch { /* an optimisation and a log: never fail the hook */ }
}

export function loadStrategy(sessionId: string): StrategyResult | undefined {
  if (!validId(sessionId)) return;
  try {
    const r = JSON.parse(readFileSync(strategyPath(sessionId), "utf8"));
    return typeof r?.strategy === "string" && Array.isArray(r.pieces) ? r : undefined;
  } catch { return; }
}

export const DIRECT_DENY = (reason: string) =>
  `This task was judged simple (${reason}). Do it directly. If an agent is truly needed, say why in one line and call again.`;

/** Soft guard: the first jev-* agent call of a turn judged direct/high is denied once; the retry passes. */
export function directGuard(sessionId: string, skip?: string): { verdict: string; reason?: string } {
  if (skip) return { verdict: `skipped:${skip}` };
  const r = loadStrategy(sessionId);
  if (!r) return { verdict: "skipped:no-strategy" };
  if (typeof r.savedAt !== "number" || Date.now() - r.savedAt > STALE || !r.turnId) return { verdict: "skipped:stale" };
  if (r.strategy !== "direct" || r.confidence !== "high") return { verdict: "skipped:not-direct" };
  if (r.explicitDelegation) return { verdict: "skipped:explicit" };
  if (r.reason === "read-only turn") return { verdict: "skipped:read-only" };
  if (r.denied || !claimFork(sessionId, `direct\0${r.turnId}`)) return { verdict: "passed" };
  try { writeStrategy(sessionId, { ...r, denied: true }); } catch { /* the claim still limits a repeat */ }
  return { verdict: "denied", reason: DIRECT_DENY(r.reason) };
}
