import type { PlanTask } from "./claude-plan-types.ts";

export type Strategy = "direct" | "delegate" | "parallel" | "pipeline";
// parallel + low confidence means "candidate": independent areas were found in a spec, the lead checks the code before it splits.
// tasks: one structured task per candidate area (regex-proposed, the lead confirms the real split). complex: confirm a plan before the first edit.
export interface StrategyResult { strategy: Strategy | "undecided"; pieces: string[]; confidence: "high" | "low"; reason: string; workflow: boolean; shared?: string[]; tasks?: PlanTask[]; complex: boolean }

// shortcut: every number and word list here is a starting heuristic, not a rule; the lead's judgment decides. Tune from logged `strategy` fields.
const LIST_ITEM = /^\s*(?:\d+[.)]|[-*•])\s+(\S.*)$/gm;
// Dependency: the later piece needs the earlier one's result.
const SEQUENTIAL = /\b(?:then|after that|afterwards|followed by|once (?:that|this|it)|based on (?:the )?(?:result|output|finding)s?|(?:using|from) (?:the )?(?:result|output) of|(?:step|item) \d+'s)\b|먼저|그다음|그 다음|이후|한 뒤|그런 뒤|하고 나서|끝나면|결과를 (?:바탕|토대)|위 결과|앞 단계/i;
const SEQ_SPLIT = /\s*(?:,\s*)?(?:\bthen\b|\bafter that\b|\bafterwards\b|먼저|그다음|그 다음|이후(?:에)?|한 뒤(?:에)?|그런 뒤(?:에)?)\s*/i;
const QUESTION = /\?\s*$|^\s*(?:what|how|why|where|which|who|when|is|are|does|do|can|왜|무엇|뭐|어떻게|어디|언제|어느)\b/i;
const HEAVY_READ = /\b(?:investigate|analy[sz]e|audit|survey|research)\b|조사|분석|리서치|감사/i;
const BREADTH = /\b(?:across|entire|whole|codebase|monorepo|repo(?:sitory)?|modules?|packages?|all (?:the )?\w+s|every)\b|전체|전반|모든|여러|코드베이스|모듈|패키지/i;
const ACTION = /\b(?:add|implement|create|fix|write|update|refactor|migrate|remove|rename|replace|convert|build (?:an?|me))\b|구현|추가|수정|만들|작성|리팩|변경|고쳐|고치|바꿔/i;
// Same edit repeated in many places: a script or batch edit beats agents.
const REPEAT = /\b(?:rename|replace|change|update|convert|migrate|swap)\b[^.\n]*\b(?:everywhere|all (?:occurrences|usages|uses|references|instances|files)|every (?:file|occurrence|usage|place)|across (?:the )?(?:repo|codebase|project)|\d{2,}\s+(?:files|modules|components|endpoints|tests|pages|items))\b|\b(?:replace|rename) all\b|\bupdate every\b|일괄|(?:전부|모두|다|전체)\s*(?:바꿔|바꾸|변경|교체|치환|수정)|\d{2,}\s*개\s*(?:의\s*)?(?:파일|모듈|컴포넌트|엔드포인트|테스트|페이지)/i;
// direct/high needs a small named target and no sign of real work; shortcut: word lists, widen from logged strategies.
const SMALL = /\b(?:typo|rename|comment|variable|import|spelling|wording|version)\b|오타|이름|주석|변수|문구|버전|철자/i;
// An item that builds on another's output; shortcut: wording list, widen from logged strategies.
const DEPENDS = /\b(?:on top of|builds? on|(?:uses?|using|calls?) (?:that|this|those|it|the))\b|그걸 쓰는|그것을 쓰는|그\s+\S+[를을]\s*쓰는|위에/i;
const BROAD = /\b(?:bugs?|fail\w*|flak\w*|crash\w*|errors?|perf\w*|faster|slow\w*|rewrite|refactor|feature|migrate|sdk|service)\b|버그|에러|오류|성능|느[리려]|빠르|재작성|기능|서비스/i;
const SCOPE = /\b(?:implement|refactor|migrate|multiple|several|all|every|across|files?)\b|구현|리팩|여러|모든|전체|파일/i;
const FILE = /[\w./-]+\.\w{1,5}\b/g;
const MANY = 10;
const STRUCT = /^#{1,6}\s|^\s*\|.*\|\s*$/m; // headings or tables: analyse the structure, never split the prose
// Structured specs (headings): each section is a candidate work area; every number here is a starting heuristic.
const HEADING = /^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$/gm;
const NOT_AREA = /^(?:\d+[.)]\s*)?(?:(?:overview|background|context|goals?|non-goals?|out of scope|general|conventions?|constraints?|compat\w*|notes?|summary|references?|appendix|acceptance|rules?)(?![A-Za-z])|배경|개요|목표|공통|규칙|제약|호환|참고|연구|근거)/i;
const LABEL = /^(?:ticket|task|phase|step|stage|part|feature|story|epic|티켓|작업|단계|기능)[ \t]*[A-Za-z0-9가-힣]{1,3}(?![A-Za-z가-힣])/i;
const AREA_DEP = /\b(?:depends? on|builds? on|on top of|blocked by|prerequisite|requires? (?:the )?(?:result|output) of)\b|선행 작업|의존|전제 조건/i;
const MIME = /^(?:application|text|image|multipart|audio|video)\//i;
// A request that should confirm a plan before its first edit; starting heuristics, tune from logged plans.
const COMPLEX_AREAS = 2; // candidate areas found
const COMPLEX_ITEMS = 2; // substantial free-text work items; text length never decides
const REQ_MAX = 4000; // requirement text kept per task
const FILES_MAX = 12;
// Task difficulty score, starting heuristics: code locations (2+ = 1, 5+ = 2) + risk words (1 = 1, 2+ = 2) + depends on another task (1); 0 low, 1-2 medium, 3+ high.
const BLOCK = new RegExp(`^[ \\t]*(?:${LABEL.source.slice(1)}|\\(\\d+\\)|[A-Z][.)])(?=[\\s:.)-]|$)`, "gim");
// Clause boundaries: newline, ';', sentence end, English connectors before a new action verb, Korean connectors (the verb comes last there).
const CLAUSE = new RegExp(`\\n+|;|(?<=[.!?。])\\s+|\\s+(?:and also|and|also|plus)\\s+(?=${ACTION.source})|\\s*(?:그리고|또한|및|하고)\\s+`, "i");
const CLAUSE_WORDS = 3; // a clause shorter than this is a noun phrase ("remove buttons"), not a work item
const RISK = /\b(?:auth\w*|permissions?|payments?|money|billing|delete|deletion|migrat\w+|concurren\w+|secrets?|passwords?|security)\b|권한|결제|삭제|마이그레이션|동시성|보안/gi;

