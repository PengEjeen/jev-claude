// Lead CLI: node board.mjs post --session <id> --kind ANSWER|DECISION|FACT [--re <by>#<n>] "<text>" | show --session <id>
import { parseArgs } from "node:util";
import { boardDisabled, boardDir, post, summary } from "./board-lib.mjs";

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: { session: { type: "string" }, kind: { type: "string" }, re: { type: "string" } },
});
const [cmd, ...rest] = positionals;
if (boardDisabled() && (cmd === "post" || cmd === "show")) { console.log("board is off in this run"); process.exit(0); }
const session = values.session ?? process.env.CLAUDE_CODE_SESSION_ID ?? process.env.CLAUDE_SESSION_ID;
if (!session) { console.error("board: pass --session <id> or set CLAUDE_CODE_SESSION_ID"); process.exit(2); }
if (!boardDir(session)) { console.error(`board: invalid session id "${session}"`); process.exit(2); }

if (cmd === "show") {
  console.log(summary(session, 20000)); // the lead needs every open item and its [by#n]
} else if (cmd === "post") {
  if (!["ANSWER", "DECISION", "FACT"].includes(values.kind ?? "")) { console.error("board: --kind must be ANSWER, DECISION or FACT"); process.exit(2); }
  const e = post(session, { by: "main", role: "lead", kind: values.kind, text: rest.join(" "), ...(values.re ? { re: values.re } : {}) });
  if (!e) { console.error("board: nothing posted (empty text or invalid session)"); process.exit(1); }
  console.log(`#${e.n}`);
} else {
  console.error("usage: board.mjs post|show --session <id> ...");
  process.exit(2);
}
