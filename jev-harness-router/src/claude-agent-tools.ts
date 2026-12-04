import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ancestorsOf, claudeConfigDir } from "./claude-plugins.ts";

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