/** Code locations a section names: paths, endpoints and files in code spans or bare. A single bare word is not one. */
function loci(text: string, keepCase = false): Set<string> {
  const out = new Set<string>();
  const add = (raw: string, bare: boolean) => {
    const t = raw.replace(/^[A-Z]{3,7}\s+/, "").replace(/[.,;:)]+$/, "");
    if (!/^[\w./{}:*@-]+$/.test(t) || MIME.test(t) || /^\.+$/.test(t)) return;
    const segs = t.split("/").filter(Boolean).length;
    if (!(/\.[A-Za-z]\w{0,4}$/.test(t) || segs >= (bare ? 3 : 2))) return;
    out.add(keepCase ? t : t.toLowerCase().replace(/\{[^}]*\}|:\w+/g, "*"));
  };
  for (const m of text.matchAll(/`([^`\n]+)`/g)) add(m[1] ?? "", false);
  for (const m of text.matchAll(/(?<![\w`/.-])((?:[\w.-]+\/)+[\w.{}:-]+)/g)) add(m[1] ?? "", true);
  return out;
}

interface Area { title: string; body: string; label: string | undefined; loci: Set<string> }

/** Sibling sections that look like separate work items: a heading level with 2+ non-generic sections that name code and an action (in the section or the text before the first heading). */
function specAreas(text: string): Area[] | undefined {
  const hs = [...text.matchAll(HEADING)].map(m => ({ level: (m[1] ?? "").length, title: (m[2] ?? "").trim(), start: m.index ?? 0, end: (m.index ?? 0) + m[0].length }));
  // A spec often states the action once up front ("Implement the tickets below") and the sections only describe contracts.
  const preamble = text.slice(0, hs[0]?.start ?? 0);
  for (const level of [...new Set(hs.map(h => h.level))].sort((a, b) => a - b)) {
    const shallow = hs.filter(h => h.level <= level);
    const areas = hs.filter(h => h.level === level && !NOT_AREA.test(h.title)).map(h => {
      const next = shallow.find(b => b.start > h.start);
      const body = text.slice(h.end, next ? next.start : text.length);
      return { title: h.title, body, label: LABEL.exec(h.title)?.[0].toLowerCase().replace(/\s+/g, " "), loci: loci(body) };
    }).filter(a => a.loci.size > 0 && (ACTION.test(a.body) || ACTION.test(preamble)));
    if (areas.length >= 2) return areas;
  }
}

