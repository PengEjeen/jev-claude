import { roleOf } from "../src/claude-agent-tools.ts";
import { join } from "node:path";
import { logDir, record } from "../src/claude-telemetry.ts";
import { classifyFailure } from "../src/claude-model-route.ts";
import { linesBackwards } from "../src/lines-backwards.ts";
import { parsePlanMarker } from "../src/claude-plan-types.ts";

/** The model and effort the fork hook asked for on this call, read back from the log. */
function requestedOf(toolUseId: unknown): { requestedModel?: unknown; requestedEffort?: unknown } {
  if (typeof toolUseId !== "string" || !toolUseId) return {};
  try {
    for (const line of linesBackwards(join(logDir(), "events.jsonl"), 1024 * 1024)) {
      let row: Record<string, unknown>;
      try { row = JSON.parse(line); } catch { continue; }
      if (row?.event === "fork" && row.toolUseId === toolUseId && row.modelApplied === true) {
        return { requestedModel: row.routedModel, requestedEffort: row.routedEffort };
      }
    }
  } catch {
    // No log yet: the request is simply not shown.
  }
  return {};
}

/** Did the model that ran match what was requested? Never true without proof. */
function appliedFlag(requested: unknown, resolved: string | undefined, used: string[] | undefined): boolean | "unknown" {
  if (typeof requested !== "string" || !/^(?:opus|sonnet|haiku)$/.test(requested)) return "unknown";
  const ran = resolved ? [resolved] : used?.length ? used : [];
  if (!ran.length) return "unknown";
  return ran.every(m => m === requested || m.startsWith(`claude-${requested}`));
}

const num = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : undefined);
const str = (value: unknown) => (typeof value === "string" ? value : undefined);

/** Reads Claude Code's tool_response defensively: any field may be missing or of another shape. */
function appliedOf(response: unknown) {
  const r = response && typeof response === "object" ? response as Record<string, unknown> : {};
  return {
    resolvedModel: str(r.resolvedModel),
    modelsUsed: Array.isArray(r.modelsUsed) ? r.modelsUsed.filter(m => typeof m === "string") : undefined,
    totalTokens: num(r.totalTokens),
    durationMs: num(r.totalDurationMs),
    toolUses: num(r.totalToolUseCount),
    status: str(r.status),
    agentId: str(r.agentId),
  };
}

/** Counts by status in a Workflow result: a JSON array, or an object holding one. Anything else (a launch message) is undefined: not known. */
function workflowStatuses(response: unknown): Record<string, number> | undefined {
  try {
    let value = response;
    if (typeof value === "string") value = JSON.parse(value);
    const rows = Array.isArray(value) ? value
      : value && typeof value === "object" ? Object.values(value).find(Array.isArray) : undefined;
    if (!Array.isArray(rows) || !rows.some(r => r && typeof r === "object" && typeof (r as { status?: unknown }).status === "string")) return undefined;
    const counts: Record<string, number> = {};
    for (const row of rows) {
      const status = row && typeof row === "object" && typeof (row as { status?: unknown }).status === "string"
        ? (row as { status: string }).status : "unknown";
      counts[status] = (counts[status] ?? 0) + 1;
    }
    return counts;
  } catch {
    return undefined;
  }
}

async function main() {
  const chunks: Buffer[] = [];

  for await (const chunk of process.stdin) {
    chunks.push(Buffer.from(chunk));
  }

  const input = JSON.parse(
    Buffer.concat(chunks).toString("utf8")
  );

  const event = String(input.hook_event_name ?? "");
  const tool = input.tool_input ?? {};

  // Which skills are actually invoked, to set against the ones the router recommends.
  if (input.tool_name === "Skill") {
    const skill = typeof tool.skill === "string" ? tool.skill.trim() : "";
    if (event === "PostToolUse" && skill) record("skill_use", { sessionId: input.session_id, agentId: input.agent_id, agentType: input.agent_type, skill });
    return;
  }

  if (input.tool_name === "Workflow") {
    const args = tool.args && typeof tool.args === "object" ? tool.args : {};
    const pieceCount = Array.isArray(args.pieces) ? args.pieces.length : 0;
    if (event === "PostToolUse") {
      const statuses = workflowStatuses(input.tool_response);
      record("plan_workflow", {
        sessionId: input.session_id,
        planId: typeof args.planId === "string" ? args.planId : undefined,
        pieceCount,
        launched: true,
        ...(statuses ? { statuses } : {}),
        statusKnown: Boolean(statuses),
      });
    }
    return;
  }

  const agent = String(tool.subagent_type ?? "");

  if (!agent.startsWith("jev-") && !/^[\w-]+:[\w-]+$/.test(agent)) return;

  const failed = event === "PostToolUseFailure";

  const failureKind = failed && typeof input.error === "string" ? classifyFailure(input.error) : undefined;
  record("agent_result", {
    sessionId: input.session_id,
    toolUseId: input.tool_use_id,
    agent,
    failed,
    interrupted: input.is_interrupt === true,
    ...(failed ? { failureKind: failureKind ?? "unknown" } : {}),
  });

  if (event === "PostToolUse") {
    const got = appliedOf(input.tool_response);
    const asked = requestedOf(input.tool_use_id);
    record("agent_applied", {
      sessionId: input.session_id,
      toolUseId: input.tool_use_id,
      agent,
      ...parsePlanMarker(tool.prompt),
      ...got,
      ...asked,
      applied: appliedFlag(asked.requestedModel, got.resolvedModel, got.modelsUsed),
    });
  }

  if (!failed || input.is_interrupt || !agent.startsWith("jev-")) return;

  const role = roleOf(agent);
  const nextAgent =
    role === "jev-explorer" ? "jev-builder" :
    role === "jev-builder" ? "jev-architect" :
    null;

  console.log(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: "PostToolUseFailure",
      additionalContext: [
        `[JEV] ${agent} failed.`,
        failureKind === "env" || failureKind === "spec"
          ? `This is a ${failureKind} problem, not a model one: fix the cause or ask the user, do not escalate.`
          : nextAgent
          ? `Consider escalation to ${nextAgent}.`
          : "Stop automatic escalation and diagnose the failure.",
        "Do not retry permission-denied or cancelled operations.",
        "Do not repeat the same failing task indefinitely.",
        "An Opus advisor must remain read-only.",
        "Verify the eventual result before reporting success.",
      ].join("\n"),
    },
  }));
}

main().catch(error => {
  console.error("[JEV RESULT]", String(error));
});
