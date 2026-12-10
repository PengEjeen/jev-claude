import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { logDir } from "../src/claude-telemetry.ts";

const file = join(logDir(), "events.jsonl");

if (!existsSync(file)) {
  console.log("No routing events yet.");
  process.exit(0);
}

type Event = {
  event: string;
  source?: string;
  model?: string;
  agent?: string;
  latencyMs?: number;
  inputTokens?: number;
  outputTokens?: number;
  failed?: boolean;
};

const events: Event[] = [];

for (const line of readFileSync(file, "utf8").split("\n")) {
  if (!line.trim()) continue;

  try {
    events.push(JSON.parse(line));
  } catch {}
}

const routes = events.filter(e => e.event === "route");
const results = events.filter(e => e.event === "agent_result");

const sources: Record<string, number> = {};
const models: Record<string, number> = {};
const agents: Record<string, number> = {};

let latency = 0;
let inputTokens = 0;
let outputTokens = 0;

for (const e of routes) {
  const source = e.source ?? "unknown";
  const model = e.model ?? "unknown";

  sources[source] = (sources[source] ?? 0) + 1;
  models[model] = (models[model] ?? 0) + 1;

  latency += e.latencyMs ?? 0;
  inputTokens += e.inputTokens ?? 0;
  outputTokens += e.outputTokens ?? 0;
}

for (const e of results) {
  const agent = e.agent ?? "unknown";
  agents[agent] = (agents[agent] ?? 0) + 1;
}

console.log("\n=== JEV ROUTER STATISTICS ===\n");
console.log("Routing requests:", routes.length);
console.log("JEV responses:", sources.jev ?? 0);
console.log("Fallback responses:", sources.fallback ?? 0);
console.log(
  "Average routing latency:",
  Math.round(latency / Math.max(routes.length, 1)),
  "ms"
);

console.log("Router input tokens:", inputTokens);
console.log("Router output tokens:", outputTokens);

console.log("\nRouting sources:");
console.table(sources);

console.log("\nRecommended models:");
console.table(models);

console.log("\nCompleted agent calls:");
console.table(agents);

console.log(
  "Agent tool failures:",
  results.filter(e => e.failed).length
);
