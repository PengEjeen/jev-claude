import { loadEnv } from "./util.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { record } from "../src/claude-telemetry.ts";
import { agentTools } from "../src/claude-agent-tools.ts";
import { claimFork, ROUTING_MARKER } from "../src/claude-fork-claim.ts";

loadEnv();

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

  if (!task || task.split(/\r?\n/).some(line => line.trim() === ROUTING_MARKER)) return;

  // Preserve resumed or explicitly model-pinned calls.
  if (tool.resume || tool.model) return;

  const sessionId = input.session_id ?? "unknown";
  if (!claimFork(sessionId, input.tool_use_id)) return;
  const cwd = input.cwd ?? process.cwd();

  const { route, agent, candidateTools, candidateSkill, readOnly, disableQa, statusQuery } = await routeClaudeTask(
    task,
    cwd,
    sessionId,
    "fork",
    typeof input.transcript_path === "string" ? input.transcript_path : undefined,
  );

  // Do not rewrite execution based on failed inference.
  if (route.source === "fallback") return;

  // Preserve explicit advisor and implementation roles.
  // Never expand the permissions of a read-only worker.
  const selectedAgent =
    statusQuery ? "jev-haiku" :
    previousAgent === "jev-opus" ? previousAgent :
    previousAgent === "jev-sonnet" ? previousAgent :
    agent === "jev-sonnet" ? previousAgent :
    agent;
  const allowed = agentTools(cwd, selectedAgent);
  const skill = allowed.has("Skill") && (selectedAgent === "jev-sonnet" ||
    !/(?:^|[-_:])(?:fix|implement|deploy)(?:$|[-_:])/i.test(candidateSkill ?? "")) ? candidateSkill : null;
  const tools = candidateTools.filter(tool => allowed.has(tool));
  if (skill && !tools.includes("Skill")) tools.push("Skill");

  record("fork", {
    sessionId,
    toolUseId: input.tool_use_id,
    previousAgent,
    recommendedAgent: agent,
    selectedAgent,
    source: route.source,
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
      ...(readOnly ? ["Answer the question with read-only tools. Do not make changes or delegate."] : []),
      ...(disableQa ? ["Skip QA as requested by the user."] : []),
      `Reasoning effort: ${route.effort}`,
      "Respect your assigned role and permissions.",
      "Use available relevant skills only.",
    ].join("\n"),
  };

  console.error(
    `[JEV FORK] ${previousAgent} -> ${selectedAgent}`
  );

  console.log(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      updatedInput,
    },
  }));
}

main().catch(error => {
  console.error("[JEV FORK] Failed:", String(error));
});
