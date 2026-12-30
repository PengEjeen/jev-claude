// PreToolUse (Bash) and PostToolUse (Bash|Edit|Write|NotebookEdit) hook: a test, build, lint or type-check
// command that already passed is refused while nothing changed since. Plain node, fails open, logs nothing.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { closeSync, existsSync, lstatSync, mkdirSync, openSync, readFileSync, readSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { basename, dirname, isAbsolute, join, resolve } from "node:path";
import { boardDir } from "./board-lib.mjs";

const PASS_MS = 30 * 60 * 1000;
const ID = /^[A-Za-z0-9_-]+$/;
const hash = (...parts) => createHash("sha256").update(parts.join("\0")).digest("hex").slice(0, 32);

// A shell word without expansions or operators.
const WORD = String.raw`(?:'[^']*'|"[^"\\$\x60]*"|\\.|[^\s'"\\;&|<>$\x60()])+`;
const CD = new RegExp(`^cd\\s+(${WORD})\\s*&&\\s*`);
const unquote = (w) => w.replace(/'([^']*)'|"([^"]*)"|\\(.)/g, (_, a, b, c) => a ?? b ?? c);

/** {dir, cmd} of a plain command (optional leading `cd <dir> &&`); null for anything else. */
function parse(command, cwd) {
  let cmd = command.trim(), dir = cwd;
  const cd = CD.exec(cmd);
  if (cd) {
    const to = unquote(cd[1]);
    if (to.startsWith("~") || to.startsWith("-")) return null;
    dir = resolve(cwd, to);
    cmd = cmd.slice(cd[0].length);
  }
  return !cmd || /[;&|<>`$()\r\n]/.test(cmd) ? null : { dir, cmd };
}

// A redirection, an operator or a word of quotes, escapes and plain variables; $( ), backticks and ( ) match nothing.
const TOKEN = /(?<gap>[ \t]+|\\\n)|(?<redirect>(?:\d*(?:>>|>\||>|<)|&>>?)(?:&[\d-]|[ \t]*(?:'[^']*'|"(?:\\.|[^"\\`])*"|[^\s'";&|<>`()]+))?)|(?<op>&&|\|\||[;&|\n])|(?<word>(?:'[^']*'|"(?:\\.|[^"\\`])*"|\\.|\$(?!\()|[^\s'"\\;&|<>`()$])+)/y;

/** The {dir, cmd} parts of a piped, redirected or combined command; [] when it cannot be read (so it is allowed). */
function segments(command, cwd) {
  if (command.includes("<<")) return [];
  const out = [];
  let dir = cwd, words = [], comment = false;
  const end = (op) => {
    if (words[0] === "cd") {
      // a cd in a pipeline or background job does not move the shell
      if (op !== "|" && op !== "&") {
        const to = words.length === 2 ? unquote(words[1]) : "~";
        dir = /^[~-]|\$/.test(to) ? null : isAbsolute(to) ? to : dir && resolve(dir, to);
      }
    } else if (words.length && dir) out.push({ dir, cmd: words.join(" ") });
    words = [];
  };
  for (let at = 0; at < command.length; at = TOKEN.lastIndex) {
    TOKEN.lastIndex = at;
    const m = TOKEN.exec(command);
    if (!m) return [];
    const { op, word } = m.groups;
    if (op === "\n") comment = false;
    else if (word?.startsWith("#")) comment = true;
    if (comment) continue;
    if (word) words.push(word);
    if (op) end(op);
  }
  end("");
  return out;
}

/** The part of a command that starts a listed full test run or production build. */
function fullRun(command, cwd, suite) {
  const full = suite
    .filter((c) => (c?.kind === "test" || c?.kind === "build") && typeof c.cmd === "string" && c.scoped !== c.cmd)
    .flatMap((c) => segments(c.cmd, cwd).map((s) => ({ ...s, kind: c.kind, scoped: c.scoped })));
  for (const s of segments(command, cwd)) {
    const hit = full.find((f) => f.dir === s.dir && f.cmd === s.cmd);
    if (hit) return hit;
  }
}

const READ_ONLY = /^(?:git(?:\s+-C\s+\S+)?\s+(?:status|diff|log|show)|ls|cat|rg|grep|head|tail)(?=\s|$)/;
const readOnly = (p) => !!p && READ_ONLY.test(p.cmd) && !/\s--(?:output|pre)\b/.test(p.cmd);
const CHECK = new RegExp(`^(?:[A-Za-z_]\\w*=\\S*\\s+)*(?:(?:npx|bunx|pnpm exec|yarn exec|uv run|poetry run|pipenv run|bundle exec)\\s+(?:--no-install\\s+)?)?(?:\\./node_modules/\\.bin/)?(?:${[
  "(?:npm|pnpm|yarn|bun)\\s+(?:(?:--prefix|-C|--filter|-w)\\s+\\S+\\s+)?(?:run\\s+)?(?:t|test|build|lint|typecheck|type-check|check-types|tsc)(?::[\\w:.-]+)?",
  "vitest|jest|mocha|pytest|tsc|vue-tsc|svelte-check|eslint|mypy|pyright|flake8|pylint|rspec|phpunit|ctest|playwright test|ruff check|biome (?:check|lint|ci)",
  "python3? -m (?:pytest|unittest|mypy)|python3? manage\\.py test",
  "(?:go|cargo) (?:test|build|vet|check|clippy)",
  "(?:mvn|gradle|\\./gradlew|\\./mvnw) (?:test|verify|build|check)",
  "(?:make|dotnet|swift|deno|mix) (?:test|build|lint|check|typecheck)",
  "(?:next|vite|ng|nx|turbo)(?: run)? (?:test|build|lint|typecheck)",
].join("|")})(?=\\s|$)`);
// These rewrite files or never end, so they are not a check.
const MUTATES = /\s(?:--fix|--write|--apply|--update(?:-?[Ss]napshots?)?|-u|--watch)(?=\s|=|$)|:(?:fix|write|update|watch)\b/;

const git = (dir, ...args) => execFileSync("git", ["-C", dir, ...args], { encoding: "utf8", timeout: 2000, maxBuffer: 4 * 1024 * 1024, stdio: ["ignore", "pipe", "ignore"], env: { ...process.env, GIT_OPTIONAL_LOCKS: "0" } });

/** A hash of the checkout's state; null (allow) without git, on any error, a dirty submodule or a nested repository. */
function fingerprint(dir) {
  try {
    const [top, head] = git(dir, "rev-parse", "--show-toplevel", "HEAD").split("\n");
    const parts = [top, head];
    for (const rec of git(top, "status", "--porcelain=v2", "-z", "--no-renames", "--untracked-files=all", "--ignored=matching", "--ignore-submodules=none").split("\0")) {
      if (!rec) continue;
      const type = rec[0];
      let path;
      if (type === "?" || type === "!") path = rec.slice(2);
      else if (type === "1" || type === "u") {
        const field = rec.split(" ");
        if (field[2][0] === "S") return null;
        path = field.slice(type === "1" ? 8 : 10).join(" ");
      } else return null;
      // of the ignored files only .env* counts: build output and dependencies change with every run
      if (type === "!" && (path.endsWith("/") || !basename(path).startsWith(".env"))) continue;
      if (path.endsWith("/")) return null;
      let info = "";
      try {
        const s = (type === "!" ? statSync : lstatSync)(join(top, path));
        info = `${s.size}:${s.mtimeMs}:${s.ctimeMs}`;
      } catch (e) { if (e.code !== "ENOENT") return null; }
      parts.push(rec, info);
    }
    return hash(...parts);
  } catch { return null; }
}

const readJson = (file) => { try { return JSON.parse(readFileSync(file, "utf8")); } catch { return undefined; } };
function writeAtomic(file, text) {
  writeFileSync(`${file}.${process.pid}.tmp`, text, { mode: 0o600 });
  renameSync(`${file}.${process.pid}.tmp`, file);
}
/** When the tree was last touched by an edit or another command: 0 never, Infinity when it cannot be read. */
function touchedAt(state) {
  try { return Number(readFileSync(join(state, "touched"), "utf8")) || Infinity; }
  catch (e) { return e.code === "ENOENT" ? 0 : Infinity; }
}
// Without a state directory no run is pending and no pass is stored, so there is nothing to void.
const touch = (state) => { if (existsSync(state)) writeAtomic(join(state, "touched"), String(Date.now())); };

/** The `[JEV guard]` line of a builder's first prompt (written by workflows/jev-fanout.js). */
function guardLine(input) {
  const { transcript_path: path, agent_id: agent, session_id: session } = input;
  if (typeof path !== "string" || !path.endsWith(".jsonl") || !ID.test(agent)) return;
  const name = `agent-${agent}.jsonl`;
  let file = basename(path) === name ? path : undefined;
  if (!file) {
    const subagents = join(dirname(path), session, "subagents");
    let runs = [];
    try { runs = readdirSync(join(subagents, "workflows")).filter((d) => d.startsWith("wf_")); } catch { /* not a workflow agent */ }
    file = [join(subagents, name), ...runs.map((d) => join(subagents, "workflows", d, name))].find(existsSync);
  }
  if (!file) return;
  // shortcut: the first 2 MB hold the prompt; read further if prompts ever grow past that.
  const buffer = Buffer.alloc(2 * 1024 * 1024);
  const fd = openSync(file, "r");
  let size;
  try { size = readSync(fd, buffer, 0, buffer.length, 0); } finally { closeSync(fd); }
  let found;
  for (const line of buffer.toString("utf8", 0, size).split("\n")) {
    let row;
    try { row = JSON.parse(line); } catch { continue; }
    if (row?.type === "assistant") break;
    const content = row?.type === "user" ? row.message?.content : undefined;
    const text = typeof content === "string" ? content : Array.isArray(content) ? content.map((b) => b?.text ?? "").join("\n") : "";
    // the request may quote such a line; the real one comes last
    found = [...text.matchAll(/^[ \t]*\[JEV guard\] (\{.*\})[ \t]*$/gm)].at(-1)?.[1] ?? found;
  }
  const guard = found && JSON.parse(found);
  return Array.isArray(guard?.suite) ? guard : undefined;
}

const planTurn = (session) => readJson(join(process.env.CLAUDE_CONFIG_DIR || join(homedir(), ".claude"), "jev-router", "plans", `${session}.json`))?.turn;

/** Who is guarded: a jev-builder started with a guard line, and the lead of a turn routed to the workflow. */
function scope(input) {
  if (input.agent_id) {
    if (!/^jev-builder(?:-mcp__.+)?$/.test(input.agent_type ?? "")) return;
    const guard = guardLine(input);
    return guard && { who: `${input.agent_type} ${input.agent_id}`, guard };
  }
  return planTurn(input.session_id)?.await === "workflow" ? { who: "the lead" } : undefined;
}

/** Prints a refusal once per agent, command and fingerprint. false: allow (already refused, or it cannot be stored). */
function refuse(state, key, fp, agent, reason) {
  try { writeFileSync(join(state, `refused-${hash(agent ?? "lead", key, fp)}`), "", { flag: "wx", mode: 0o600 }); }
  catch { return false; }
  process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: `JEV test guard: ${reason} If you really need it, run the same command once more: it is allowed.` } }));
  return true;
}

function main() {
  if (process.env.JEV_DISABLED === "1") return;
  const input = JSON.parse(readFileSync(0, "utf8"));
  const home = boardDir(input.session_id);
  if (!home) return;
  const state = join(home, "guard");
  const after = input.hook_event_name === "PostToolUse";
  if (input.tool_name !== "Bash") {
    if (after && /^(?:Edit|Write|NotebookEdit)$/.test(input.tool_name)) touch(state);
    return;
  }
  const command = input.tool_input?.command;
  if (typeof command !== "string" || typeof input.cwd !== "string") return;
  const plain = parse(command, input.cwd);
  if (readOnly(plain)) return;
  const checks = !!plain && CHECK.test(plain.cmd) && !MUTATES.test(plain.cmd);
  const runId = ID.test(input.tool_use_id ?? "") ? input.tool_use_id : undefined;
  const runFile = runId && join(state, `run-${runId}.json`);

  if (after) {
    const run = runFile && readJson(runFile);
    if (!run) return checks ? undefined : touch(state);
    rmSync(runFile, { force: true });
    const response = input.tool_response;
    // only a finished foreground run that succeeded is a pass
    if (response?.interrupted !== false || response.backgroundTaskId || input.tool_input.run_in_background) return;
    if (!plain || run.key !== hash(plain.dir, plain.cmd) || touchedAt(state) >= run.start || fingerprint(plain.dir) !== run.fp) return;
    writeAtomic(join(state, `pass-${run.key}.json`), JSON.stringify({ start: run.start, at: Date.now(), fp: run.fp, turn: run.turn, who: run.who }));
    return;
  }

  let who;
  try { who = scope(input); } catch { /* unknown scope: still counts as a command below */ }
  const full = who?.guard && !who.guard.runFullSuite && fullRun(command, input.cwd, who.guard.suite);
  if (full) {
    mkdirSync(state, { recursive: true, mode: 0o700 });
    const instead = full.kind === "build" ? "Run a type check instead" : `Run only the tests of what you changed${full.scoped ? ` (${full.scoped})` : ""} or a type check`;
    if (refuse(state, hash(input.cwd, command), fingerprint(full.dir) ?? "-", input.agent_id, `the full test run and the production build belong to the lead, right before a push or merge. ${instead}, and report no check for this command.`)) return;
  }
  if (!plain) return touch(state);
  const key = hash(plain.dir, plain.cmd);
  const passFile = join(state, `pass-${key}.json`);
  // a repository's own check script is known from the builder's guard line or from an earlier pass
  const listed = who?.guard?.suite.find((c) => {
    const p = typeof c?.cmd === "string" ? parse(c.cmd, input.cwd) : null;
    return p && p.dir === plain.dir && p.cmd === plain.cmd;
  });
  if (!checks && !listed && !existsSync(passFile)) return touch(state);
  if (!who) return;
  mkdirSync(state, { recursive: true, mode: 0o700 });
  const fp = fingerprint(plain.dir);

  const turn = planTurn(input.session_id);
  const turnId = turn ? `${turn.transcript}:${turn.since}` : String(input.prompt_id ?? "");
  const pass = readJson(passFile);
  if (fp && pass && pass.fp === fp && pass.turn === turnId && Date.now() - pass.at < PASS_MS && touchedAt(state) < pass.start) {
    const minutes = Math.round((Date.now() - pass.at) / 60000);
    if (refuse(state, key, fp, input.agent_id, `this exact command already passed (run by ${pass.who}, ${minutes} min ago) and nothing has changed since. Count it as passed and do not repeat it.`)) return;
  }
  // it runs again: the old pass is void, so a failure leaves none behind
  rmSync(passFile, { force: true });
  if (fp && runFile) writeAtomic(runFile, JSON.stringify({ key, start: Date.now(), fp, turn: turnId, who: who.who }));
}

// a guard that cannot decide stays out of the way
try { main(); } catch { /* allow */ }
