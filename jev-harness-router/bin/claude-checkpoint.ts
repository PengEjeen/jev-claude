import { basename, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { checkpoint, pendingHandover } from "../src/claude-plan-state.ts";
import { checkoutOf, record } from "../src/claude-telemetry.ts";

// PreToolUse for Edit|Write|NotebookEdit: asks once per complex request for a confirmed plan. Any failure allows the edit.
const planCommand = fileURLToPath(new URL("./jev-plan", import.meta.url));

function reason(sessionId: string): string {
  return `A complex request needs a confirmed plan before its first edit. Direct (only a trivial one-file edit or no file change): ${planCommand} direct "<why>" --session ${sessionId}. ` +
    `Else Write .jev-plan.json (strategy, reason, tasks [{id,title,requirement,files,readOnly,dependsOn}]) and run ${planCommand} register --file .jev-plan.json --session ${sessionId}. This asks once.`;
}

try {
  let text = "";
  for await (const chunk of process.stdin) text += chunk;
  const input = JSON.parse(text);
  const target = input.tool_input?.file_path ?? input.tool_input?.notebook_path;
  const sessionId = input.session_id;
  if (!input.agent_id && process.env.JEV_DISABLED !== "1" && typeof sessionId === "string" && typeof target === "string" && typeof input.cwd === "string") {
    const root = checkoutOf(input.cwd);
    const path = resolve(input.cwd, target);
    // the plan and request files are never blocked or counted
    if (/^\.jev-plan[\w.-]*\.json$/.test(basename(target)) || path.startsWith(join(root, ".jev") + sep)) process.exit(0);
    if (path.startsWith(root + sep)) {
      const owed = pendingHandover(sessionId);
      const { action, why } = owed ? { action: "deny", why: `await-${owed.kind}` } : checkpoint(sessionId);
      if (why !== "no-state" && why !== "not-needed") record("checkpoint", { sessionId, tool: input.tool_name, action, why });
      if (action === "deny") {
        process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: owed?.reason ?? reason(sessionId) } }));
      }
    }
  }
} catch { /* fail open */ }
process.exit(0);
