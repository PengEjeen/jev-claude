import { readFileSync, rmSync } from "node:fs";
import { basename, resolve, sep } from "node:path";
import { registerPlan } from "../src/claude-plan.ts";
import { latestPlanSession, readPlanState } from "../src/claude-plan-state.ts";

const out = (value: unknown, code = 0) => { console.log(JSON.stringify(value)); process.exitCode = code; };
const fail = (...errors: string[]) => out({ error: errors[0], errors }, 1);

try {
  const [cmd, ...all] = process.argv.slice(2);
  // --session and --file take a value; what is left is the positional words
  const flag = (name: string) => all[all.indexOf(name) + 1] as string | undefined;
  const words = all.filter((a, i) => !a.startsWith("--") && !all[i - 1]?.startsWith("--"));
  const cwd = process.env.JEV_CALLER_CWD ?? process.cwd();
  const sessionId = (all.includes("--session") ? flag("--session") : undefined) || process.env.CLAUDE_SESSION_ID || process.env.CLAUDE_CODE_SESSION_ID || latestPlanSession(cwd);
  const send = (input: unknown) => {
    const r = registerPlan(input, { ...(sessionId && { sessionId }), cwd });
    if (r.ok) out(r.result); else fail(...r.errors);
    return r.ok;
  };
  if (cmd === "register") {
    const file = all.includes("--file") ? flag("--file") : undefined;
    const path = file ? resolve(cwd, file) : undefined;
    let input: unknown;
    try { input = JSON.parse(readFileSync(path ?? 0, "utf8")); } catch { input = undefined; }
    if (input === undefined) fail(path ? `${path} must hold the plan as JSON` : "stdin must be the plan as JSON");
    else if (send(input) && path && basename(path).startsWith(".jev-plan") && path.startsWith(resolve(cwd) + sep)) rmSync(path, { force: true });
  } else if (cmd === "direct") {
    if (!words.length) fail('usage: jev-plan direct "<reason words>" [--session <id>]');
    else send({ strategy: "direct", reason: words.join(" ") });
  } else if (cmd === "show") {
    const plan = sessionId ? readPlanState(sessionId)?.plan : undefined;
    if (plan) out(plan); else fail("no plan stored for this session");
  } else fail("usage: jev-plan register [--file <path>]|direct <reason>|show [--session <id>]");
} catch (e) {
  fail(`jev-plan failed: ${e instanceof Error ? e.message : String(e)}`);
}
