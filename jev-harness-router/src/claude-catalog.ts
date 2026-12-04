import {
  defineCatalog,
  DEFAULT_CATALOG,
  type ToolCard,
} from "./catalog/index.ts";
import { discoverClaudeCapabilities, observedPluginTools, pluginToolCards, shortlist } from "./claude-plugins.ts";
import { isQaCapability } from "./claude-intent.ts";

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

export function createClaudeCatalog(cwd: string, includeCodex = false, message = "", transcriptPath?: string, disableQa = false) {
  const discovered = discoverClaudeCapabilities(cwd);
  if (disableQa) {
    for (const capabilities of [discovered.skills, discovered.agents, discovered.servers]) {
      for (const id of capabilities.keys()) if (isQaCapability(id)) capabilities.delete(id);
    }
  }
  const tools: Record<string, ToolCard> = {
    ...DEFAULT_CATALOG.spec.tools,
    ...(includeCodex ? CODEX_TOOLS : {}),
    ...pluginToolCards(discovered.agents, discovered.servers, message),
    ...Object.fromEntries(shortlist(observedPluginTools(transcriptPath, discovered.servers), message, 8)),
  };
  if (disableQa) for (const id of Object.keys(tools)) if (isQaCapability(id)) delete tools[id];
  return defineCatalog({
    ...DEFAULT_CATALOG.spec,
    models: DEFAULT_CATALOG.spec.models.map(model => model.tier === "fast" ? {
      ...model,
      id: "claude-haiku-5-5",
      label: "Haiku 5.5",
      price: { input: 0.10, output: 0.50 },
    } : model),
    tools,
    skills: Object.fromEntries(shortlist(discovered.skills, message, 64)),
  });
}
