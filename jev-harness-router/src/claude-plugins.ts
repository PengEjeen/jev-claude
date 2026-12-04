import { closeSync, fstatSync, openSync, readFileSync, readSync, readdirSync, realpathSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import type { SkillCard, ToolCard } from "./catalog/index.ts";

type JsonObject = Record<string, unknown>;
export const PLUGIN_AGENT = "Agent:";
export const PLUGIN_MCP = "MCP:";
const COMPONENT_NAME = /^[a-zA-Z0-9_-]+$/;

function object(value: unknown): JsonObject {
  return value && typeof value === "object" && !Array.isArray(value) ? value as JsonObject : {};
}

function readJson(path: string): JsonObject {
  try { return object(JSON.parse(readFileSync(path, "utf8"))); }
  catch { return {}; }
}

function entries(path: string): string[] {
  try { return readdirSync(path).sort(); }
  catch { return []; }
}

function isDirectory(path: string): boolean {
  try { return statSync(path).isDirectory(); }
  catch { return false; }
}

function isWithin(parent: string, child: string): boolean {
  const fromParent = relative(parent, child);
  return fromParent !== ".." && !fromParent.startsWith(".." + sep) && !isAbsolute(fromParent);
}

function componentPath(root: string, value: unknown): string | undefined {
  if (typeof value !== "string" || (value !== "." && !value.startsWith("./"))) return;
  try {
    const path = realpathSync(resolve(root, value));
    return isWithin(root, path) ? path : undefined;
  } catch { return; }
}

export function ancestorsOf(cwd: string): string[] {
  const paths = [resolve(cwd)];
  for (let current = paths[0]!; dirname(current) !== current;) {
    current = dirname(current);
    paths.unshift(current);
  }
  return paths;
}

export function claudeConfigDir(): string {
  return process.env.CLAUDE_CONFIG_DIR || join(homedir(), ".claude");
}

function frontMatter(path: string) {
  let header: string | undefined;
  try { header = readFileSync(path, "utf8").match(/^\uFEFF?---\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/)?.[1]; }
  catch { return; }
  if (!header || /^disable-model-invocation:[ \t]*true(?:[ \t]*(?:#.*)?)?$/m.test(header)) return;
  const fields: Record<string, string> = Object.fromEntries([...header.matchAll(/^([a-zA-Z-]+):[ \t]*([^\r\n]*)(?:\r?\n((?:[ \t]+[^\r\n]*(?:\r?\n|$))*))?/gm)]
    .map(match => [match[1], [match[2]?.replace(/^[|>][+-]?$/, ""), match[3]].filter(Boolean).join(" ").trim()
      .replace(/^["']|["']$/g, "").replace(/\s+/g, " ")]));
  return { name: fields.name, description: fields.description?.slice(0, 500) };
}

function markdownFiles(path: string, plugin: string, kind: "skills" | "commands" | "agents", level = 0): string[] {
  if (level > 4) return [];
  if (!isDirectory(path)) return path.endsWith(".md") ? [path] : [];
  if (kind === "skills" && componentPath(plugin, `./${relative(plugin, join(path, "SKILL.md"))}`)) {
    return [join(path, "SKILL.md")];
  }
  return entries(path).flatMap(name => {
    const child = componentPath(plugin, `./${relative(plugin, join(path, name))}`);
    return child ? markdownFiles(child, plugin, kind, level + 1) : [];
  });
}

function registerFiles(path: string, root: string, kind: "skills" | "commands" | "agents", namespace: string, target: Map<string, SkillCard>) {
  for (const file of markdownFiles(path, root, kind)) {
    const metadata = frontMatter(file);
    if (!metadata?.description) continue;
    const fallback = kind === "skills" ? basename(dirname(file)) : basename(file, ".md");
    const name = kind === "commands" && isDirectory(path)
      ? relative(path, file.slice(0, -3)).split(sep).join(":")
      : (kind === "skills" && namespace ? fallback : metadata.name || fallback);
    if (!name.split(":").every(part => COMPONENT_NAME.test(part)) || name === "none") continue;
    target.set(namespace ? `${namespace}:${name}` : name, { description: metadata.description });
  }
}

function configuredPaths(defaultPath: string, configured: unknown, merge = false): unknown[] {
  const values = Array.isArray(configured) ? configured : typeof configured === "string" ? [configured] : [];
  return merge || configured === undefined ? [defaultPath, ...values] : values;
}

function pluginTools(plugin: string, manifest: JsonObject): JsonObject {
  const servers = { ...object(readJson(join(plugin, ".mcp.json")).mcpServers) };
  const configured = manifest.mcpServers;
  for (const item of Array.isArray(configured) ? configured : [configured]) {
    const file = componentPath(plugin, item);
    if (file) {
      const definitions = readJson(file);
      Object.assign(servers, object(definitions.mcpServers ?? definitions));
    } else Object.assign(servers, object(item));
  }
  return servers;
}

function pluginInstall(entriesFromRegistry: unknown, cwd: string) {
  if (!Array.isArray(entriesFromRegistry)) return;
  const scopes = ["local", "project", "user", "managed"];
  for (const scope of scopes) {
    const installed = entriesFromRegistry.map(object).find(entry => entry.scope === scope &&
      (scope !== "local" && scope !== "project" || typeof entry.projectPath === "string" && isWithin(resolve(entry.projectPath), cwd)));
    if (typeof installed?.installPath === "string") {
      try { return realpathSync(installed.installPath); }
      catch { continue; }
    }
  }
}

export function discoverClaudeCapabilities(cwd: string, configDir = claudeConfigDir()) {
  const ancestors = ancestorsOf(cwd);
  const skills = new Map<string, SkillCard>();
  const agents = new Map<string, SkillCard>();
  const servers = new Map<string, SkillCard>();
  const enabled: JsonObject = {};
  const plugins: string[] = [];
  const settings = [join(configDir, "settings.json"), ...ancestors.flatMap(dir => [join(dir, ".claude/settings.json"), join(dir, ".claude/settings.local.json")]), "/etc/claude-code/managed-settings.json"];
  for (const file of settings) Object.assign(enabled, object(readJson(file).enabledPlugins));
  for (const root of [configDir, ...ancestors.map(path => join(path, ".claude"))]) {
    const folder = join(root, "skills");
    for (const name of entries(folder)) {
      const metadata = frontMatter(join(folder, name, "SKILL.md"));
      const id = metadata?.name || name;
      if (metadata?.description && COMPONENT_NAME.test(id) && id !== "none") skills.set(id, { description: metadata.description });
    }
  }
  const installs = object(readJson(join(configDir, "plugins", "installed_plugins.json")).plugins);
  for (const [key, installed] of Object.entries(installs)) {
    if (enabled[key] === false) continue;
    const root = pluginInstall(installed, resolve(cwd));
    if (!root) continue;
    const manifest = readJson(join(root, ".claude-plugin", "plugin.json"));
    const name = typeof manifest.name === "string" ? manifest.name : key.split("@")[0]!;
    if (!COMPONENT_NAME.test(name) || (manifest.defaultEnabled === false && enabled[key] !== true)) continue;
    plugins.push(name);
    for (const [kind, target] of [["commands", skills], ["skills", skills], ["agents", agents]] as const) {
      const paths = new Set(configuredPaths(`./${kind}`, manifest[kind], kind === "skills").map(value => componentPath(root, value)));
      for (const path of paths) {
        if (path) registerFiles(path, root, kind, name, target);
      }
    }
    for (const [server, spec] of Object.entries(pluginTools(root, manifest))) {
      if (!COMPONENT_NAME.test(server)) continue;
      const description = object(spec).description;
      const browser = server === "chrome-devtools" ? " Inspect a browser page, interact with the DOM, or capture screenshots." : "";
      servers.set(`${name}:${server}`, { description: typeof description === "string" ? description.slice(0, 300) : `The ${server} MCP server provided by the ${name} plugin.${browser}` });
    }
  }
  return { skills, agents, servers, plugins };
}

const TERMS: readonly [RegExp, string][] = [
  [/리뷰|코드\s*검토/, "code review reviewer"], [/계획|기획|설계/, "plan architecture planner"],
  [/테스트|검증/, "test testing validation"], [/브라우저|크롬|스크린샷/, "browser chrome devtools screenshot"],
  [/빌드|컴파일/, "build compilation"], [/문서/, "docs documentation"], [/버그|디버깅/, "bug debug"],
  [/데이터베이스|쿼리/, "database query sql"], [/프론트|웹\s*화면/, "frontend ui web"],
  [/보안|취약점/, "security review"], [/배포|인프라/, "deployment infrastructure"],
];
const STOP_WORDS = new Set(["the", "for", "and", "this", "with", "use", "that", "from", "when", "your", "using", "plugin", "tool", "agent", "skill"]);

function words(value: string): string[] {
  return (value.toLowerCase().match(/\p{L}[\p{L}\p{N}+#]*/gu) ?? []).filter(word => word.length > 2 && !STOP_WORDS.has(word));
}

export function shortlist<T extends SkillCard>(cards: Map<string, T>, message: string, limit: number): [string, T][] {
  const query = new Set(words(`${message} ${TERMS.filter(([pattern]) => pattern.test(message)).map(([, text]) => text).join(" ")}`));
  const raw = message.toLowerCase();
  return [...cards].map(([id, card]) => {
    const idWords = new Set(words(id.replace(/^[^:]+:/, "")));
    const description = new Set(words(card.description));
    let score = id.includes(":") && raw.includes(id.toLowerCase()) ? 100 : 0;
    for (const word of query) score += idWords.has(word) ? 5 : description.has(word) ? 1 : 0;
    return { id, card, score };
  }).sort((a,b) => b.score-a.score).slice(0, limit).map(({id, card}) => [id, card]);
}

export function pluginToolCards(agents: Map<string, SkillCard>, servers: Map<string, SkillCard>, message: string) {
  const tools: Record<string, ToolCard> = {};
  for (const [id, card] of shortlist(agents, message, 12)) {
    tools[PLUGIN_AGENT + id] = { risk: "execute", description: `Delegate relevant work to the ${id} subagent. ${card.description}` };
  }
  for (const [id, card] of shortlist(servers, message, 8)) {
    tools[PLUGIN_MCP + id] = { risk: "execute", description: `Use the installed ${id} MCP server when its capability is required. ${card.description}` };
  }
  return tools;
}

function observedFromFile(path: string, prefixes: readonly string[], result: Map<string, ToolCard>) {
  const descriptor = openSync(path, "r");
  try {
    const size = fstatSync(descriptor).size;
    const tail = Buffer.alloc(Math.min(size, 512 * 1024));
    const start = size - tail.length;
    const read = readSync(descriptor, tail, 0, tail.length, start);
    const lines = tail.toString("utf8", 0, read).split("\n");
    if (start > 0) lines.shift();
    for (const line of lines.reverse()) {
      if (!line.includes("mcp__plugin_")) continue;
      let record: JsonObject;
      try { record = object(JSON.parse(line)); }
      catch { continue; }
      const content = object(record.message).content;
      if (record.type !== "assistant" || !Array.isArray(content)) continue;
      for (const raw of content) {
        const block = object(raw);
        const name = block.name;
        if (block.type !== "tool_use" || typeof name !== "string") continue;
        if (!/^mcp__plugin_[a-zA-Z0-9_-]+__[a-zA-Z0-9_-]+$/.test(name)) continue;
        const prefix = prefixes.find(value => name.startsWith(value));
        if (!prefix) continue;
        result.set(name, { risk: "execute", description: `Use the ${name.slice(prefix.length).replace(/[_-]/g, " ")} tool from the installed ${prefix.slice(12, -2).replace(/[_-]/g, " ")} plugin MCP server when that operation is required.` });
      }
    }
  } finally {
    closeSync(descriptor);
  }
}

export function observedPluginTools(transcriptPath: string | undefined, servers: Map<string, SkillCard>, configDir = claudeConfigDir()) {
  const tools = new Map<string, ToolCard>();
  if (!transcriptPath || !isAbsolute(transcriptPath) || !transcriptPath.endsWith(".jsonl") || !servers.size) return tools;
  const prefixes = [...servers.keys()].map(name => `mcp__plugin_${name.replace(":", "_")}__`);
  try {
    const projects = realpathSync(join(configDir, "projects"));
    const folder = realpathSync(dirname(transcriptPath));
    if (!isWithin(projects, folder) || folder === projects) return tools;
    const recent = entries(folder).filter(name => name.endsWith(".jsonl")).flatMap(name => {
      try {
        const file = realpathSync(join(folder, name));
        const info = statSync(file);
        return dirname(file) === folder && info.isFile() ? [{ file, mtime: info.mtimeMs }] : [];
      } catch { return []; }
    }).sort((a,b) => b.mtime-a.mtime).slice(0, 8);
    for (const { file } of recent) {
      try { observedFromFile(file, prefixes, tools); }
      catch { continue; }
    }
  } catch { /* Missing project transcripts do not block routing. */ }
  return tools;
}
