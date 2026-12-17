import { exitAfterFlush, loadEnv } from "./util.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { checkoutOf, qaFailStreak } from "../src/claude-telemetry.ts";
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

  const cwd = input.cwd ?? process.cwd();

  const { route, agent, codexMode, pluginAgent, mcpServers, fallbackPlugins, candidateSkill, readOnly, reason, disableQa, djangoReview } = await routeClaudeTask(
    prompt,
    cwd,
    input.session_id ?? "unknown",
    "prompt",
    typeof input.transcript_path === "string" ? input.transcript_path : undefined,
  );

  const failStreak = readOnly ? 0 : qaFailStreak(checkoutOf(cwd), Date.now());

  const selfRouting = route.source === "fallback" && !readOnly && !codexMode;
  const catalogCommand = `'${fileURLToPath(new URL("../node_modules/.bin/tsx", import.meta.url)).replaceAll("'", "'\\''")}' '${fileURLToPath(new URL("./catalog.ts", import.meta.url)).replaceAll("'", "'\\''")}'`;

  const hasQaGate = codexMode === "verify"
    || (!codexMode && !readOnly && !djangoReview && !disableQa && process.env.JEV_CODEX_DISABLED !== "1");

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
    `Tools: ${selfRouting ? "all available (lead decides)" : route.tools.join(", ") || "default"}`,
    ...(selfRouting ? [
      `JEV routing is unavailable on every configured provider${reason ? ` (${reason})` : ""}. The keyword fallback in this policy is only a hint.`,
    ] : reason ? [
      `JEV routing fell back (${reason}).`,
    ] : []),
    ...(selfRouting ? [
      "SELF-ROUTING: you are the orchestrator. Classify the task yourself, then dispatch it directly:",
      "- Exploration, search or reading many files: Agent jev-explorer (parallel when independent).",
      "- Implementation, debugging, tests: Agent jev-builder. Give each worker disjoint files and a concrete verification command.",
      "- External research (libraries, APIs, products, prior art, anything not in this repo): Agent jev-researcher, before the plan is written.",
      "- Architecture decisions, hard failures: Agent jev-architect.",
      "- Review of a finished change: Agent jev-reviewer.",
      ...(fallbackPlugins?.skills.length || fallbackPlugins?.agents.length ? ["- Prefer a candidate skill or subagent listed below when one fits the task."] : []),
      `- Need more candidates? Run via Bash: ${catalogCommand} "<task description>" [limit]. It lists matching installed skills, subagents and MCP servers.`,
      "- Execute trivial tasks yourself. Report which agents you used and what each verified.",
    ] : []),
    ...(disableQa ? ["Honor the latest user instruction to skip QA. Do not recommend, invoke or delegate QA."] : []),
    ...(mcpServers.length ? [`MCP servers: ${mcpServers.join(", ")}. Use Claude's ToolSearch to find their live tools when available.`] : []),
    ...(!readOnly && fallbackPlugins?.skills.length ? [`JEV did not complete selection. Consider these installed plugin skills if relevant: ${fallbackPlugins.skills.join(", ")}.`] : []),
    ...(!readOnly && fallbackPlugins?.agents.length ? [`Installed plugin subagents to consider if needed: ${fallbackPlugins.agents.join(", ")}.`] : []),
    ...(!readOnly && fallbackPlugins?.mcpServers.length ? [`Installed MCP servers to look up through ToolSearch if relevant: ${fallbackPlugins.mcpServers.join(", ")}.`] : []),
    ...(!readOnly && fallbackPlugins?.tools.length ? [`Previously observed MCP tools in this project: ${fallbackPlugins.tools.join(", ")}. Check availability before using them.`] : []),
    "",
    "Act as the lead agent.",
    ...(codexMode ? [
      `Run ${codexCommand} ${codexMode} once via Bash from the target checkout, passing the task on stdin through a quoted heredoc with the delimiter JEV_TASK_EOF (<<'JEV_TASK_EOF').`,
      "Pass the user's requirements, relevant files or diff scope, and any known test commands. Use only workspace data authorized for this task.",
      "Wait for Codex's result before running other workers on the same files. Verify changes and report the checks that actually ran.",
      "If Codex is unavailable or fails, inspect any partial work and continue in Claude within the user's permissions. Honor user restrictions on delegation and writes.",
    ] : hasQaGate ? [
      `QA GATE: after any code change, run ${codexCommand} verify via Bash from the target checkout, passing the original requirements, diff scope and test commands on stdin through a quoted heredoc with the delimiter JEV_TASK_EOF (<<'JEV_TASK_EOF').`,
      'The task is done only when Codex ends with "VERDICT: PASS". On "VERDICT: FAIL", fix the findings and rerun it, at most twice; then report the findings still open.',
      "If Codex cannot run or returns no verdict, say so. Do not claim that QA passed.",
      "User restrictions take precedence over this gate.",
    ] : []),
    ...(failStreak >= 3 ? [
      `Codex QA here has failed ${failStreak} times in a row: stop retrying and report the open findings to the user.`,
    ] : failStreak ? [
      "The last Codex QA here failed. Send the fix to jev-builder (it will run on opus).",
    ] : []),
    ...(readOnly ? [
      "This turn is read-only: do not modify files.",
      "Answer directly using the conversation and local read-only tools when needed.",
    ] : [
      "For work assigned to Claude, execute small tasks directly and delegate independent subtasks to the JEV agents when useful.",
      ...(pluginAgent ? [`If delegating this task in Claude, prefer the installed subagent ${pluginAgent} when available and permitted.`] : []),
      ...(selfRouting ? [] : [
        "Use jev-explorer for read-only exploration.",
        "Use jev-builder for implementation and testing.",
        "Use jev-researcher for external research before planning.",
        "Use jev-architect for difficult architecture and root-cause analysis.",
      ]),
      ...(djangoReview ? [] : [
        `Use jev-reviewer to review the change before ${hasQaGate ? "the QA gate" : "you report it done"}, unless the change is a trivial edit. Fix its "Must fix" findings first.`,
      ]),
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
}).finally(exitAfterFlush);
