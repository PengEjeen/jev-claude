import { mkdirSync, readdirSync, readFileSync, renameSync, statSync, writeFileSync } from "node:fs";
import { basename, dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { ancestorsOf, claudeConfigDir } from "./claude-plugins.ts";
import { roleOf as baseRole } from "./claude-roles.ts";
import { mcpAgentType } from "./workflow-core.ts";

/** The role an agent type plays; a generated `jev-builder-mcp__<server>` is a jev-builder. */
export const roleOf = (agent: string) => baseRole(agent.replace(/^(jev-builder)-mcp__.+$/, "$1"));

/** Claude Code's file-based managed settings directory. JEV_CLAUDE_MANAGED_DIR overrides it. */
function managedDir(): string {
  if (process.env.JEV_CLAUDE_MANAGED_DIR) return process.env.JEV_CLAUDE_MANAGED_DIR;
  if (process.platform === "darwin") return "/Library/Application Support/ClaudeCode";
  if (process.platform === "win32") return "C:\\Program Files\\ClaudeCode";
  return "/etc/claude-code";
}

const PACKAGED = resolve(fileURLToPath(new URL("../.claude/agents/", import.meta.url)));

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
    PACKAGED,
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

const names = (line: string | undefined): string[] => [...line?.match(/[a-zA-Z0-9_*-]+/g) ?? []];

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

const GENERATED = "# generated by jev-fanout from jev-builder; rewritten when that changes, removed by uninstall";
/**
 * Connects MCP servers to jev-fanout workers. A workflow's agent() call cannot name tools, only an agent type, and an agent
 * reaches only what its `tools` line lists; so each server gets a definition that is jev-builder plus that one server. Only the
 * piece the planner selected the server for runs on it, and the user's permission rules still apply to every call.
 * `servers` are tool prefixes ("mcp__name"); returns the ones that have a definition now.
 */
export function connectServers(cwd: string, servers: readonly string[]): string[] {
  const folder = join(claudeConfigDir(), "agents");
  const base = agentDirectories(cwd).flatMap(dir => markdownFiles(dir)).find(path => parseDefinition(path)?.name === "jev-builder");
  // A project's or a managed jev-builder may be narrower on purpose: a copy for every project must not come from it or get around it.
  if (!base || ![resolve(folder), PACKAGED].includes(dirname(base))) return [];
  const text = readFileSync(base, "utf8");
  // Without a tools line the builder inherits everything, and there is nothing to add.
  if (!/^tools:[ \t]*\w/m.test(text)) return [];
  return servers.filter(server => {
    if (!/^mcp__[\w-]+$/.test(server)) return false;
    const name = mcpAgentType("jev-builder", server);
    const path = join(folder, `${name}.md`);
    const wanted = text
      .replace(/^---\r?\n/, line => `${line}${GENERATED}\n`)
      .replace(/^name:.*$/m, () => `name: ${name}`)
      .replace(/^description:.*$/m, () => `description: jev-builder with the ${server} MCP server. Started by jev-fanout only; call jev-builder instead.`)
      .replace(/^(tools:[ \t]*[^\r\n#]*?)[ \t]*(#.*)?$/m, (_, tools: string) => `${tools}, ${server}__*`);
    try {
      let current: string | undefined;
      try { current = readFileSync(path, "utf8"); } catch { /* not there yet */ }
      if (current === wanted) return true;
      if (current !== undefined && !current.includes(GENERATED)) return false; // the user's own file
      mkdirSync(folder, { recursive: true });
      writeFileSync(`${path}.${process.pid}.tmp`, wanted); // Claude Code watches this folder: never show it half a file
      renameSync(`${path}.${process.pid}.tmp`, path);
      return true;
    } catch { return false; }
  });
}

type Block = { type?: string; id?: string; name?: string; input?: { skill?: unknown }; tool_use_id?: string; is_error?: boolean };
/** What jev-fanout selected for an agent and why (the `[JEV skills]` and `[JEV reasons]` lines of its prompt) and which skills and MCP tools it called without an error, from its transcript. */
export function capabilityUse(path: unknown): { selected: Record<string, string[]>; reasons?: Record<string, string>; used: { skills: string[]; mcp: Record<string, number> } } | undefined {
  if (typeof path !== "string" || !isAbsolute(path) || !path.endsWith(".jsonl")) return;
  let lines: string[];
  try { lines = readFileSync(path, "utf8").split("\n"); }
  catch { return; }
  let marker: string | undefined, why: string | undefined;
  let started = false;
  const calls = new Map<string, Block>();
  for (const line of lines) {
    let row: { type?: string; message?: { content?: unknown } } | null;
    try { row = JSON.parse(line); } catch { continue; }
    const content = row?.message?.content;
    const blocks: Block[] = Array.isArray(content) ? content : [];
    if (row?.type === "assistant") {
      started = true;
      for (const b of blocks) if (b?.type === "tool_use" && b.id && (b.name === "Skill" || b.name?.startsWith("mcp__"))) calls.set(b.id, b);
    } else if (row?.type === "user") {
      // The request itself may quote such a line; the real one comes after it.
      const last = !started && typeof content === "string" ? [...content.matchAll(/^[ \t]*\[JEV skills\] (.+)(?:\n[ \t]*\[JEV reasons\] (.+))?$/gm)].at(-1) : undefined;
      if (last) [, marker, why] = last;
      for (const b of blocks) if (b?.type === "tool_result" && b.is_error && b.tool_use_id) calls.delete(b.tool_use_id);
    }
  }
  const skills = new Set<string>();
  const mcp: Record<string, number> = {};
  for (const { name, input } of calls.values()) {
    if (name !== "Skill") mcp[name!] = (mcp[name!] ?? 0) + 1;
    else if (typeof input?.skill === "string") skills.add(input.skill);
  }
  if (!marker && !calls.size) return;
  const selected = Object.fromEntries((marker?.split(" | ") ?? []).map(part => [part.split(": ")[0]!, part.slice(part.indexOf(": ") + 2).split(", ")]));
  let reasons: Record<string, string> | undefined;
  try { if (why) reasons = JSON.parse(why); } catch { /* the selection still counts */ }
  return { selected, ...(reasons && { reasons }), used: { skills: [...skills], mcp } };
}
