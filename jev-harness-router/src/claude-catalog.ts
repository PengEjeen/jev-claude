import {
  defineCatalog,
  DEFAULT_CATALOG,
  type ToolCard,
} from "./catalog/index.ts";
import {
  cachedCapabilities, requestText, observedPluginTools, pluginToolCards, rankCapabilities, recommendServers, recommendSkills, shortlist, strongMatch,
  PLUGIN_AGENT, PLUGIN_MCP, type CapabilityCard,
} from "./claude-plugins.ts";
import { isQaCapability } from "./claude-intent.ts";
import { koScores } from "./ko-keywords.ts";

const CODEX_TOOLS = {
  CodexVerify: {
    description: "Delegate independent verification to Codex. Use when the primary deliverable is code review, checking an existing diff against requirements, reproducing a bug without a requested fix, or running existing tests and reporting the result. Explicitly exclude feature implementation, architecture requests, and tests incidental to building a feature.",
    risk: "execute",
  },
  CodexFix: {
    description: "Delegate a focused repair to Codex. Use when the primary deliverable is fixing a reported reproducible bug, regression, or failing test and rerunning the checks. Explicitly exclude verification-only requests, feature implementation, and architecture questions.",
    risk: "execute",
  },
} as const satisfies Record<string, ToolCard>;

export function createClaudeCatalog(...args: Parameters<typeof createClaudeCandidates>) {
  return createClaudeCandidates(...args).catalog;
}

/** The catalog, plus what in it actually matched the message. The rest only fills the list. */
export function createClaudeCandidates(cwd: string, includeCodex = false, fullMessage = "", transcriptPath?: string, disableQa = false) {
  // Matching reads the request, not whatever was pasted around it; one ranking per message is shared below.
  const { text: message, bounded } = requestText(fullMessage);
  const found = cachedCapabilities(cwd);
  const discovered = disableQa ? {
    skills: new Map([...found.skills].filter(([id]) => !isQaCapability(id))),
    agents: new Map([...found.agents].filter(([id]) => !isQaCapability(id))),
    servers: new Map([...found.servers].filter(([id]) => !isQaCapability(id))),
  } : found;
  const observed = observedPluginTools(transcriptPath, discovered.servers);
  const tools: Record<string, ToolCard> = {
    ...DEFAULT_CATALOG.spec.tools,
    ...(includeCodex ? CODEX_TOOLS : {}),
    ...pluginToolCards(discovered.agents, discovered.servers, message),
    ...Object.fromEntries(shortlist(observed, message, 8)),
  };
  if (disableQa) for (const id of Object.keys(tools)) if (isQaCapability(id)) delete tools[id];
  const matching = (cards: Map<string, CapabilityCard>, prefix = "") =>
    rankCapabilities(cards, message).filter(item => item.score > 0).map(item => prefix + item.id);
  const matched = new Set([
    ...matching(discovered.skills), ...matching(discovered.agents, PLUGIN_AGENT),
    ...matching(discovered.servers, PLUGIN_MCP), ...matching(observed),
    ...koScores(message).keys(),
  ]);
  const catalog = defineCatalog({
    ...DEFAULT_CATALOG.spec,
    models: DEFAULT_CATALOG.spec.models.map(model =>
      model.tier === "fast" ? { ...model, id: "claude-haiku-5-5", label: "Haiku 5.5", price: { input: 0.10, output: 0.50 } } :
      model.tier === "balanced" ? { ...model, id: "claude-sonnet-5-6", label: "Sonnet 5.6" } :
      model.tier === "deep" ? { ...model, id: "claude-opus-5-6", label: "Opus 5.6" } :
      model),
    tools,
    skills: Object.fromEntries(shortlist(discovered.skills, message, 64)),
  });
  return { catalog, matched, strongSkill: strongMatch(discovered.skills, message),
    // What is worth naming in a hint: few and sure, where `matched` is anything that shares a word.
    hintedSkills: recommendSkills(discovered.skills, message, 3, bounded), hintedServers: recommendServers(discovered.servers, message) };
}
