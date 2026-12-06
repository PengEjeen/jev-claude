import { createRouter } from "./router.ts";
import { createClaudeCatalog } from "./claude-catalog.ts";
import { record } from "./claude-telemetry.ts";
import { PLUGIN_AGENT, PLUGIN_MCP } from "./claude-plugins.ts";
import { agentTools } from "./claude-agent-tools.ts";
import { claudeIntent, latestClaudeUserMessage } from "./claude-intent.ts";

export async function routeClaudeTask(
  message: string,
  cwd: string,
  sessionId: string,
  stage: string,
  transcriptPath?: string,
) {
  const latestUser = stage === "fork" ? latestClaudeUserMessage(transcriptPath, sessionId) : undefined;
  const intent = claudeIntent(message, cwd, latestUser);
  const includeCodex = stage === "prompt" && !intent.readOnly && !intent.djangoReview && process.env.JEV_CODEX_DISABLED !== "1";
  const relevance = intent.djangoReview ? "Django code review\n" + message : message;
  const catalog = createClaudeCatalog(cwd, includeCodex, relevance, transcriptPath, intent.disableQa);
  const router = createRouter({
    catalog,
    deadlineMs: Number(
      process.env.HARNESS_ROUTER_DEADLINE_MS || 7000
    ),
    rerank: false,
  });

  const route = intent.readOnly ? {
    tier: "fast" as const, model: catalog.modelFor("fast").id, effort: "medium" as const, skill: null, source: "shortcut" as const,
    tools: /\bqa\b/i.test(message) && intent.disableQa ? [] : ["Read", "Glob", "Grep"],
    why: ["The latest user message asks for an answer or a routing preference."],
    telemetry: { totalMs: 0, jevMs: 0, hops: 0, inputTokens: 0, outputTokens: 0, model: null },
  } : await router.route({ message: relevance });
  const candidateSkill = intent.djangoReview && catalog.isSkillId("ecc:django-reviewer") ? "ecc:django-reviewer" : route.skill;
  const agent =
    intent.djangoReview ? "jev-opus" :
    candidateSkill === "ecc:orch-fix-defect" ? "jev-sonnet" :
    route.model.toLowerCase().includes("opus") ? "jev-opus" :
    route.model.toLowerCase().includes("haiku") ? "jev-haiku" : "jev-sonnet";
  const allowed = agentTools(cwd, agent);
  const tools = route.tools.filter(tool => allowed.has(tool) || (stage === "prompt" && tool.startsWith("mcp__plugin_")));
  const skill = allowed.has("Skill") ? candidateSkill : null;
  if (skill && !tools.includes("Skill")) tools.push("Skill");
  const djangoSkill = candidateSkill === "ecc:django-reviewer";
  const pluginAgent = djangoSkill ? undefined : route.tools.find(tool => tool.startsWith(PLUGIN_AGENT))?.slice(PLUGIN_AGENT.length);
  const mcpServers = route.tools.filter(tool => tool.startsWith(PLUGIN_MCP)).map(tool => tool.slice(PLUGIN_MCP.length));
  const fallbackPlugins = route.source === "fallback" && !djangoSkill ? {
    skills: allowed.has("Skill") ? catalog.skillIds.filter(skill => skill.includes(":")).slice(0, 5) : [],
    agents: catalog.toolIds.filter(tool => tool.startsWith(PLUGIN_AGENT)).slice(0, 4).map(tool => tool.slice(PLUGIN_AGENT.length)),
    mcpServers: catalog.toolIds.filter(tool => tool.startsWith(PLUGIN_MCP)).slice(0, 4).map(tool => tool.slice(PLUGIN_MCP.length)),
    tools: catalog.toolIds.filter(tool => tool.startsWith("mcp__plugin_")).slice(0, 4),
  } : null;
  const namedPluginSkill = candidateSkill?.includes(":") && message.toLowerCase().includes(candidateSkill.toLowerCase());
  const requiresClaude = Boolean(pluginAgent || mcpServers.length || namedPluginSkill ||
    (candidateSkill === "ecc:orch-fix-defect" && /\bfix\b|수정|고쳐/i.test(message)) ||
    tools.some(tool => tool.startsWith("mcp__plugin_")));
  let codexMode: "verify" | "fix" | null = null;
  if (includeCodex && !requiresClaude && (route.source === "jev" || route.source === "cache")) {
    if (route.tools.includes("CodexVerify")) codexMode = "verify";
    else if (route.tools.includes("CodexFix")) codexMode = "fix";
  }

  const model = intent.djangoReview ? catalog.modelFor("deep").id :
    candidateSkill === "ecc:orch-fix-defect" ? catalog.modelFor("balanced").id : route.model;
  const effort = agent === "jev-haiku" ? "medium" : route.effort;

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
    skill,
    tools,
    latencyMs: route.telemetry.totalMs,
    inputTokens: route.telemetry.inputTokens,
    outputTokens: route.telemetry.outputTokens,
    failure: route.failure ?? null,
  });

  return { route: { ...route, model, effort, skill, tools }, agent, codexMode, pluginAgent, mcpServers, fallbackPlugins,
    candidateTools: route.tools, candidateSkill, ...intent };
}
