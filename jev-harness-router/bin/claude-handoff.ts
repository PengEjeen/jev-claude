import { exitAfterFlush } from "./util.ts";
import { JEV_AGENTS, saveReport, startContext } from "../src/claude-handoff.ts";
import { record } from "../src/claude-telemetry.ts";

/** Subagents of one session share their reports through files: this saves them and lists them at start. */
async function main() {
  const chunks: Buffer[] = [];
  for await (const chunk of process.stdin) chunks.push(Buffer.from(chunk));
  const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));

  const event = String(input.hook_event_name ?? "");
  const type = typeof input.agent_type === "string" ? input.agent_type : "";
  const mine = JEV_AGENTS.includes(type);
  const common = { sessionId: input.session_id, agentId: input.agent_id };

  if (event === "PostToolUse") {
    // The payload may not say which agent called the tool: an absent type is accepted, a foreign one is not.
    if (input.tool_name !== "SubagentHandback" || (type && !mine)) return;
    const { written, bytes } = saveReport({ ...common, agentType: type, report: input.tool_input?.message });
    record("handoff", { kind: "handback", agentType: type || "unknown", written, bytes });
  } else if (event === "SubagentStop") {
    if (!mine) return;
    const { written, bytes } = saveReport({ ...common, agentType: type, report: input.last_assistant_message, keep: true });
    record("handoff", { kind: "stop", agentType: type, written, bytes });
  } else if (event === "SubagentStart") {
    if (!mine || typeof input.session_id !== "string" || !/^[\w-]+$/.test(input.session_id)) return;
    const { text, listed } = startContext(input.session_id, input.agent_id);
    console.log(JSON.stringify({ hookSpecificOutput: { hookEventName: "SubagentStart", additionalContext: text } }));
    record("handoff", { kind: "start", agentType: type, listed });
  }
}

main().catch(error => {
  console.error("[JEV HANDOFF] Failed:", String(error));
}).finally(exitAfterFlush);
