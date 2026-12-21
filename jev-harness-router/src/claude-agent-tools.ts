import { readdirSync, readFileSync, statSync } from "node:fs";
import { basename, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { ancestorsOf, claudeConfigDir } from "./claude-plugins.ts";

// Old names of renamed agents: install.sh keeps a customised one, so hooks must treat it as its new name.
const RENAMED: Record<string, string> = { "jev-haiku": "jev-explorer", "jev-sonnet": "jev-builder", "jev-opus": "jev-architect" };
export const roleOf = (agent: string) => RENAMED[agent] ?? agent;

/** Claude Code's file-based managed settings directory. JEV_CLAUDE_MANAGED_DIR overrides it. */
function managedDir(): string {
  if (process.env.JEV_CLAUDE_MANAGED_DIR) return process.env.JEV_CLAUDE_MANAGED_DIR;
  if (process.platform === "darwin") return "/Library/Application Support/ClaudeCode";
  if (process.platform === "win32") return "C:\\Program Files\\ClaudeCode";
  return "/etc/claude-code";
}

/**
 * The directories Claude Code loads agent definitions from, highest priority first: managed,
 * then project (closest to `cwd` first), then user, then the definitions this package ships.
 * Agents passed with `claude --agents` rank just below managed ones, but live only in that
 * process's arguments, so a hook cannot see them. Plugin agents are namespaced and cannot
 * take the name of one of these.
 */
function agentDirectories(cwd: string): string[] {
  const directories = [
    join(managedDir(), ".claude", "agents"),
    ...ancestorsOf(cwd).reverse().map(directory => join(directory, ".claude", "agents")),
    join(claudeConfigDir(), "agents"),
    fileURLToPath(new URL("../.claude/agents/", import.meta.url)),
  ].map(directory => resolve(directory));
  return [...new Set(directories)];
}

/** Markdown files under `directory`, which Claude Code scans recursively. */
function markdownFiles(directory: string, depth = 0): string[] {
  let names: string[];
  try { names = readdirSync(directory).sort(); }
  catch { return []; }
  return names.flatMap(name => {
    const path = join(directory, name);
    let stats;
    try { stats = statSync(path); }
    catch { return []; }
    if (stats.isDirectory()) return depth < 8 ? markdownFiles(path, depth + 1) : [];
    return stats.isFile() && name.endsWith(".md") ? [path] : [];
  });
}

const names = (line: string | undefined): string[] => [...line?.match(/[a-zA-Z0-9_]+/g) ?? []];

/** The name and effective tools of a definition file, or undefined if it is not one. */
function parseDefinition(path: string): { name: string; tools: ReadonlySet<string> } | undefined {
  let document: string;
  try { document = readFileSync(path, "utf8"); }
  catch { return; }
  const header = document.match(/^\uFEFF?---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/)?.[1];
  if (header === undefined) return;
  // Identity comes from the name field; the file name stands in only when there is none.
  const name = header.match(/^name:[ \t]*["']?([^\r\n#"']*)/m)?.[1]?.trim() || basename(path, ".md");
  const tools = names(header.match(/^tools:[ \t]*([^\r\n#]*)/m)?.[1]);
  // Claude Code gives an agent with memory Read, Write and Edit on top of its tool list.
  if (tools.length && /^memory:[ \t]*[^\s#]/m.test(header)) tools.push("Read", "Write", "Edit");
  const denied = new Set(names(header.match(/^disallowedTools:[ \t]*([^\r\n#]*)/m)?.[1]));
  return { name, tools: new Set(tools.filter(tool => !denied.has(tool))) };
}

/** The tools of every definition named `agent`, highest priority first. */
function definitionsOf(cwd: string, agent: string): ReadonlySet<string>[] {
  return agentDirectories(cwd).flatMap(directory => markdownFiles(directory)
    .map(parseDefinition)
    .filter(definition => definition?.name === agent)
    .map(definition => definition!.tools));
}

/** The tools of the definition of `agent` that Claude Code uses. Empty when it inherits all. */
export function agentTools(cwd: string, agent: string): ReadonlySet<string> {
  return definitionsOf(cwd, agent)[0] ?? new Set();
}

/** Tools that cannot change anything (`SendMessage` only reaches the lead, and the SendMessage hook limits it to that; `mcp__rea`: reverse-engineering analysis of the target). An allowlist, so an unfamiliar tool counts as a writer. */
const READ_TOOLS: ReadonlySet<string> = new Set(["Read", "Glob", "Grep", "Skill", "WebFetch", "WebSearch", "SendMessage", "mcp__rea"]);

/**
 * Whether `agent` can only read. Every definition by that name must list read tools only, so
 * the answer does not depend on which of them Claude Code picks. A definition without a
 * `tools` line inherits every tool, and reads as an empty set here, so it never qualifies;
 * neither does an agent without a definition file (the built-in Explore and Plan have Bash).
 */
export function isReadOnlyAgent(cwd: string, agent: string): boolean {
  if (!/^[A-Za-z0-9_][A-Za-z0-9_.:-]*$/.test(agent) || agent.includes("..")) return false;
  const definitions = definitionsOf(cwd, agent);
  if (!definitions.length) return false;
  return definitions.every(tools =>
    tools.size > 0 && [...tools].every(tool => READ_TOOLS.has(tool)));
}

/** The first of `candidates` whose definition lists read tools only. */
export function readOnlyAgent(cwd: string, candidates: readonly string[]): string | undefined {
  return candidates.find(agent => isReadOnlyAgent(cwd, agent));
}
