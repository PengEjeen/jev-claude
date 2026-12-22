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
  resolvedModel?: string;
  requestedModel?: string;
  stage?: string;
  skill?: string | null;
  candidateSkill?: string | null;
  skillDropReason?: string | null;
  toolUseId?: string;
  routedModel?: string;
  applied?: boolean | "unknown";
  modelApplied?: boolean;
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

// Recommended: skills delivered to someone. The prompt hook tells the lead its route's skill, or,
// when the worker lacks Skill, the candidate. A fork's routing step is preliminary: only the
// fork event says what reached the worker. Invoked: Skill tool calls that used it.
const skills: Record<string, { recommended: number; invoked: number }> = {};
const tally = (skill: unknown, field: "recommended" | "invoked") => {
  if (typeof skill !== "string" || !skill) return;
  skills[skill] ??= { recommended: 0, invoked: 0 };
  skills[skill][field]++;
};
const delivered = (e: Event) =>
  e.event === "fork" ? e.skill :
  e.event === "route" && e.stage !== "fork" ? e.skill ?? (e.skillDropReason === "agent-lacks-skill-tool" ? e.candidateSkill : null) :
  null;
for (const e of events) tally(delivered(e), "recommended");
for (const e of events) if (e.event === "skill_use") tally(e.skill, "invoked");

console.log("\nSkill follow-through (recommended vs. invoked):");
if (Object.keys(skills).length) console.table(skills);
else console.log("No skills recommended or invoked yet.");

// Requested = what the fork hook set for the call; resolved = what Claude Code reports it ran.
const applied: Record<string, Record<string, number>> = {};
for (const e of events) {
  if (e.event !== "agent_applied") continue;
  const row = (applied[e.agent ?? "unknown"] ??= {});
  const key = `${e.requestedModel ?? "default"} -> ${e.resolvedModel ?? "unknown"}`;
  row[key] = (row[key] ?? 0) + 1;
}
console.log("\nModel per agent (requested -> resolved):");
if (Object.keys(applied).length) console.table(applied);
else console.log("No applied models recorded yet.");

// Recommended (fork routedModel) vs actual (resolvedModel), joined by toolUseId. applied: the event's
// own value when present, else computed from the alias family; anything not knowable is counted as unknown.
const family = (m?: string) => ["opus", "sonnet", "haiku"].find(f => m?.toLowerCase().includes(f));
const recommended = new Map<string, string>();
const notApplied = new Set<string>(); // auto mode: the fork hook did not set the model, so a family match proves nothing
for (const e of events) if (e.event === "fork" && e.toolUseId && e.routedModel) { recommended.set(e.toolUseId, e.routedModel); if (e.modelApplied === false) notApplied.add(e.toolUseId); }
const verdicts: Record<string, Record<string, number | string>> = {};
for (const e of events) {
  if (e.event !== "agent_applied") continue;
  const rec = (e.toolUseId && recommended.get(e.toolUseId)) || undefined;
  const a = family(rec), b = family(e.resolvedModel);
  const verdict = typeof e.applied === "boolean" ? String(e.applied) : e.applied === "unknown" || !a || !b || notApplied.has(e.toolUseId ?? "") ? "unknown" : String(a === b);
  const row = (verdicts[e.agent ?? "unknown"] ??= { recommended: "", actual: "", true: 0, false: 0, unknown: 0 });
  row[verdict] = (row[verdict] as number) + 1;
  row.recommended = [...new Set([...String(row.recommended).split(",").filter(Boolean), rec ?? "unknown"])].join(",");
  row.actual = [...new Set([...String(row.actual).split(",").filter(Boolean), e.resolvedModel ?? "unknown"])].join(",");
}
console.log("\nRecommended vs actual model per agent (applied true/false/unknown):");
if (Object.keys(verdicts).length) console.table(verdicts);
else console.log("No applied models recorded yet.");
