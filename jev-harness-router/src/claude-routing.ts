import { createRouter } from "./router.ts";
import { DEFAULT_THRESHOLDS } from "./policy.ts";
import type { RouteDecision } from "./types.ts";
import { createClaudeCandidates } from "./claude-catalog.ts";
import { record } from "./claude-telemetry.ts";
import { PLUGIN_AGENT, PLUGIN_MCP } from "./claude-plugins.ts";
import { agentTools } from "./claude-agent-tools.ts";
import { claudeForkIntent, claudeIntent, hardBan, latestClaudeUserMessage, routerShortcut, userText } from "./claude-intent.ts";

// Installed plugins bring many near-identical skills, which split the classifier's confidence
// among them, so the 0.6 bar tuned on the example catalogue drops many right picks here.
const SKILL_CONFIDENCE = 0.45;

/** Built from our own labels and the status code only: anything a provider says may echo a credential. */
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
) {
  const latestUser = () => latestClaudeUserMessage(transcriptPath, sessionId);
  const forkUser = stage === "fork" ? latestUser() : undefined;
  let intent = stage === "fork" ? claudeForkIntent(message, cwd, forkUser) : claudeIntent(message, cwd);
  // A notification must not switch QA back on after the user turned it off.
  if (stage !== "fork" && !userText(message)) {
    const previous = latestUser();
    intent = { ...intent, disableQa: previous !== undefined && claudeIntent(previous, cwd).disableQa };
  }
  const banned = hardBan(message) || hardBan(forkUser ?? "");
  // A delegated task is always classified; only a ban overrides what the classifier says.
  const skip = stage === "fork" ? null : routerShortcut(message);
  const includeCodex = stage === "prompt" && !banned && !intent.djangoReview && process.env.JEV_CODEX_DISABLED !== "1";
  const relevance = intent.djangoReview ? "Django code review\n" + message : message;
  const { catalog, matched, strongSkill } = createClaudeCandidates(cwd, includeCodex, relevance, transcriptPath, intent.disableQa);
  const router = createRouter({
    catalog,
    deadlineMs: Number(
      process.env.HARNESS_ROUTER_DEADLINE_MS || 7000
    ),
    rerank: false,
    thresholds: { ...DEFAULT_THRESHOLDS, skillConfidence: SKILL_CONFIDENCE },
  });

  // Without the router's judgment, only an unmistakable keyword match names a skill. A status
  // question uses the words of the work it asks about but needs no skill for it.
  const judge = async () => {
    const own = await router.route({ message: relevance });
    return own.source === "fallback" && !intent.statusQuery ? { ...own, skill: own.skill ?? strongSkill } : own;
  };
  // A bare QA toggle asks for nothing, so there is nothing to restrict.
  const toggle = skip === "qa-toggle";
  const shortcut = {
    tier: "fast" as const, model: catalog.modelFor("fast").id, effort: "medium" as const, skill: null, source: "shortcut" as const,
    tools: toggle ? [] : ["Read", "Glob", "Grep"],
    mutability: toggle ? "UNCERTAIN" as const : "READ_ONLY" as const, execution: false, prohibited: banned,
    why: ["The latest user message asks for an answer or a routing preference."],
    telemetry: { totalMs: 0, jevMs: 0, hops: 0, inputTokens: 0, outputTokens: 0, model: null },
    failure: null as string | null,
    providerFailures: [] as NonNullable<RouteDecision["providerFailures"]>,
  };
  let route;
  if (skip) route = shortcut;
  else if (!banned) route = await judge();
  else {
    // A subtask is judged by its own text for a skill. Model and tools stay read-only.
    const own = await judge();
    route = { ...shortcut, skill: own.skill, telemetry: own.telemetry,
      failure: own.failure ?? null, providerFailures: own.providerFailures ?? [],
      why: own.failure ? [...own.why, ...shortcut.why] : shortcut.why };
  }
  const mutability = banned ? "READ_ONLY" as const : route.mutability;
  const readOnly = mutability === "READ_ONLY";
  const mutabilitySource =
    banned ? "hard-ban" :
    skip ?? (route.source === "shortcut" ? "router-shortcut" : route.source === "fallback" ? "fallback" : "classifier");
  // A read-only turn keeps its read tools, and a shell only when something has to be run.
  const offered = !readOnly ? route.tools : route.tools.filter(tool =>
    (catalog.isToolId(tool) && catalog.toolCard(tool).risk === "read") || (tool === "Bash" && route.execution));
  const candidateSkill = intent.djangoReview && catalog.isSkillId("ecc:django-reviewer") ? "ecc:django-reviewer" : route.skill;
  const agent =
    intent.djangoReview ? "jev-opus" :
    candidateSkill === "ecc:orch-fix-defect" ? "jev-sonnet" :
    route.model.toLowerCase().includes("opus") ? "jev-opus" :
    route.model.toLowerCase().includes("haiku") ? "jev-haiku" : "jev-sonnet";
  const allowed = agentTools(cwd, agent);
  const tools = offered.filter(tool => allowed.has(tool) || (stage === "prompt" && tool.startsWith("mcp__plugin_")));
  const skill = allowed.has("Skill") ? candidateSkill : null;
  if (skill && !tools.includes("Skill")) tools.push("Skill");
  const djangoSkill = candidateSkill === "ecc:django-reviewer";
  const pluginAgent = djangoSkill ? undefined : offered.find(tool => tool.startsWith(PLUGIN_AGENT))?.slice(PLUGIN_AGENT.length);
  const mcpServers = offered.filter(tool => tool.startsWith(PLUGIN_MCP)).map(tool => tool.slice(PLUGIN_MCP.length));
  const suggested = catalog.toolIds.filter(tool => matched.has(tool));
  const fallbackPlugins = route.source === "fallback" && !djangoSkill ? {
    skills: allowed.has("Skill") && !intent.statusQuery ? catalog.skillIds.filter(skill => skill.includes(":") && matched.has(skill)).slice(0, 5) : [],
    agents: suggested.filter(tool => tool.startsWith(PLUGIN_AGENT)).slice(0, 4).map(tool => tool.slice(PLUGIN_AGENT.length)),
    mcpServers: suggested.filter(tool => tool.startsWith(PLUGIN_MCP)).slice(0, 4).map(tool => tool.slice(PLUGIN_MCP.length)),
    tools: suggested.filter(tool => tool.startsWith("mcp__plugin_")).slice(0, 4),
  } : null;
  const namedPluginSkill = candidateSkill?.includes(":") && message.toLowerCase().includes(candidateSkill.toLowerCase());
  const requiresClaude = Boolean(pluginAgent || mcpServers.length || namedPluginSkill ||
    (candidateSkill === "ecc:orch-fix-defect" && /\bfix\b|수정|고쳐/i.test(message)) ||
    tools.some(tool => tool.startsWith("mcp__plugin_")));
  let codexMode: "verify" | "fix" | null = null;
  if (includeCodex && !requiresClaude && (route.source === "jev" || route.source === "cache")) {
    // Verification runs in a read-only sandbox, so like Bash it needs only something to run.
    if (route.tools.includes("CodexVerify") && !intent.disableQa && (!readOnly || route.execution)) codexMode = "verify";
    else if (route.tools.includes("CodexFix") && !readOnly) codexMode = "fix";
  }

  const model = intent.djangoReview ? catalog.modelFor("deep").id :
    candidateSkill === "ecc:orch-fix-defect" ? catalog.modelFor("balanced").id : route.model;
  const effort = agent === "jev-haiku" ? "medium" : route.effort;

  const skillDropReason =
    skill ? null :
    candidateSkill ? "agent-lacks-skill-tool" :
    route.failure ? "no-strong-fallback-match" :
    skip && !toggle ? "read-only-shortcut" :
    route.source !== "shortcut" || banned ? "router-selected-none" : "router-shortcut";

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
    tools,
    mutability,
    mutabilitySource,
    execution: route.execution,
    latencyMs: route.telemetry.totalMs,
    inputTokens: route.telemetry.inputTokens,
    outputTokens: route.telemetry.outputTokens,
    failure: route.failure ?? null,
    reason: telemetryReason(route),
  });

  return { route: { ...route, model, effort, skill, tools, mutability }, agent, codexMode, pluginAgent, mcpServers, fallbackPlugins,
    candidateTools: offered, candidateSkill, skillDropReason, ...intent, readOnly,
    // The classifier's mutability decides whether its turn is a status question. A fallback route
    // is never read-only, yet it already treats a status question as one (no skill), so say so.
    statusQuery: intent.statusQuery && (readOnly || route.source === "fallback") };
}
