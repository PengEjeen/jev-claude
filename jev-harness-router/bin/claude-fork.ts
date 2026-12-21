import { randomUUID } from "node:crypto";
import { exitAfterFlush, loadEnv } from "./util.ts";
import { routeClaudeTask, useSkill } from "../src/claude-routing.ts";
import { checkoutOf, record, worstQaFail } from "../src/claude-telemetry.ts";
import { agentTools, isReadOnlyAgent, readOnlyAgent, roleOf } from "../src/claude-agent-tools.ts";
import { claudeForkIntent, hardBan, latestClaudeUserMessage } from "../src/claude-intent.ts";
import { userBan } from "../src/claude-ban.ts";
import { claimFork, ROUTING_MARKER } from "../src/claude-fork-claim.ts";
import { routeModel, type ModelRoute } from "../src/claude-model-route.ts";
import { directGuard } from "../src/claude-strategy.ts";
import { claimDispatch, recordDispatch } from "../src/claude-dispatch.ts";

loadEnv();

/** After this many failed QA runs in a row, a stronger model is no longer the answer. */
const STOP_AFTER = 3;

// The id of this call's queued task line; a denied or retyped call must not leave it claimable.
let queued = "";
let queuedType = "";
let session: unknown;

function reply(output: Record<string, unknown>) {
  const updated = output.updatedInput as { subagent_type?: string; prompt?: string } | undefined;
  if (updated?.subagent_type && updated.subagent_type !== queuedType) {
    claimDispatch(session, queued);
    // A new id per type, so a repeated delivery of this call is still recorded once.
    queued = `${queued}/${updated.subagent_type}`;
    recordDispatch(session, queued, queuedType = updated.subagent_type, updated.prompt);
  }
  console.log(JSON.stringify({ hookSpecificOutput: { hookEventName: "PreToolUse", ...output } }));
}

