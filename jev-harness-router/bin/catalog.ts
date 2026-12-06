import { discoverClaudeCapabilities, shortlist } from "../src/claude-plugins.ts";

/**
 * Lookup tool for the lead agent when JEV routing is unavailable.
 * Usage: tsx bin/catalog.ts "<task description>" [limit] [cwd]
 */
const [query = "", limitArg = "12", cwd = process.cwd()] = process.argv.slice(2);
const limit = Math.max(1, Math.min(40, Number(limitArg) || 12));
const found = discoverClaudeCapabilities(cwd);

const section = (title: string, cards: Map<string, { description?: string }>) => {
  const rows = shortlist(cards as never, query, limit) as Array<[string, { description?: string }]>;
  console.log(`## ${title} (${cards.size} installed, top ${rows.length} for the query)`);
  for (const [id, card] of rows) console.log(`- ${id}: ${String(card.description ?? "").replace(/\s+/g, " ").slice(0, 140)}`);
  console.log("");
};

section("Skills", found.skills);
section("Subagents", found.agents);
section("MCP servers", found.servers);
