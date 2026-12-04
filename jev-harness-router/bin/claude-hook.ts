import { loadEnv } from "./util.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { fileURLToPath } from "node:url";

loadEnv();

const codexPath = fileURLToPath(new URL("./codex-task.sh", import.meta.url));
const codexCommand = `'${codexPath.replaceAll("'", "'\\''")}'`;

async function main() {
  const chunks: Buffer[] = [];

  for await (const chunk of process.stdin) {
    chunks.push(Buffer.from(chunk));
  }

  const input = JSON.parse(
    Buffer.concat(chunks).toString("utf8")
  );

  const prompt = String(input.prompt ?? "").trim();

  if (!prompt || prompt.startsWith("/")) return;

  const { route, agent, codexMode, pluginAgent, mcpServers, fallbackPlugins, candidateSkill, readOnly, disableQa, djangoReview } = await routeClaudeTask(
    prompt,
    input.cwd ?? process.cwd(),
    input.session_id ?? "unknown",
    "prompt",
    typeof input.transcript_path === "string" ? input.transcript_path : undefined,
  );

  const context = [
    "[JEV ORCHESTRATION POLICY]",
    `Source: ${route.source}`,
    `Primary runner: ${codexMode ? `Codex (${codexMode})` : "Claude Code"}`,
    `Recommended agent: ${pluginAgent ?? agent}`,
    `Recommended model: ${route.model}`,
    `Effort: ${route.effort}`,
    `Skill: ${route.skill ?? "none"}`,
    ...(!route.skill && candidateSkill ? [
      `The installed ${agent} definition does not allow Skill. If the lead has Skill, invoke ${candidateSkill} in the lead session.`,
    ] : []),
    `Tools: ${route.tools.join(", ") || "default"}`,
    ...(disableQa ? ["Honor the latest user instruction to skip QA. Do not recommend, invoke or delegate QA."] : []),
    ...(mcpServers.length ? [`MCP servers: ${mcpServers.join(", ")}. Use Claude's ToolSearch to find their live tools when available.`] : []),
    ...(fallbackPlugins?.skills.length ? [`JEV did not complete selection. Consider these installed plugin skills if relevant: ${fallbackPlugins.skills.join(", ")}.`] : []),
    ...(fallbackPlugins?.agents.length ? [`Installed plugin subagents to consider if needed: ${fallbackPlugins.agents.join(", ")}.`] : []),
    ...(fallbackPlugins?.mcpServers.length ? [`Installed MCP servers to look up through ToolSearch if relevant: ${fallbackPlugins.mcpServers.join(", ")}.`] : []),
    ...(fallbackPlugins?.tools.length ? [`Previously observed MCP tools in this project: ${fallbackPlugins.tools.join(", ")}. Check availability before using them.`] : []),
    "",
    "Act as the lead agent.",
    ...(codexMode ? [
      `Run ${codexCommand} ${codexMode} once via Bash from the target checkout, passing the task on stdin using a quoted heredoc.`,
      "Pass the user's requirements, relevant files or diff scope, and any known test commands. Use only workspace data authorized for this task.",
      "Wait for Codex's result before running other workers on the same files. Verify changes and report the checks that actually ran.",
      "If Codex is unavailable or fails, inspect any partial work and continue in Claude within the user's permissions. Honor user restrictions on delegation and writes.",
    ] : !readOnly && !djangoReview && process.env.JEV_CODEX_DISABLED !== "1" ? [
      `After substantial Claude implementation, use ${codexCommand} verify via Bash for independent verification when it fits the task and the user permits it.`,
      "Run from the target checkout and pass the original requirements, diff scope and known test commands on stdin using a quoted heredoc.",
    ] : []),
    ...(readOnly ? ["Answer directly using the conversation and local read-only tools when needed."] : [
      "For work assigned to Claude, execute small tasks directly and delegate independent subtasks to the JEV agents when useful.",
      ...(pluginAgent ? [`If delegating this task in Claude, prefer the installed subagent ${pluginAgent} when available and permitted.`] : []),
      "Use jev-haiku for read-only exploration.",
      "Use jev-sonnet for implementation and testing.",
      "Use jev-opus for difficult architecture and review.",
      "Invoke a recommended available Skill using its exact name, including the plugin namespace, when relevant.",
      "Run independent read-only workers in parallel.",
      "Avoid concurrent writes to the same files.",
      "Verify implementations with actual tests.",
      "Escalate unresolved failures when justified.",
    ]),
    "Do not override permissions or user constraints.",
    "[END JEV ORCHESTRATION POLICY]",
  ].join("\n");

  console.error(
    "[JEV WHY]", route.why
  );

  console.error(
    `[JEV] ${agent} | ${route.skill ?? "-"} | ` +
    `${route.source} | ${Math.round(route.telemetry.totalMs)}ms`
  );

  console.log(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: "UserPromptSubmit",
      additionalContext: context,
    },
  }));
}

main().catch(error => {
  console.error("[JEV] Hook failed:", String(error));
});
