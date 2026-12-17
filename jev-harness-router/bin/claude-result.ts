import { roleOf } from "../src/claude-agent-tools.ts";
import { record } from "../src/claude-telemetry.ts";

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
    if (event === "PostToolUse" && skill) record("skill_use", { sessionId: input.session_id, skill });
    return;
  }

  const agent = String(tool.subagent_type ?? "");

  if (!agent.startsWith("jev-") && !/^[\w-]+:[\w-]+$/.test(agent)) return;

  const failed = event === "PostToolUseFailure";

  record("agent_result", {
    sessionId: input.session_id,
    toolUseId: input.tool_use_id,
    agent,
    failed,
    interrupted: input.is_interrupt === true,
  });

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
        nextAgent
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
