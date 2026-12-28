import { exitAfterFlush } from "./util.ts";
import { isJevAgent, reportLines, saveReport, startContext } from "../src/claude-handoff.ts";
import { boardDisabled, boardSize, post, setCursor } from "./board-lib.mjs";
import { capabilityUse, roleOf } from "../src/claude-agent-tools.ts";
import { takeDispatch } from "../src/claude-dispatch.ts";
import { record } from "../src/claude-telemetry.ts";

/** Subagents of one session share their reports through files: this saves them and lists them at start. */
async function main() {
  const chunks: Buffer[] = [];
  for await (const chunk of process.stdin) chunks.push(Buffer.from(chunk));
  const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));

  const event = String(input.hook_event_name ?? "");
  const type = typeof input.agent_type === "string" ? input.agent_type : "";
  const common = { sessionId: input.session_id, agentId: input.agent_id };
  const role = (isJevAgent(type) ? roleOf(type) : type) || "agent";
  const agent = typeof input.agent_id === "string" ? input.agent_id : "";

  /** DONE plus the FACT:/NEED: lines of a saved report go to the board, by the agent id or else the report's file name. */
  const share = (report: unknown, name?: string) => {
    if (boardDisabled() || !(agent || name) || typeof input.session_id !== "string") return;
    const by = { by: agent || name!, role };
    post(input.session_id, { ...by, kind: "DONE", text: role });
    for (const { kind, text } of reportLines(report)) post(input.session_id, { ...by, kind, text });
  };

  if (event === "PostToolUse") {
    if (input.tool_name !== "SubagentHandback") return;
    const { written, bytes, name } = saveReport({ ...common, agentType: type, report: input.tool_input?.message });
    share(input.tool_input?.message, name);
    record("handoff", { kind: "handback", agentType: type || "unknown", written, bytes });
  } else if (event === "SubagentStop") {
    const { written, bytes, name } = saveReport({ ...common, agentType: type, report: input.last_assistant_message, keep: true });
    share(input.last_assistant_message, name);
    record("handoff", { kind: "stop", agentType: type, written, bytes });
    const use = isJevAgent(type) ? capabilityUse(input.agent_transcript_path) : undefined;
    if (use) record("capabilities", { ...common, agentType: type, ...use });
  } else if (event === "SubagentStart") {
    if (type === "web-fetch" || typeof input.session_id !== "string" || !/^[\w-]+$/.test(input.session_id) || input.session_id === "unknown") return;
    // Sampled first: the summary covers the board up to here, and the cursor starts here, so a post in between arrives via PostToolUse.
    const size = boardSize(input.session_id);
    const first = agent ? takeDispatch(input.session_id, type || "general-purpose") ?? "" : "";
    const { text, listed } = startContext(input.session_id, input.agent_id, size, first);
    if (agent && !boardDisabled()) {
      post(input.session_id, { by: agent, role, kind: "RUNNING", text: first ? `${role}: ${first}` : role });
      setCursor(input.session_id, agent, size);
    }
    console.log(JSON.stringify({ hookSpecificOutput: { hookEventName: "SubagentStart", additionalContext: text } }));
    record("handoff", { kind: "start", agentType: type, listed });
  }
}

main().catch(error => {
  console.error("[JEV HANDOFF] Failed:", String(error));
}).finally(exitAfterFlush);
