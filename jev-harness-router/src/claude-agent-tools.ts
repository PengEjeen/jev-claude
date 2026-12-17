import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ancestorsOf, claudeConfigDir } from "./claude-plugins.ts";

// Old names of renamed agents: install.sh keeps a customised one, so hooks must treat it as its new name.
const RENAMED: Record<string, string> = { "jev-haiku": "jev-explorer", "jev-sonnet": "jev-builder", "jev-opus": "jev-architect" };
export const roleOf = (agent: string) => RENAMED[agent] ?? agent;

export function agentTools(cwd: string, agent: string): ReadonlySet<string> {
  const files = [
    ...ancestorsOf(cwd).reverse().map(directory => join(directory, ".claude", "agents", agent + ".md")),
    join(claudeConfigDir(), "agents", agent + ".md"),
    new URL("../.claude/agents/" + agent + ".md", import.meta.url),
  ];
  for (const file of files) {
    let document: string;
    try { document = readFileSync(file, "utf8"); }
    catch { continue; }
    const header = document.match(/^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/)?.[1] ?? "";
    const tools = (header.match(/^tools:[ \t]*([^\r\n#]*)/m)?.[1] ?? "").match(/[a-zA-Z0-9_]+/g) ?? [];
    const denied = new Set(header.match(/^disallowedTools:[ \t]*([^\r\n#]*)/m)?.[1]?.match(/[a-zA-Z0-9_]+/g));
    return new Set(tools.filter(tool => !denied.has(tool)));
  }
  return new Set();
}

/** Tools that cannot change anything. An allowlist, so an unfamiliar tool counts as a writer. */
const READ_TOOLS: ReadonlySet<string> = new Set(["Read", "Glob", "Grep", "Skill", "WebFetch", "WebSearch"]);

/**
 * The first of `candidates` whose definition lists read tools only. A definition without a
 * `tools` line inherits every tool, and reads as an empty set here, so it never qualifies.
 */
export function readOnlyAgent(cwd: string, candidates: readonly string[]): string | undefined {
  return candidates.find(agent => {
    const tools = [...agentTools(cwd, agent)];
    return tools.length > 0 && tools.every(tool => READ_TOOLS.has(tool));
  });
}
