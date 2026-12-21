// PreToolUse hook on SendMessage: subagents may message only main; BOARD:/QUESTION: messages go to the board.
import { readFileSync } from "node:fs";
import { boardDisabled, post, stripEmoji } from "./board-lib.mjs";

const deny = (reason) => process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: reason } }));

let input;
try { input = JSON.parse(readFileSync(0, "utf8")); } catch { process.exit(0); }
const agent = input.agent_id;
if (!agent) process.exit(0);

const ti = input.tool_input ?? {};
const raw = String(ti.message ?? "");
const msg = raw.trim();
const who = { by: agent, role: input.agent_type ?? "agent" };

const EMOJI_DENIED = "Emoji are not allowed on the session board; send plain text.";

function route() {
  if (ti.to !== "main") {
    deny('Subagents can message only main. Share a fact with SendMessage to main and a message starting "BOARD: FACT", "BOARD: NEED".');
  } else if (boardDisabled()) { // the safety rule above stays; nothing is posted, so no prefix is required
    if (msg.startsWith("BOARD:")) deny("The session board is off in this run; include the fact in your final report.");
    else if (msg.startsWith("QUESTION:")) deny("The session board is off in this run; put the question and your assumption in your final report.");
  } else if (/^(BOARD:\s*(FACT|NEED)\b|QUESTION:)/.test(msg) && stripEmoji(raw) !== raw) {
    deny(EMOJI_DENIED);
  } else if (/^BOARD:\s*(FACT|NEED)\b/.test(msg)) {
    const [, kind, text] = /^BOARD:\s*(FACT|NEED)\b\s*(.*)$/s.exec(msg);
    const e = post(input.session_id, { ...who, kind, text });
    deny(e ? `Posted to the session board as #${e.n}. Not delivered to the lead by design; nothing to retry.` : "Not posted: empty text or no valid session.");
  } else if (msg.startsWith("QUESTION:")) {
    // Count what was sent: only the prefix and one space go, trailing spaces count.
    const body = raw.trimStart().slice("QUESTION:".length).replace(/^ /, "");
    const text = body.trim();
    if (!text) deny("The question is empty. Send one summary line after \"QUESTION:\".");
    else if ([...body].length > 200 || /[\r\n\u2028\u2029]/.test(raw)) deny("A question is one summary line of 200 characters or fewer. Shorten it and send again; state your assumption and keep working meanwhile.");
    else if (!post(input.session_id, { ...who, kind: "QUESTION", text })) deny("Question not posted: no valid session board. State your assumption and keep working; put the question in your report.");
  } else {
    deny('Start with "QUESTION:" (one line, 200 characters or fewer) or "BOARD: FACT"/"BOARD: NEED".');
  }
}

// A failed write must not fail open: SendMessage would then reach main.
try { route(); } catch { deny("The session board could not be written; nothing was delivered. State your assumption and keep working."); }