function deny(reason: string) {
  console.error(`[JEV FORK] denied: ${reason}`);
  claimDispatch(session, queued);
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

  const task = String(tool.prompt ?? "").trim();

  const sessionId = input.session_id ?? "unknown";
  // The turn and dispatch helpers get only a real id: "" names no session, so they share nothing.
  const ownSession: string = typeof input.session_id === "string" ? input.session_id : "";
  // Before any path below: the SubagentStart hook reads this to say what the agent works on.
  session = ownSession;
  queuedType = previousAgent;
  queued = typeof input.tool_use_id === "string" && input.tool_use_id ? input.tool_use_id : randomUUID();
  recordDispatch(ownSession, queued, previousAgent, tool.prompt);
  const cwd = input.cwd ?? process.cwd();
  const transcript = typeof input.transcript_path === "string" ? input.transcript_path : undefined;
  // Auto mode rejects a call whose input a hook changed after its review, so here the hook
  // never returns updatedInput: it adds context, or denies and says what to send instead.
  const auto = input.permission_mode === "auto";

  // A ban on changes is enforced by the worker's tool list, not by asking it nicely. The
  // user's message counts as the prompt hook's classifier answered it, else by the regex. The
  // task is classified only on the routed path below; until then the regex stands in.
  const latestUser = latestClaudeUserMessage(transcript, ownSession);
  const userBanned = userBan(ownSession, latestUser);
  let banned = userBanned || hardBan(task);

  // Soft guard against agents on a simple turn: ban paths decide first, a resume or a non-jev agent is not judged.
  const guard = directGuard(ownSession, banned ? "ban" : tool.resume ? "resume" : previousAgent.startsWith("jev-") ? undefined : "not-jev");
  const guardField = { directGuard: guard.verdict };
  if (guard.reason) {
    record("fork", { sessionId, toolUseId: input.tool_use_id, previousAgent, source: "direct-guard", ...guardField });
    deny(guard.reason);
    return;
  }

  // Per-call model and effort. In auto mode the decision is only logged, as the input is never rewritten.
  const modelRoute = (agent: string, readOnly: boolean, streak: number) => routeModel({
    agent, prompt: task.split(ROUTING_MARKER)[0]!, failStreak: streak, readOnly,
    explicitModel: tool.model, explicitEffort: tool.effort,
  });
  const routeFields = (r: ModelRoute) => ({ ...(r.model && { model: r.model }), ...(r.effort && { effort: r.effort }) });
  const routeLog = (r: ModelRoute) => ({
    routedModel: r.model, routedEffort: r.effort, modelReason: r.reason, modelApplied: r.applied && !auto,
  });
  // For agents the routing below leaves alone: only model and effort may change.
  const modelOnly = (agent: string) => {
    const r = modelRoute(agent, false, 0);
    if (tool.resume || !task || !r.applied) return;
    record("fork", { sessionId, toolUseId: input.tool_use_id, previousAgent, selectedAgent: agent, source: "model-only", ...guardField, ...routeLog(r) });
    if (!auto) reply({ updatedInput: { ...tool, ...routeFields(r) } });
  };

  // jev-reviewer has a shell, so the tool list cannot enforce the user's ban on changes for it.
  // Only what the user said counts: a lead that tells the reviewer not to edit is just repeating its role.
  if (previousAgent === "jev-reviewer") {
    if (userBanned) deny('Changes are forbidden and jev-reviewer has a shell. jev-architect has none, so run git diff or git show yourself, paste the output into the prompt (or save it outside the repository, in the session scratchpad or a temp dir, and name that path), and repeat the review with subagent_type: "jev-architect".');
    else modelOnly(previousAgent);
    return;
  }

  // A resumed agent keeps the tools it started with, whatever the call names, so under a ban
  // no resume goes ahead: the lead starts a fresh read-only worker instead.
  if (banned && tool.resume) {
    deny("Changes are forbidden, so no agent may be resumed. Start a new jev-architect or jev-explorer agent instead.");
    return;
  }

  // Unrelated or specialized agents are never routed. Under a ban, one that may have write
  // tools (a call without subagent_type runs general-purpose) still goes to a read-only worker.
  const role = roleOf(previousAgent);
  if (!["jev-explorer", "jev-builder", "jev-architect"].includes(role)) {
    if (!banned || (previousAgent && isReadOnlyAgent(cwd, previousAgent))) {
      if (role === "jev-researcher") modelOnly(previousAgent);
      return;
    }
    const name = previousAgent || "general-purpose";
    const worker = readOnlyAgent(cwd, ["jev-architect", "jev-explorer"]);
    if (!worker) deny(`Changes are forbidden and ${name} may have write tools, but neither jev-architect nor jev-explorer is defined with read-only tools.`);
    else if (auto) deny(`Changes are forbidden and ${name} may have write tools. Repeat it with subagent_type: "${worker}".`);
    else reply({ updatedInput: { ...tool, subagent_type: worker } });
    return;
  }

  if (!task) return;
  let restricted: string | undefined;
  // Picks the read-only worker a ban needs. False when the call has been denied instead.
  const restrict = () => {
    restricted = banned ? readOnlyAgent(cwd, [previousAgent,
      ...(role === "jev-explorer" ? ["jev-explorer", "jev-architect"] : ["jev-architect", "jev-explorer"])]) : undefined;
    if (banned && !restricted) {
      deny("Changes are forbidden and neither jev-architect nor jev-explorer is defined with read-only tools.");
      return false;
    }
    // The retry this asks for passes: it names `restricted`.
    if (auto && restricted && restricted !== previousAgent) {
      deny(`Changes are forbidden and ${previousAgent} is not the read-only worker for this call. Repeat it with subagent_type: "${restricted}".`);
      return false;
    }
    return true;
  };

  const { streak: failStreak, unit: failUnit } = worstQaFail(checkoutOf(cwd), Date.now());
  // A named unit's streak holds back that unit only; runs without --unit keep the old wording.
  const failScope = failUnit ? ` for unit "${failUnit}"` : "";
  const failOnly = failUnit ? ` This applies to unit "${failUnit}" only: other units may proceed.` : "";

  // For the paths that have no classifier verdict to go by. A routing block appended by an
  // earlier hook is not part of the task, and its read-only note already counts as a ban.
  const readsOnly = () => claudeForkIntent(task.split(ROUTING_MARKER)[0]!.trim(), cwd, latestUser).readOnly;

  // What recent QA failures mean for a call that is about to write code.
  const escalation = (selectedAgent: string, readOnly: boolean) => {
    const applies = failStreak > 0 && roleOf(selectedAgent) === "jev-builder" && !readOnly && !banned;
    const escalated = applies && failStreak < STOP_AFTER && !tool.model;
    return {
      escalated,
      context: applies && failStreak >= STOP_AFTER ? {
        additionalContext: `[JEV] Codex QA has failed ${failStreak} times in a row in this checkout${failScope}. Do not escalate or retry again: stop and report the open findings to the user.${failOnly}`,
      } : {},
    };
  };

  // Asks for each task once per failure streak: a caller that repeats it without a model
  // is let through unescalated rather than denied forever.
  const asksForOpus = (escalated: boolean) =>
    auto && escalated && claimFork(sessionId, `opus\0${failStreak}\0${task}`);

  const escalationFields = (escalated: boolean, asked: boolean) => ({
    escalated: escalated && !auto,
    ...(auto ? { escalationRequested: asked } : {}),
    qaFailStreak: failStreak,
  });

  const denyForOpus = () => deny(
    `Codex QA has failed ${failStreak} time(s) in a row in this checkout${failScope}, so this fix should run on a stronger model. Repeat the same Agent call with model: "opus" added.${failOnly}`
  );

  // The outcome for a call whose only possible change is the model.
  const finish = (escalated: boolean, asked: boolean, context: Record<string, unknown>, r: ModelRoute) => {
    if (asked) return denyForOpus();
    const fields = auto ? {} : { ...(escalated ? { model: "opus" } : {}), ...routeFields(r) };
    const output = { ...(Object.keys(fields).length ? { updatedInput: { ...tool, ...fields } } : {}), ...context };
    if (Object.keys(output).length) reply(output);
  };

  // Preserve routed, resumed and explicitly model-pinned calls, apart from what a ban requires.
  // A resume under a ban never gets here: it was decided above.
  if (tool.resume || tool.model || task.split(/\r?\n/).some(line => line.trim() === ROUTING_MARKER)) {
    if (!restrict()) return;
    if (restricted && restricted !== previousAgent) {
      reply({ updatedInput: { ...tool, subagent_type: restricted } });
      return;
    }
    // A resumed agent is left entirely alone.
    if (tool.resume || !failStreak || !claimFork(sessionId, input.tool_use_id)) return;
    const { escalated, context } = escalation(previousAgent, readsOnly());
    const asked = asksForOpus(escalated);
    record("fork", {
      sessionId,
      toolUseId: input.tool_use_id,
      previousAgent,
      selectedAgent: previousAgent,
      source: "preserved",
      ...guardField,
      ...escalationFields(escalated, asked),
    });
    finish(escalated, asked, context, { reason: "preserved", applied: false });
    return;
  }

  if (!claimFork(sessionId, input.tool_use_id)) return;

  const routed = await routeClaudeTask(
    task,
    cwd,
    sessionId,
    "fork",
    transcript,
    { latestUser, userBanned },
  );
  const { route, agent, candidateTools, candidateSkill, skillDropReason, readOnly, disableQa, statusQuery } = routed;
  // The classifier has now read the task: its answer on a ban replaces the regex's guess.
  banned = routed.banned;
  if (!restrict()) return;

  // Do not rewrite execution based on failed inference. A ban does not depend on it, and
  // neither does escalation, which changes the model and nothing else.
  if (route.source === "fallback" && !restricted) {
    const { escalated, context } = escalation(previousAgent, readOnly || readsOnly());
    const asked = asksForOpus(escalated);
    const r = modelRoute(previousAgent, readOnly || readsOnly(), escalated ? failStreak : 0);
    record("fork", {
      sessionId,
      toolUseId: input.tool_use_id,
      previousAgent,
      selectedAgent: previousAgent,
      source: route.source,
      ...guardField,
      ...escalationFields(escalated, asked),
      ...routeLog(r),
    });
    finish(escalated, asked, context, r);
    return;
  }

  // Preserve explicit advisor and implementation roles.
  // Never expand the permissions of a read-only worker.
  // In auto mode the caller's agent is what runs; under a ban it is already `restricted`.
  const wanted =
    statusQuery ? "jev-explorer" :
    role === "jev-architect" || role === "jev-builder" || agent === "jev-builder" ? previousAgent :
    agent;
  const selectedAgent = auto ? previousAgent : restricted ?? (roleOf(wanted) === role ? previousAgent : wanted);
  const allowed = agentTools(cwd, selectedAgent);
  const canWrite = roleOf(selectedAgent) === "jev-builder" && !readOnly;
  const writeSkill = /(?:^|[-_:])(?:fix|implement|deploy)(?:$|[-_:])/i.test(candidateSkill ?? "");
  // Auto mode leaves the delegated prompt as written, so no skill reaches the worker.
  const skill = !auto && allowed.has("Skill") && (canWrite || !writeSkill) ? candidateSkill : null;
  const tools = candidateTools.filter(tool => allowed.has(tool));
  if (skill && !tools.includes("Skill")) tools.push("Skill");
  const { escalated, context } = escalation(selectedAgent, readOnly);
  const asked = asksForOpus(escalated);
  const r = modelRoute(selectedAgent, readOnly, escalated ? failStreak : 0);

  record("fork", {
    sessionId,
    toolUseId: input.tool_use_id,
    previousAgent,
    recommendedAgent: agent,
    selectedAgent,
    source: route.source,
    ...guardField,
    ...escalationFields(escalated, asked),
    ...routeLog(r),
    candidateSkill,
    skill,
    skillDropReason:
      skill ? null :
      !candidateSkill ? skillDropReason :
      auto ? "auto-mode-prompt-unchanged" :
      !allowed.has("Skill") ? "agent-lacks-skill-tool" : "write-skill-on-read-only-worker",
  });

  const notes = [
    ...(readOnly ? ["This task is read-only: do not modify files, make other changes or delegate."] : []),
    ...(disableQa ? ["Skip QA as requested by the user."] : []),
  ];

  if (auto) {
    if (asked) return denyForOpus();
    // This reaches the lead, not the worker, so it carries only what the lead can act on.
    const additionalContext = [
      ...(notes.length ? ["[JEV] Auto mode: the delegated prompt was left as written, without these routing notes.", ...notes] : []),
      ...(context.additionalContext ? [context.additionalContext] : []),
    ].join("\n");
    if (additionalContext) reply({ additionalContext });
    return;
  }

  const updatedInput = {
    ...tool,
    ...(escalated ? { model: "opus" } : {}),
    ...routeFields(r),
    subagent_type: selectedAgent,
    prompt: [
      task,
      "",
      ROUTING_MARKER,
      `Recommended tools: ${tools.join(", ") || "none"}`,
      `Recommended skill: ${skill ?? "none"}`,
      ...(skill ? [`Required: before other work, ${useSkill(skill)}`] : []),
      ...notes,
      `Reasoning effort: ${route.effort}`,
      "Respect your assigned role and permissions.",
      "Use available relevant skills only.",
    ].join("\n"),
  };

  console.error(
    `[JEV FORK] ${previousAgent} -> ${selectedAgent}${escalated ? " (opus after failed QA)" : ""}`
  );

  reply({ updatedInput, ...context });
}

main().catch(error => {
  console.error("[JEV FORK] Failed:", String(error));
}).finally(exitAfterFlush);
