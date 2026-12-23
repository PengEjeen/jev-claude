import { gate } from "../src/claude-gate.ts";
import { exitAfterFlush, loadEnv } from "./util.ts";

// Used by mod/hooks/register.js: one JSON object on stdin (or as argv[2]), one JSON line on stdout, exit 0 always.
async function main() {
  loadEnv();
  const chunks: Buffer[] = [];
  if (process.argv[2]) chunks.push(Buffer.from(process.argv[2])); // the mod passes the payload as an argument
  else for await (const chunk of process.stdin) chunks.push(Buffer.from(chunk));
  const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  console.log(JSON.stringify(gate({ ...input, cwd: input.cwd ?? process.cwd() })));
}

main().catch(() => console.log(JSON.stringify({ action: "pass", why: "error" }))).finally(exitAfterFlush);
