import { closeSync, existsSync, fstatSync, openSync, readFileSync, readSync, readdirSync, realpathSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import type { SkillCard, ToolCard } from "./catalog/index.ts";
import { koScores } from "./ko-keywords.ts";

type JsonObject = Record<string, unknown>;
/** `command` marks a slash command, which ranks behind a SKILL.md skill that matches as well. */
export type CapabilityCard = SkillCard & { readonly command?: boolean };
export const PLUGIN_AGENT = "Agent:";
export const PLUGIN_MCP = "MCP:";
/** Id prefix of a server that no plugin brings (user scope or a project's .mcp.json). */
export const USER_SERVER = "mcp:";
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

function registerFiles(path: string, root: string, kind: "skills" | "commands" | "agents", namespace: string, target: Map<string, CapabilityCard>) {
  for (const file of markdownFiles(path, root, kind)) {
    const metadata = frontMatter(file);
    if (!metadata?.description) continue;
    const fallback = kind === "skills" ? basename(dirname(file)) : basename(file, ".md");
    const name = kind === "commands" && isDirectory(path)
      ? relative(path, file.slice(0, -3)).split(sep).join(":")
      : (kind === "skills" && namespace ? fallback : metadata.name || fallback);
    if (!name.split(":").every(part => COMPONENT_NAME.test(part)) || name === "none") continue;
    target.set(namespace ? `${namespace}:${name}` : name,
      { description: metadata.description, ...(kind === "commands" ? { command: true } : {}) });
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

const strings = (value: unknown): string[] => Array.isArray(value) ? value.filter(v => typeof v === "string") : [];

/**
 * Names only of the MCP servers set up outside plugins: user scope and this project's local scope (.claude.json), and each
 * project's .mcp.json, without the .mcp.json ones the settings reject. `disabled` is what /mcp turned off for this project.
 */
function configuredServers(ancestors: string[], configDir: string, settings: JsonObject[]) {
  const home = [join(dirname(configDir), ".claude.json"), join(configDir, ".claude.json")].map(readJson);
  // Local scope is kept under the folder the session starts in or its repository root.
  const folders = [ancestors.at(-1)!, [...ancestors].reverse().find(dir => existsSync(join(dir, ".git")))].filter(dir => dir !== undefined);
  const local = home.flatMap(state => folders.map(dir => object(object(state.projects)[dir])));
  const rejected = new Set([...settings, ...local].flatMap(s => strings(s.disabledMcpjsonServers)));
  const names = [
    ...[...home, ...local].flatMap(state => Object.keys(object(state.mcpServers))),
    ...ancestors.flatMap(dir => Object.keys(object(readJson(join(dir, ".mcp.json")).mcpServers))).filter(name => !rejected.has(name)),
  ];
  return { names: [...new Set(names)].filter(name => COMPONENT_NAME.test(name)), disabled: new Set(local.flatMap(s => strings(s.disabledMcpServers))) };
}

export function discoverClaudeCapabilities(cwd: string, configDir = claudeConfigDir()) {
  const ancestors = ancestorsOf(cwd);
  const skills = new Map<string, CapabilityCard>();
  const agents = new Map<string, SkillCard>();
  const servers = new Map<string, SkillCard>();
  const enabled: JsonObject = {};
  const plugins: string[] = [];
  const settings = [join(configDir, "settings.json"), ...ancestors.flatMap(dir => [join(dir, ".claude/settings.json"), join(dir, ".claude/settings.local.json")]), "/etc/claude-code/managed-settings.json"].map(readJson);
  for (const file of settings) Object.assign(enabled, object(file.enabledPlugins));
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
  const { names, disabled } = configuredServers(ancestors, configDir, settings);
  for (const name of names) {
    servers.set(`${USER_SERVER}${name}`, { description: `The ${name} MCP server; its tools are named mcp__${name}__*.` });
  }
  const denied = new Set(settings.flatMap(file => strings(object(file.permissions).deny)));
  for (const id of servers.keys()) {
    const prefix = mcpPrefix(id);
    if (disabled.has(id.startsWith(USER_SERVER) ? id.slice(USER_SERVER.length) : `plugin:${id}`) || denied.has(prefix) || denied.has(prefix.slice(0, -3))) servers.delete(id);
  }
  return { skills, agents, servers, plugins };
}

/** Counters for tests: how often discovery and ranking really ran in this process. */
export const cacheStats = { discoveries: 0, rankings: 0 };
const discovered = new Map<string, ReturnType<typeof discoverClaudeCapabilities>>();
/**
 * One discovery per config dir and cwd for the life of the process (a hook process lives for one prompt).
 * Callers must not change the maps they get back; copy first.
 */
export function cachedCapabilities(cwd: string, configDir = claudeConfigDir()) {
  const key = `${configDir}\0${resolve(cwd)}`;
  let found = discovered.get(key);
  if (!found) { cacheStats.discoveries++; discovered.set(key, found = discoverClaudeCapabilities(cwd, configDir)); }
  return found;
}
export function clearCapabilityCache() { discovered.clear(); }

const DESCRIPTION_CHARS = 160;
/** What the fanout planner chooses from: every installed skill and MCP server, apart, each with a short description. Servers go by tool prefix ("mcp__name"). */
export function catalogSnapshot(cwd: string, configDir = claudeConfigDir()): { skills: Record<string, string>; servers: Record<string, string> } {
  const { skills, servers } = cachedCapabilities(cwd, configDir);
  const cards = (map: Map<string, SkillCard>, key: (id: string) => string) =>
    Object.fromEntries([...map].map(([id, card]) => [key(id), card.description.replace(/\s+/g, " ").trim().slice(0, DESCRIPTION_CHARS)]));
  return { skills: cards(skills, id => id), servers: cards(servers, id => mcpPrefix(id).slice(0, -3)) };
}

const HEAD_CHARS = 600;
const CLOSING_CHARS = 300;
/**
 * What the user is actually asking, for matching skills. A pasted spec or log carries headings,
 * tables, quotes and code blocks that say nothing about the request: those are dropped, then a
 * bounded head of the rest plus its closing instruction lines is kept. `bounded` says text was
 * dropped, so only name-level matches may be recommended from it.
 * shortcut: a request buried mid-paste is missed; name the skill or put the ask first or last.
 */
export function requestText(message: string): { text: string; bounded: boolean } {
  const all = message.replace(/```[\s\S]*?(?:```|$)/g, "\n").split("\n").filter(line => line.trim());
  const pasted = (line: string) => /^\s*(?:#{1,6}\s|\||>|[-*_]{3,}\s*$)/.test(line);
  // Under a document's headings, its list items are the document's, not the request.
  const document = all.some(pasted) || all.length < message.split("\n").filter(line => line.trim()).length;
  const lines = all.filter(line => !pasted(line) && !(document && /^\s*(?:[-*+]|\d+[.)])\s/.test(line)));
  const flat = lines.join("\n");
  if (!flat) return { text: message, bounded: false };
  const head = flat.slice(0, HEAD_CHARS);
  const closing: string[] = [];
  for (let i = lines.length - 1, size = 0; i >= 0 && closing.length < 3; i--) {
    size += lines[i]!.length;
    if (size > CLOSING_CHARS || head.includes(lines[i]!)) break;
    closing.unshift(lines[i]!);
  }
  const text = [head, ...closing].join("\n");
  return { text, bounded: text.trim() !== message.trim() };
}

const TERMS: readonly [RegExp, string][] = [
  [/리뷰|검토/, "code review reviewer"], [/계획|기획|설계/, "plan architecture planner"],
  [/테스트/, "test tests testing tdd"], [/검증/, "review verification verify validation"], [/브라우저|크롬|스크린샷/, "browser chrome devtools screenshot"],
  [/빌드|컴파일/, "build compilation"], [/문서/, "docs documentation"], [/버그|디버깅/, "bug bugs debug debugging defect"],
  [/데이터베이스|쿼리/, "database query sql"], [/프론트|웹\s*화면/, "frontend ui web"],
  [/보안|취약점/, "security vulnerability review"], [/배포|인프라/, "deployment infrastructure"],
  [/구현/, "implement implementation implementing feature features"], [/수정|고쳐|고치/, "fix fixing repair defect"],
  [/리팩터|리팩토/, "refactor refactoring cleanup"], [/성능/, "performance optimization benchmark"],
  [/커밋/, "commit git"], [/(?<![a-z])pr(?![a-z])|풀\s*리퀘/i, "pr pull request"],
  [/마이그레이션/, "migration migrations migrate"],
  [/오류|에러(?!\s*(?:메시지|문구|처리))|실패|안\s*돼|안\s*되|깨지|터지/, "bug debug debugging error failure"],
];
// Looser associations that only order the shortlist, where the router still chooses. They stay out
// of strongMatch, which applies a skill with nobody checking it.
const RANKING_TERMS: readonly [RegExp, string][] = [
  [/머지|푸시|푸쉬|리베이스|체크아웃|브랜치|태그|릴리스/, "git merge push"],
  [/(?<![a-z])(?:push|merge|rebase)(?![a-z])/i, "git"], [/커밋/, "git"],
  [/깃헙|깃허브|(?<![a-z])pr(?![a-z])|풀\s*리퀘|이슈/i, "github"], [/코멘트|댓글/, "github comment issues"],
  [/검사|점검|확인해/, "verification verify"], [/에러|오류|안\s*돼|안\s*되|깨지|터지/, "fix error defect"],
  [/화면|버튼|색깔|색상|디자인|레이아웃|모바일|css/i, "frontend design ui"],
  [/버전|(?<![a-z])version(?![a-z])/i, "version"],
];
const STOP_WORDS = new Set(["the", "for", "and", "this", "with", "use", "that", "from", "when", "your", "using", "plugin", "tool", "agent", "skill"]);
/** A match this high, including a word from the name, is trusted without the router's judgment. */
const STRONG_SCORE = 10;

export function words(value: string): string[] {
  // Hangul is split off first so "TDD로" still yields "tdd". Two syllables are a whole word.
  const spaced = value.toLowerCase().replace(/\p{Script=Hangul}+/gu, " $& ");
  return (spaced.match(/\p{L}[\p{L}\p{N}+#]*/gu) ?? []).filter(word =>
    (word.length > 2 || word === "pr" || /^\p{Script=Hangul}{2}$/u.test(word)) && !STOP_WORDS.has(word));
}

/** Words in a capability's name that say little: a hit on one counts less and never makes a match "named". */
const GENERIC = new Set(["code", "review", "test", "tests", "plan", "docs", "api", "server", "tools", "mcp", "agent"]);
/**
 * What a request is about, tied to the kind of skill that serves it. A hit adds INTENT_BONUS to a skill whose name matches,
 * unless the `unless` pattern also matches the message. Only skills that exist in the catalog can be hit.
 */
const INTENT_BONUS = 10;
const RECEIVING = /\breceiv\w*|feedback(?!\s+on\s+(?:my|the|this|your)\s+(?:essay|writing|draft|article|resume|post|email))|\bcomments?\b|코멘트|댓글|피드백|지적/i;
const DESIGN = /\bdesign|디자인|\bspacing|\bvisual|\bui\b|레이아웃/i;
const INTENTS: readonly { ask: RegExp; skill: RegExp; unless?: RegExp }[] = [
  { ask: /\bbug|debug|\bfail(?:s|ed|ing|ure)?\b|\berrors?\b(?!\s*(?:handling|messages?|boundar))|exception|crash|root cause|버그|오류|에러(?!\s*(?:메시지|문구|처리))|실패|안\s*돼|깨지|원인/i, skill: /debugging|investigate/ },
  { ask: /(?:add|new|build|create|implement)\b.{0,30}\bfeature|feature idea|brainstorm|새\s*기능|기능\s*추가|브레인스토밍|아이디어/i, skill: /brainstorm/ },
  { ask: /\btdd\b|test[- ]first|test[- ]driven|테스트\s*먼저/i, skill: /test-driven/ },
  { ask: /\breview|리뷰|검토/i, skill: /review$/, unless: new RegExp(`${RECEIVING.source}|${DESIGN.source}|\\bpr\\b.*\\bcomments?`, "i") },
  { ask: RECEIVING, skill: /receiving/ },
  { ask: DESIGN, skill: /design-review/ },
  { ask: /(?<!\bI\s)\bplan\b(?!\s+(?:command|mode|file|tab|page|name|type|to\b))|계획/i, skill: /plans?$/ },
  { ask: /\bverif\w*\b.{0,40}\b(?:pass\w*|works?|done|complete\w*|fix\w*|changes?|tests?|build)\b|before .{0,20}(?:claim|complete|done)|검증|완료\s*전/i, skill: /verification/ },
  { ask: /\bqa\b|큐에이/i, skill: /^qa$/ },
  { ask: /\b3d\b|three\.?js|webgl|shader|셰이더|쉐이더|파티클|particles/i, skill: /creative-web/ },
];
/** A skill about receiving feedback only applies when the message is about feedback received. */
const GATES: readonly { skill: RegExp; need: RegExp }[] = [{ skill: /receiving/, need: RECEIVING }];

const ranked = new WeakMap<object, Map<string, unknown>>();
/** Same cards, message and term list: one ranking per process. Only the two shared term lists are keyed. */
export function rankCapabilities<T extends CapabilityCard>(cards: Map<string, T>, message: string, terms = TERMS) {
  if (!cards.size) return [];
  const key = terms === TERMS ? `t\0${message}` : terms === SHORTLIST_TERMS ? `s\0${message}` : undefined;
  const memo = key === undefined ? undefined : ranked.get(cards) ?? ranked.set(cards, new Map()).get(cards)!;
  if (key !== undefined && memo!.has(key)) return memo!.get(key) as ReturnType<typeof rankUncached<T>>;
  const result = rankUncached(cards, message, terms);
  memo?.set(key!, result);
  return result;
}

function rankUncached<T extends CapabilityCard>(cards: Map<string, T>, message: string, terms: readonly [RegExp, string][]) {
  cacheStats.rankings++;
  const query = new Set(words(`${message} ${terms.filter(([pattern]) => pattern.test(message)).map(([, text]) => text).join(" ")}`));
  const raw = message.toLowerCase();
  return [...cards].map(([id, card]) => {
    const base = id.replace(/^[^:]+:/, "");
    const idWords = new Set(words(base));
    const description = new Set(words(card.description));
    // A plugin skill by its full name, or any skill as /name.
    const named = id.includes(":") ? raw.includes(id.toLowerCase()) : raw.includes(`/${id.toLowerCase()}`) && new RegExp(`(?:^|\\s)/${id.toLowerCase().replace(/[^\w-]/g, "")}(?![\\w:-])`).test(raw);
    const gated = GATES.some(g => g.skill.test(base) && !g.need.test(message));
    let score = named ? 100 : 0;
    let nameHit = named;
    let descHits = 0;
    for (const word of query) {
      if (idWords.has(word)) { if (GENERIC.has(word)) score += 2; else { score += 5; nameHit = true; } }
      else if (description.has(word)) { score += 1; if (!GENERIC.has(word)) descHits++; }
    }
    const intent = !gated && INTENTS.some(i => i.skill.test(base) && i.ask.test(message) && !i.unless?.test(message));
    if (intent) score += INTENT_BONUS;
    if (gated && !named) score = 0;
    return { id, card, score, nameHit, intent, descHits };
  }).sort((a, b) => b.score - a.score || Number(a.card.command ?? false) - Number(b.card.command ?? false));
}

/** The top match when it is clearly right and forced: a name-level hit, not tied. Intent alone only feeds recommendSkills. */
export function strongMatch(cards: Map<string, CapabilityCard>, message: string): string | null {
  const [top, next] = rankCapabilities(cards, message);
  const clear = top && top.score >= STRONG_SCORE && top.nameHit;
  return clear && top.score > (next?.score ?? 0) ? top.id : null;
}

/** Skills worth naming in a hint: named, fitting the kind of request, or two distinct description words. Few and sure beats many. */
export function recommendSkills(cards: Map<string, CapabilityCard>, message: string, limit = 3, nameOnly = false): string[] {
  const ranked = rankCapabilities(cards, message).filter(r => r.score > 0 && (r.nameHit || (!nameOnly && (r.intent || r.descHits >= 2))));
  const top = ranked[0]?.score ?? 0;
  // Far behind the best match is noise.
  return ranked.filter(r => r.score * 2 >= top).slice(0, limit).map(r => r.id);
}

/** What a prompt says about a service, spelled the way servers are named. */
const MCP_DOMAINS: readonly [RegExp, string][] = [
  [/지도|경로|장소|길\s*찾|맛집|\bmaps?\b/i, "maps"], [/드라이브|\bdrive\b/i, "drive"],
  [/깃허브|깃헙|\bgithub\b|풀\s*리퀘|\bpr\b|이슈/i, "github"], [/노션|\bnotion\b/i, "notion"],
  [/슬랙|\bslack\b/i, "slack"], [/지라|\bjira\b/i, "jira"], [/피그마|\bfigma\b/i, "figma"],
  [/브라우저|크롬|스크린샷|\bbrowser\b|\bchrome\b|\bplaywright\b|screenshot/i, "browser chrome playwright devtools"],
  [/센트리|\bsentry\b/i, "sentry"], [/리니어|\blinear\b/i, "linear"], [/캘린더|일정|\bcalendar\b/i, "calendar"],
  [/이메일|메일|\bgmail\b/i, "gmail mail"], [/데이터베이스|디비|\bpostgres\b|\bsupabase\b/i, "postgres supabase database"],
];
const SERVER_GENERIC = new Set([...GENERIC, "claude", "platform", "plugin", "google", "mcp", "ai"]);

/** The exact tool-name prefix Claude Code gives a server's tools, so the model can search for it. */
export function mcpPrefix(id: string): string {
  const [plugin, server] = id.startsWith(USER_SERVER) ? [undefined, id.slice(USER_SERVER.length)] : id.split(":") as [string, string];
  return plugin ? `mcp__plugin_${plugin}_${server}__*` : `mcp__${server}__*`;
}

/** At most `limit` servers whose own name (not a generic word of it) the prompt mentions or names the domain of. */
export function recommendServers(servers: Map<string, SkillCard>, message: string, limit = 2): string[] {
  const query = new Set(words(`${message} ${MCP_DOMAINS.filter(([pattern]) => pattern.test(message)).map(([, text]) => text).join(" ")}`));
  return [...servers.keys()].map(id => {
    const hits = words(id.replace(/^mcp:/, "").replace(/:/g, " ").replace(/[_-]/g, " ")).filter(w => query.has(w) && !SERVER_GENERIC.has(w)).length;
    return { id, hits };
  }).filter(r => r.hits > 0).sort((a, b) => b.hits - a.hits).slice(0, limit).map(r => r.id);
}

const SHORTLIST_TERMS = [...TERMS, ...RANKING_TERMS];
export function shortlist<T extends CapabilityCard>(cards: Map<string, T>, message: string, limit: number): [string, T][] {
  const korean = koScores(message);
  const ranked = rankCapabilities(cards, message, SHORTLIST_TERMS)
    .map(item => ({ ...item, score: item.score + (korean.get(item.id) ?? 0) }))
    .sort((a, b) => b.score - a.score || Number(a.card.command ?? false) - Number(b.card.command ?? false));
  // Commands get at most half the places while there are skills to fill the rest.
  let commands = 0;
  const preferred = ranked.filter(({ card }) => !card.command || ++commands <= Math.ceil(limit / 2));
  const chosen = new Set(preferred.slice(0, limit));
  for (const item of ranked) if (chosen.size < limit) chosen.add(item);
  return ranked.filter(item => chosen.has(item)).map(({ id, card }) => [id, card]);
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
