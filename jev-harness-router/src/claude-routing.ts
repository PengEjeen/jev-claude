import { createRouter } from "./router.ts";
import { heuristicRoute, isShortcut } from "./heuristic.ts";
import { classifierOff } from "./jev.ts";
import { DEFAULT_THRESHOLDS } from "./policy.ts";
import type { RouteDecision } from "./types.ts";
import { createClaudeCandidates } from "./claude-catalog.ts";
import { record } from "./claude-telemetry.ts";
import { PLUGIN_AGENT, PLUGIN_MCP, USER_SERVER, mcpPrefix } from "./claude-plugins.ts";
import { agentTools } from "./claude-agent-tools.ts";
import { providerGate } from "./provider-block.ts";
import { claudeForkIntent, claudeIntent, hardBan, latestClaudeUserMessage, routerShortcut, userText } from "./claude-intent.ts";
import { banKey, userBan } from "./claude-ban.ts";
import { writeTurn } from "./claude-turn.ts";
import { statSync } from "node:fs";

// Installed plugins bring many near-identical skills, which split the classifier's confidence
// among them, so the 0.6 bar tuned on the example catalogue drops many right picks here.
const SKILL_CONFIDENCE = 0.45;

// A keyword guess at a specialist, used only where the router gave no judgment of its own.
// Mixed asks ("implement and review") stay with the tier-derived agent.
const REVIEW_ASK = /\breview\w*|리뷰|검토|검증/i;
const RESEARCH_ASK = /\bresearch\b|look up|compare\b.*\blibrar|latest version|조사|리서치|찾아봐|최신|선행\s*사례/i;
const WORK_ASK = /\b(?:implement\w*|fix\w*|add|refactor\w*|build|write|update|change\s+(?:the|a|an|this|that|these|those|it|its)|make|remove|delete|rename|create|upgrade|migrate|debug|apply|address|resolve|incorporate)\b|구현|수정|고쳐|고치|추가|만들|리팩터|넣어|바꿔|지워|변경|삭제|업데이트|업그레이드|작성|반영|적용|처리해|대응해|손봐|올려/i;
// A Korean connective stays on the clause before it: "리뷰 말고" negates that clause.
const CLAUSE_BREAK = /[.,;!?\n]|\s(?:and|then)\s|(?<=하고|그리고|말고)/i;
const NEGATED = /^(?:don['’]?t|do not|never|not yet)\b|하지\s*마|말고|[는은]\s*내가|나중에|\blater\b/i;

/** How the lead or a worker is asked to use a recommended skill, everywhere one is recommended. */
export const useSkill = (skill: string) => `call the Skill tool with ${skill}, or state in one line why it does not fit.`;

/** One skill/MCP/agent recommendation per turn, built once from the route; the hook prints it with `recommendationLines`. */
export interface Recommendation {
  /** `forced` only on a name-level keyword match or the classifier's own pick: a hint is never forced. */
  skill?: { name: string; forced: boolean };
  /** Other skills worth considering, never repeating `skill`. */
  hints: string[];
  /** MCP servers, each once, as "name (tool prefix)". */
  mcp: string[];
  /** MCP tools seen in this project. */
  mcpTools: string[];
  /** A separate field so a Direct strategy can drop it. */
  pluginAgent?: string;
}

/** The lines the hook adds for a recommendation; each skill, server and tool is named once. */
export function recommendationLines(rec: Recommendation, o: { classifierOff?: boolean; direct?: boolean; readOnly?: boolean } = {}): string[] {
  const out: string[] = [];
  if (rec.skill) out.push(rec.skill.forced ? `Required: before other work, ${useSkill(rec.skill.name)}` : `Suggested skill: ${rec.skill.name}. If it fits, ${useSkill(rec.skill.name)}`);
  if (rec.mcp.length) out.push(`MCP servers: ${rec.mcp.join(", ")}. Use ToolSearch to find their live tools.`);
  if (o.readOnly) return out;
  if (rec.hints.length) out.push(`${o.classifierOff ? "Keyword-matched plugin skills" : "Plugin skills to consider"}: ${rec.hints.join(", ")}.`);
  if (rec.mcpTools.length) out.push(`MCP tools seen in this project (check availability): ${rec.mcpTools.join(", ")}.`);
  if (rec.pluginAgent && !o.direct) out.push(`If delegating, prefer the installed subagent ${rec.pluginAgent} when permitted.`);
  return out;
}

/** Built from our own labels and the status code only: anything a provider says may echo a credential. */
// "implement and review" asks for both, which the tier decides.
const MIXED_ASK = /(?:\band\b|\bthen\b|하고|한\s*뒤|후에?)\s*\S*\s*(?:review|리뷰|검토|검증)/i;

/**
 * What one clause asks for. In English the first work, review or research word wins, so "Review
 * the parser fix" is a review and "Let's fix the review page" is work; a Korean clause is work
 * when it has a work word anywhere ("입력 검증 로직 넣어줘"). A negated or deferred clause asks for nothing.
 */
function clauseAsk(clause: string, banned: boolean): "review" | "research" | "work" | undefined {
  const text = clause.trim().replace(/^(?:(?:please|can you|could you|just)\s+)+/i, "");
  if (!text || NEGATED.test(text)) return undefined;
  const hangul = /\p{Script=Hangul}/u.test(text);
  // Under a ban nothing may be changed, so a work verb there only names what to look at.
  if (!banned && hangul && WORK_ASK.test(text)) return "work";
  const kinds = [["review", REVIEW_ASK], ["research", RESEARCH_ASK], ["work", banned ? /(?!)/ : WORK_ASK]] as const; // (?!) never matches
  const hits = kinds.flatMap(([kind, pattern]) =>
    [...text.matchAll(new RegExp(pattern.source, "gi"))].map(match => ({ kind, at: match.index })));
  hits.sort((a, b) => a.at - b.at);
  return (hangul ? hits.at(-1) : hits[0])?.kind;
}

/** Any work clause makes the prompt work; otherwise the first review or research clause names it. */
function governingAsk(typed: string, banned: boolean): "review" | "research" | "work" | undefined {
  const asks = typed.split(CLAUSE_BREAK).map(clause => clauseAsk(clause, banned));
  return asks.includes("work") ? "work" : asks.find(Boolean);
}

const mcpLabel = (id: string) => `${id.startsWith(USER_SERVER) ? id.slice(USER_SERVER.length) : id} (${mcpPrefix(id)})`;

function telemetryReason(route: Pick<RouteDecision, "failure" | "providerFailures">): string | null {
  if (!route.failure) return null;
  const providers = route.providerFailures?.map(({ provider, failure, status }) =>
    `${provider} ${failure}${status ? ` HTTP ${status}` : ""}`);
  return providers?.join("; ") || route.failure;
}

export async function routeClaudeTask(
  message: string,
  cwd: string,
  sessionId: string,
  stage: string,
  transcriptPath?: string,
  /** The fork hook's own answers, so neither the user's message nor its ban is looked up twice. */
  fork?: { latestUser: string | undefined; userBanned: boolean },
) {
  const startedAt = Date.now();
  const latestUser = () => latestClaudeUserMessage(transcriptPath, sessionId);
  const forkUser = stage === "fork" ? (fork ? fork.latestUser : latestUser()) : undefined;
  let intent = stage === "fork" ? claudeForkIntent(message, cwd, forkUser) : claudeIntent(message, cwd);
  // A notification must not switch QA back on after the user turned it off.
  if (stage !== "fork" && !userText(message)) {
    const previous = latestUser();
    intent = { ...intent, disableQa: previous !== undefined && claudeIntent(previous, cwd).disableQa };
  }
  // A ban is the classifier's call when it answers, so only a bare QA toggle skips it.
  const skip = stage !== "fork" && routerShortcut(message) === "qa-toggle" ? "qa-toggle" as const : null;
  // A ban rules Codex out below, once it is known.
  const includeCodex = stage === "prompt" && !intent.djangoReview && process.env.JEV_CODEX_DISABLED !== "1";
  const relevance = intent.djangoReview ? "Django code review\n" + message : message;
  const { catalog, matched, strongSkill, hintedSkills, hintedServers } = createClaudeCandidates(cwd, includeCodex, relevance, transcriptPath, intent.disableQa);
  // JEV_PROVIDER=none: no classifier, so no router, state or question text is built; the keyword route below is the whole answer.
  const off = classifierOff();
  const router = off ? undefined : createRouter({
    catalog,
    deadlineMs: Number(
      process.env.HARNESS_ROUTER_DEADLINE_MS || 7000
    ),
    rerank: false,
    gate: providerGate,
    thresholds: { ...DEFAULT_THRESHOLDS, skillConfidence: SKILL_CONFIDENCE },
  });

  // Without the router's judgment, only an unmistakable keyword match names a skill. A status
  // question uses the words of the work it asks about but needs no skill for it.
  type Decided = Awaited<ReturnType<NonNullable<typeof router>["route"]>>;
  const localRoute = (): Decided => {
    const input = { message: relevance };
    const picked = heuristicRoute(input, catalog);
    const telemetry = { totalMs: 0, jevMs: 0, hops: 0, inputTokens: 0, outputTokens: 0, model: null };
    if (isShortcut(input, catalog)) return { ...picked, source: "shortcut", telemetry } as unknown as Decided;
    return { ...picked, source: "fallback", telemetry, failure: "config", providerFailures: [],
      why: ["jev config: JEV classifier is off (JEV_PROVIDER=none)", ...picked.why] } as unknown as Decided;
  };
  const judge = async () => {
    const own = router ? await router.route({ message: relevance }) : localRoute();
    return own.source === "fallback" && !intent.statusQuery ? { ...own, skill: own.skill ?? strongSkill } : own;
  };
  // A bare QA toggle asks for nothing, so there is nothing to restrict.
  const toggle = skip === "qa-toggle";
  const shortcut = {
    tier: "fast" as const, model: catalog.modelFor("fast").id, effort: "medium" as const, skill: null, source: "shortcut" as const,
    tools: toggle ? [] : ["Read", "Glob", "Grep"],
    mutability: toggle ? "UNCERTAIN" as const : "READ_ONLY" as const, execution: false, prohibited: !toggle,
    why: ["The latest user message asks for an answer or a routing preference."],
    telemetry: { totalMs: 0, jevMs: 0, hops: 0, inputTokens: 0, outputTokens: 0, model: null },
    failure: null as string | null,
    providerFailures: [] as NonNullable<RouteDecision["providerFailures"]>,
  };
  const judged = skip ? null : await judge();
  // The classifier's answer on a ban decides when it gave one; the regex only when it did not.
  // A reply that left the ban question out is no answer to it. One that answered it but left
  // something else out falls back, and its ban answer still stands (the heuristic never sets it).
  const answered = judged?.prohibitionAnswered === true;
  const ownBan = judged ? (answered ? judged.prohibited : hardBan(message)) : false;
  // At the fork stage the classifier reads the delegated task. The user's own message was
  // classified by the prompt hook, which recorded its answer.
  const forkUserBan = stage === "fork" && (fork ? fork.userBanned : userBan(sessionId, forkUser));
  const banned = ownBan || forkUserBan;
  let route;
  if (!judged) route = shortcut;
  else if (!banned) route = judged;
  else {
    // A subtask is judged by its own text for a skill; a banned prompt gets none, as before the
    // classifier was asked about bans. Model and tools stay read-only.
    route = { ...shortcut, skill: stage === "fork" ? judged.skill : null, telemetry: judged.telemetry,
      failure: judged.failure ?? null, providerFailures: judged.providerFailures ?? [],
      why: judged.failure ? [...judged.why, ...shortcut.why] : shortcut.why };
  }
  const mutability = banned ? "READ_ONLY" as const : route.mutability;
  // The keyword fallback never judges mutability, so a plain question is read-only by its wording.
  const readOnly = mutability === "READ_ONLY" || (route.source === "fallback" && intent.readOnly);
  const mutabilitySource =
    ownBan && answered ? "classifier-ban" :
    banned ? "hard-ban" :
    skip ?? (route.source === "shortcut" ? "router-shortcut" : route.source === "fallback" ? "fallback" : "classifier");
  // A read-only turn keeps its read tools, and a shell only when something has to be run.
  const offered = !readOnly ? route.tools : route.tools.filter(tool =>
    (catalog.isToolId(tool) && catalog.toolCard(tool).risk === "read") || (tool === "Bash" && route.execution));
  const candidateSkill = intent.djangoReview && catalog.isSkillId("ecc:django-reviewer") ? "ecc:django-reviewer" : route.skill;
  const typed = userText(message);
  const keywordGuess = stage === "prompt" && (route.source === "fallback" || banned);
  // jev-reviewer declares model opus and jev-researcher sonnet; a review nobody may act on goes to jev-architect.
  const ask = governingAsk(typed, banned);
  const specialist = intent.djangoReview || !keywordGuess ? null :
    ask === "review" ? (banned ? ["jev-architect", "deep"] as const : ["jev-reviewer", "deep"] as const) :
    ask === "research" && !banned ? ["jev-researcher", "balanced"] as const : null;
  // The keyword tier can name a read-only agent ("검증", or no hint at all) for plain work.
  const plainWork = keywordGuess && !banned && !intent.djangoReview && ask === "work" && !MIXED_ASK.test(typed);
  const agent =
    intent.djangoReview ? "jev-architect" :
    specialist ? specialist[0] :
    plainWork ? "jev-builder" :
    candidateSkill === "ecc:orch-fix-defect" ? "jev-builder" :
    route.model.toLowerCase().includes("opus") ? "jev-architect" :
    route.model.toLowerCase().includes("haiku") ? "jev-explorer" : "jev-builder";
  const allowed = agentTools(cwd, agent);
  const tools = offered.filter(tool => allowed.has(tool) || (stage === "prompt" && tool.startsWith("mcp__plugin_")));
  const skill = allowed.has("Skill") ? candidateSkill : null;
  if (skill && !tools.includes("Skill")) tools.push("Skill");
  const djangoSkill = candidateSkill === "ecc:django-reviewer";
  const pluginAgent = djangoSkill ? undefined : offered.find(tool => tool.startsWith(PLUGIN_AGENT))?.slice(PLUGIN_AGENT.length);
  const mcpServers = offered.filter(tool => tool.startsWith(PLUGIN_MCP)).map(tool => tool.slice(PLUGIN_MCP.length));
  const suggested = catalog.toolIds.filter(tool => matched.has(tool));
  const fallbackPlugins = route.source === "fallback" && !djangoSkill ? {
    skills: allowed.has("Skill") && !intent.statusQuery ? hintedSkills.filter(skill => skill.includes(":") && catalog.isSkillId(skill)) : [],
    agents: suggested.filter(tool => tool.startsWith(PLUGIN_AGENT)).slice(0, 1).map(tool => tool.slice(PLUGIN_AGENT.length)),
    mcpServers: hintedServers.map(mcpLabel),
    tools: suggested.filter(tool => tool.startsWith("mcp__plugin_")).slice(0, 4),
  } : null;
  const forcedSkill = Boolean(candidateSkill) && (candidateSkill === strongSkill || route.source === "jev" || route.source === "cache" || djangoSkill);
  const servers = [...new Set([...mcpServers.map(id => mcpLabel(id)), ...(fallbackPlugins?.mcpServers ?? [])])];
  const recommendation: Recommendation = {
    ...(candidateSkill ? { skill: { name: candidateSkill, forced: forcedSkill } } : {}),
    hints: (fallbackPlugins?.skills ?? []).filter(name => name !== candidateSkill),
    mcp: servers, mcpTools: fallbackPlugins?.tools ?? [],
    ...((pluginAgent ?? fallbackPlugins?.agents[0]) ? { pluginAgent: pluginAgent ?? fallbackPlugins!.agents[0]! } : {}),
  };
  const namedPluginSkill = candidateSkill?.includes(":") && message.toLowerCase().includes(candidateSkill.toLowerCase());
  const requiresClaude = Boolean(pluginAgent || mcpServers.length || namedPluginSkill ||
    (candidateSkill === "ecc:orch-fix-defect" && /\bfix\b|수정|고쳐/i.test(message)) ||
    tools.some(tool => tool.startsWith("mcp__plugin_")));
  let codexMode: "verify" | "fix" | null = null;
  if (includeCodex && !banned && !requiresClaude && (route.source === "jev" || route.source === "cache")) {
    // Verification runs in a read-only sandbox, so like Bash it needs only something to run.
    if (route.tools.includes("CodexVerify") && !intent.disableQa && (!readOnly || route.execution)) codexMode = "verify";
    else if (route.tools.includes("CodexFix") && !readOnly) codexMode = "fix";
  }

  const model = intent.djangoReview ? catalog.modelFor("deep").id :
    specialist ? catalog.modelFor(specialist[1]).id :
    plainWork ? catalog.modelFor("balanced").id :
    candidateSkill === "ecc:orch-fix-defect" ? catalog.modelFor("balanced").id : route.model;
  const effort = agent === "jev-explorer" ? "medium" : route.effort;

  const skillDropReason =
    skill ? null :
    candidateSkill ? "agent-lacks-skill-tool" :
    banned && stage !== "fork" ? "read-only-shortcut" :
    route.failure ? "no-strong-fallback-match" :
    route.source !== "shortcut" || banned ? "router-selected-none" : "router-shortcut";

  // One ban answer per user message, for every hook of the turn to read.
  if (stage === "prompt" && userText(message)) {
    let transcriptSize = 0;
    try { transcriptSize = transcriptPath ? statSync(transcriptPath).size : 0; } catch { /* no transcript yet */ }
    writeTurn(sessionId, { banKey: banKey(sessionId, message), prohibited: answered ? Boolean(judged?.prohibited) : null, userMessage: message, transcriptSize, startedAt });
  }

  record("route", {
    sessionId,
    stage,
    source: route.source,
    model,
    agent,
    pluginAgent,
    mcpServers,
    codexMode,
    effort,
    candidateSkill,
    skill,
    skillDropReason,
    // The router's confidence in its top skill, when it answered.
    skillConfidence: judged?.skillConfidence ?? null,
    tools,
    mutability,
    mutabilitySource,
    // The ban answer for this user message, for the fork hook. Only the classifier's answer
    // (the regex can always be rerun); null when it gave none, so this submission supersedes
    // an older answer for the same text.
    ...(stage === "prompt" && userText(message)
      ? { banKey: banKey(sessionId, message), prohibited: answered ? Boolean(judged?.prohibited) : null } : {}),
    execution: route.execution,
    latencyMs: route.telemetry.totalMs,
    inputTokens: route.telemetry.inputTokens,
    outputTokens: route.telemetry.outputTokens,
    failure: route.failure ?? null,
    reason: telemetryReason(route),
  });

  return { route: { ...route, model, effort, skill, tools, mutability }, banned, agent, codexMode, pluginAgent, mcpServers, fallbackPlugins, recommendation,
    reason: telemetryReason(route), candidateTools: offered, candidateSkill, skillDropReason, ...intent, readOnly,
    // The classifier's mutability decides whether its turn is a status question. A fallback route
    // is never read-only, yet it already treats a status question as one (no skill), so say so.
    statusQuery: intent.statusQuery && (readOnly || route.source === "fallback") };
}