/** One task per candidate area, the body kept verbatim; files stay empty until the lead confirms them in the repo. */
function planTasks(areas: Area[], refs: number[][]): PlanTask[] {
  const slugs = areas.map(a => a.label?.replace(/[^a-z0-9가-힣]+/g, "-").replace(/^-|-$/g, ""));
  const ids = slugs.every(Boolean) && new Set(slugs).size === slugs.length ? (slugs as string[]) : areas.map((_, i) => `t${i + 1}`);
  return areas.map((a, i) => {
    const body = a.body.trim();
    const readOnly = !ACTION.test(body);
    const risks = new Set((body.match(RISK) ?? []).map(w => w.toLowerCase())).size;
    const n = loci(body, true).size;
    const score = (n >= 5 ? 2 : n >= 2 ? 1 : 0) + Math.min(risks, 2) + ((refs[i] ?? []).length ? 1 : 0);
    return {
      id: ids[i] as string, title: a.title, requirement: body.slice(0, REQ_MAX),
      expectedFiles: [...loci(body, true)].slice(0, FILES_MAX), files: [], readOnly,
      dependsOn: (refs[i] ?? []).map(j => ids[j] as string),
      difficulty: score >= 3 ? "high" : score >= 1 ? "medium" : "low",
      risk: risks >= 2 ? "high" : risks === 1 ? "medium" : "low",
      agent: readOnly ? "jev-explorer" : "jev-builder", owner: "worker",
    };
  });
}

/** A heading- or table-structured request: analyse its areas instead of splitting its prose. */
function structured(text: string, make0: (...a: [Strategy | "undecided", "high" | "low", string, string[]?, boolean?]) => StrategyResult): StrategyResult {
  if (!ACTION.test(text)) return make0("undecided", "low", "reference material");
  const areas = specAreas(text);
  if (!areas) return make0("undecided", "low", "no separate work areas found");
  const titles = areas.map(a => a.title.slice(0, 60));
  // Dependency: an area names another's label, or says it depends on something.
  const refs = areas.map((a, i) => areas.flatMap((b, j) => i !== j && b.label && new RegExp(`\\b${b.label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(" ", "\\s*")}(?![A-Za-z0-9])`, "i").test(a.body) ? [j] : []));
  const edges = areas.flatMap((a, i) => (refs[i] ?? []).map(j => `${a.title.slice(0, 20)} after ${(areas[j] as Area).title.slice(0, 20)}`));
  const tasks = planTasks(areas, refs);
  const make = (...a: Parameters<typeof make0>) => ({ ...make0(...a), tasks });
  const dependent = edges.length > 0 || areas.some(a => AREA_DEP.test(a.body));
  if (dependent) return make("pipeline", "high", `areas depend on each other${edges.length ? `: ${edges.slice(0, 3).join("; ")}` : ""}`, titles);
  const count = new Map<string, number>();
  for (const a of areas) for (const l of a.loci) count.set(l, (count.get(l) ?? 0) + 1);
  const shared = [...count].filter(([, n]) => n > 1).map(([l]) => l);
  if (areas.every(a => [...a.loci].some(l => shared.includes(l)))) return make("direct", "high", "areas share the same files");
  return { ...make("parallel", "low", `${areas.length} candidate areas found by pattern, lead verifies the code`, titles, false), shared: shared.slice(0, 3) };
}

const clean = (items: (string | undefined)[]) => items.map(s => s?.replace(/[.\s]+$/, "").replace(/[,\s]+(?:and|및|그리고)$/i, "").trim()).filter((s): s is string => !!s && s.length >= 3);

/** Separate work items in free text: list items, else labeled blocks, else action clauses; [] when fewer than 2. */
function workItems(text: string): string[] {
  const listed = clean([...text.matchAll(LIST_ITEM)].map(m => m[1]));
  if (listed.length >= 2) return listed;
  const marks = [...text.matchAll(BLOCK)].map(m => m.index ?? 0);
  const blocks = clean(marks.map((at, i) => text.slice(at, marks[i + 1])));
  if (blocks.length >= 2) return blocks;
  const clauses = clean(text.split(CLAUSE).filter(c => ACTION.test(c) && c.trim().split(/\s+/).length >= CLAUSE_WORDS));
  return clauses.length >= 2 ? clauses : [];
}
const tiny = (s: string) => SMALL.test(s) && !BROAD.test(s);

