import { exitAfterFlush, loadEnv } from "./util.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { record } from "../src/claude-telemetry.ts";
import { agentTools, readOnlyAgent } from "../src/claude-agent-tools.ts";
import { hardBan, latestClaudeUserMessage } from "../src/claude-intent.ts";
import { claimFork, ROUTING_MARKER } from "../src/claude-fork-claim.ts";

loadEnv();

function reply(output: Record<string, unknown>) {
  console.log(JSON.stringify({ hookSpecificOutput: { hookEventName: "PreToolUse", ...output } }));
}

function deny(reason: string) {
  console.error(`[JEV FORK] denied: ${reason}`);
  reply({ permissionDecision: "deny", permissionDecisionReason: reason });
}

async function main() {
  const chunks: Buffer[] = [];

  for await (const chunk of process.stdin) {
    chunks.push(Buffer.from(chunk));
  }

  const input = JSON.parse(
    Buffer.concat(chunks).toString("utf8")
  );

  const tool = input.tool_input ?? {};

  const previousAgent = String(
    tool.subagent_type ?? ""
  );

  // Never replace unrelated or specialized agents.
  if (![
    "jev-haiku",
    "jev-sonnet",
    "jev-opus",
  ].includes(previousAgent)) return;

  const task = String(tool.prompt ?? "").trim();

  if (!task) return;

  const sessionId = input.session_id ?? "unknown";
  const cwd = input.cwd ?? process.cwd();
  const transcript = typeof input.transcript_path === "string" ? input.transcript_path : undefined;

  // A ban on changes is enforced by the worker's tool list, not by asking it nicely.
  const banned = hardBan(task) || hardBan(latestClaudeUserMessage(transcript, sessionId) ?? "");
  const restricted = banned ? readOnlyAgent(cwd,
    previousAgent === "jev-haiku" ? ["jev-haiku", "jev-opus"] : ["jev-opus", "jev-haiku"]) : undefined;
  if (banned && !restricted) {
    deny("Changes are forbidden and neither jev-opus nor jev-haiku is defined with read-only tools.");
    return;
  }

  // Preserve routed, resumed and explicitly model-pinned calls, apart from what a ban requires.
  if (tool.resume || tool.model || task.split(/\r?\n/).some(line => line.trim() === ROUTING_MARKER)) {
    if (!restricted || restricted === previousAgent) return;
    if (tool.resume) deny(`Changes are forbidden and a resumed ${previousAgent} keeps its write tools. Start a new ${restricted} agent.`);
    else reply({ updatedInput: { ...tool, subagent_type: restricted } });
    return;
  }

  if (!claimFork(sessionId, input.tool_use_id)) return;

  const { route, agent, candidateTools, candidateSkill, skillDropReason, readOnly, disableQa, statusQuery } = await routeClaudeTask(
    task,
    cwd,
    sessionId,
    "fork",
    transcript,
  );

  // Do not rewrite execution based on failed inference. A ban does not depend on it.
  if (route.source === "fallback" && !restricted) return;

  // Preserve explicit advisor and implementation roles.
  // Never expand the permissions of a read-only worker.
  const selectedAgent = restricted ?? (
    statusQuery ? "jev-haiku" :
    previousAgent === "jev-opus" ? previousAgent :
    previousAgent === "jev-sonnet" ? previousAgent :
    agent === "jev-sonnet" ? previousAgent :
    agent);
  const allowed = agentTools(cwd, selectedAgent);
  const canWrite = selectedAgent === "jev-sonnet" && !readOnly;
  const writeSkill = /(?:^|[-_:])(?:fix|implement|deploy)(?:$|[-_:])/i.test(candidateSkill ?? "");
  const skill = allowed.has("Skill") && (canWrite || !writeSkill) ? candidateSkill : null;
  const tools = candidateTools.filter(tool => allowed.has(tool));
  if (skill && !tools.includes("Skill")) tools.push("Skill");

  record("fork", {
    sessionId,
    toolUseId: input.tool_use_id,
    previousAgent,
    recommendedAgent: agent,
    selectedAgent,
    source: route.source,
    candidateSkill,
    skill,
    skillDropReason:
      skill ? null :
      !candidateSkill ? skillDropReason :
      !allowed.has("Skill") ? "agent-lacks-skill-tool" : "write-skill-on-read-only-worker",
  });

  const updatedInput = {
    ...tool,
    subagent_type: selectedAgent,
    prompt: [
      task,
      "",
      ROUTING_MARKER,
      `Recommended tools: ${tools.join(", ") || "none"}`,
      `Recommended skill: ${skill ?? "none"}`,
      ...(readOnly ? ["This task is read-only: do not modify files, make other changes or delegate."] : []),
      ...(disableQa ? ["Skip QA as requested by the user."] : []),
      `Reasoning effort: ${route.effort}`,
      "Respect your assigned role and permissions.",
      "Use available relevant skills only.",
    ].join("\n"),
  };

  console.error(
    `[JEV FORK] ${previousAgent} -> ${selectedAgent}`
  );

  reply({ updatedInput });
}

main().catch(error => {
  console.error("[JEV FORK] Failed:", String(error));
}).finally(exitAfterFlush);