/** Positive evidence that a request is simple (reason string), else undefined. Content only; never text length. */
export function simpleEvidence(text: string, r: StrategyResult): string | undefined {
  if (r.complex) return;
  if (r.strategy === "direct" && r.confidence === "high") {
    if (r.reason.startsWith("same pattern")) return "batch edit";
    if (r.reason === "short and small") return "small target";
  }
  // One item on concrete files only (no directory, glob or open-ended problem word) is a limited change.
  const words = text.replace(FILE, " "); // a path like "service.ts" must not trip the word lists
  const places = loci(text, true);
  const concrete = [...places].every(l => /\.[A-Za-z]\w{0,4}$/.test(l) && !/[*{}:]/.test(l)) && !/[\w.-]\/(?![\w.{}:*@-])|\*/.test(text);
  if (places.size > 0 && concrete && ACTION.test(text) && !BREADTH.test(words) && !SCOPE.test(words) && !BROAD.test(words)) return "named target";
}

export function pickStrategy(prompt: string, opts: { readOnly?: boolean } = {}): StrategyResult {
  const r = route(prompt, opts);
  const text = prompt.trim();
  const substantial = STRUCT.test(text) ? 0 : workItems(text).filter(s => !tiny(s)).length;
  // The small, script and question cases stay direct without a plan; "areas share the same files" is still a big request.
  const trivial = r.strategy === "direct" && r.confidence === "high" && r.reason !== "areas share the same files";
  const big = (r.tasks?.length ?? 0) >= COMPLEX_AREAS || substantial >= COMPLEX_ITEMS || ((r.strategy === "parallel" || r.strategy === "pipeline") && r.pieces.length >= 2);
  r.complex = !opts.readOnly && !trivial && ACTION.test(text) && !QUESTION.test(text) && big;
  return r;
}

function route(prompt: string, opts: { readOnly?: boolean }): StrategyResult {
  const text = prompt.trim();
  const make = (strategy: Strategy | "undecided", confidence: "high" | "low", reason: string, pieces: string[] = [], workflow = false): StrategyResult =>
    ({ strategy, pieces, confidence, reason, workflow, complex: false });
  if (STRUCT.test(text)) return structured(text, make);

  const listed = clean([...text.matchAll(LIST_ITEM)].map(m => m[1]));
  if (SEQUENTIAL.test(text)) {
    const steps = listed.length >= 2 ? listed : clean(text.split(SEQ_SPLIT));
    if (steps.length >= 2) return make("pipeline", "high", "sequential markers", steps);
  }
  if (!opts.readOnly && REPEAT.test(text)) return make("direct", "high", "same pattern in many places: script or batch edit");
  if (HEAVY_READ.test(text) && BREADTH.test(text) && !ACTION.test(text)) return make("delegate", "high", "broad investigation, no edits");
  if (QUESTION.test(text) && !ACTION.test(text)) return make("direct", "high", "question");
  if (opts.readOnly) return make("undecided", "low", "read-only, unclear scope");
  if (listed.length >= MANY && new Set(listed.map(s => s.split(/\s+/)[0]?.toLowerCase())).size === 1) return make("direct", "high", "same pattern in many places: script or batch edit");
  const items = workItems(text);
  if (items.filter(t => !tiny(t)).length >= 2) {
    if (items.some(t => DEPENDS.test(t))) return make("pipeline", "high", "items build on each other", items);
    // Independent: every item names its own file, no file named by two items; shared files are one piece of work.
    const files = items.map(t => new Set(t.match(FILE)));
    const sharedFile = files.some((a, i) => files.some((b, j) => i < j && [...a].some(f => b.has(f))));
    if (files.every(f => f.size) && !sharedFile && !items.some(tiny) && new Set(items.map(t => t.toLowerCase())).size === items.length) {
      return make("parallel", "high", `${items.length} independent items`, items, items.length >= MANY);
    }
    if (sharedFile) return make("direct", "high", "areas share the same files");
    return make("parallel", "low", `${items.length} candidate work items, scope unverified`, items);
  }
  if (ACTION.test(text) && SMALL.test(text) && !BROAD.test(text) && !SCOPE.test(text)) return make("direct", "high", "short and small");
  return make("undecided", "low", "unclear");
}

/** The one policy line for a decision; undefined when the generic probe line should stay. */
export function strategyLine(r: StrategyResult): string | undefined {
  if (r.strategy === "parallel" && r.confidence === "low") {
    const short = (t: string) => (t.length <= 36 ? t : `${t.slice(0, 36).replace(/\s+\S*$/, "")}…`);
    const named = r.pieces.slice(0, 4).map(short).join("; ");
    return `Strategy: parallel candidate, ${r.pieces.length} areas (${named}). Read each area's code first: if their files are disjoint and none needs another's output, run one jev-builder per area in one message${r.pieces.length >= 3 ? ' (or Workflow({name:"jev-fanout"}))' : ""} and write shared files last yourself; if they share code or one worker is faster, do it directly.${r.shared?.length ? ` Shared: ${r.shared.join(", ")}.` : ""}`;
  }
  if (r.confidence === "low" || r.strategy === "undecided") return;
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
