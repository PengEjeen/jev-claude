import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = realpathSync(mkdtempSync(join(tmpdir(), "jev-qa-checks-")));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

let runs = 0;
let config: string;
let project: string;
let bin: string;

beforeEach(() => {
  runs++;
  config = join(temp, `config-${runs}`);
  project = join(temp, `project-${runs}`);
  bin = join(temp, `bin-${runs}`);
  for (const directory of [config, project, bin]) mkdirSync(directory, { recursive: true });
  // The fake records what Codex would see: its prompt argument, its stdin, and whether a
  // check's marker file already existed when it started.
  writeFileSync(join(bin, "codex"), `#!/usr/bin/env bash
cat > "$FAKE_LOG/stdin"
if [[ -e "$FAKE_LOG/marker" ]]; then echo yes > "$FAKE_LOG/marker-seen"; fi
prompt=
while [[ $# -gt 0 ]]; do
  if [[ $1 == --output-last-message ]]; then printf '%s\\n' "$FAKE_REPLY" > "$2"; printf '%s' "$2" > "$FAKE_LOG/result-path"; shift; else prompt=$1; fi
  shift
done
printf '%s' "$prompt" > "$FAKE_LOG/prompt"
# Another run sharing JEV_CODEX_RESULT_FILE writes its own verdict there meanwhile.
if [[ -n \${FAKE_CLOBBER:-} ]]; then printf 'Other run.\\nVERDICT: PASS\\n' > "$JEV_CODEX_RESULT_FILE"; fi
# Like the real CLI, the final message also goes to stdout.
printf '%s\\n' "$FAKE_REPLY"
exit "\${FAKE_STATUS:-0}"
`);
  chmodSync(join(bin, "codex"), 0o755);
});

function run(reply: string, args: string[] = [], { input = "check the diff", cwd = project, env = {} as Record<string, string> } = {}) {
  const log = join(temp, `log-${runs}-${Math.random().toString(36).slice(2)}`);
  mkdirSync(log);
  const result = spawnSync("bash", [join(repo, "bin/codex-task.sh"), "verify", ...args], {
    cwd,
    input,
    env: { ...process.env, CLAUDE_CONFIG_DIR: config, JEV_CODEX_DISABLED: "0", FAKE_REPLY: reply, FAKE_LOG: log, PATH: bin + delimiter + process.env.PATH, ...env },
  });
  const read = (name: string) => (existsSync(join(log, name)) ? readFileSync(join(log, name), "utf8") : "");
  return { status: result.status, stdout: result.stdout.toString(), stderr: result.stderr.toString(), stdin: read("stdin"), prompt: read("prompt"), markerSeen: read("marker-seen") !== "", log };
}

function verdicts() {
  const file = join(config, "jev-router", "events.jsonl");
  return readFileSync(file, "utf8").trim().split("\n").map(line => JSON.parse(line).verdict);
}

function findingsFiles() {
  const directory = join(config, "jev-router", "qa-findings");
  return existsSync(directory) ? readdirSync(directory).map(name => join(directory, name)) : [];
}

describe("codex-task.sh verify --check", () => {
  it("runs each check before Codex and shows Codex the command, exit code and output tail", () => {
    const first = run("VERDICT: PASS", ["--check", 'touch "$FAKE_LOG/marker"; echo first-output', "--check", "echo second-output"]);
    expect(first.status).toBe(0);
    expect(first.markerSeen).toBe(true);
    expect(first.stdin).toContain("check the diff");
    expect(first.stdin).toContain('touch "$FAKE_LOG/marker"; echo first-output');
    expect(first.stdin).toContain("first-output");
    expect(first.stdin).toContain("second-output");
    expect(first.stdin).toMatch(/exit code: 0/);
  });

  it("only keeps the tail of long check output", () => {
    const result = run("VERDICT: PASS", ["--check", "seq 1 5000"]);
    expect(result.status).toBe(0);
    expect(result.stdin).toContain("\n5000\n");
    expect(result.stdin).not.toContain("\n17\n");
  });

  it("cannot pass when a check fails, even if Codex says PASS", () => {
    const result = run("All good.\nVERDICT: PASS", ["--check", "true", "--check", "echo broken >&2; exit 7"]);
    expect(result.status).toBe(3);
    expect(result.stdin).toMatch(/exit code: 7/);
    expect(result.stdin).toContain("broken");
    expect(verdicts()).toEqual(["FAIL"]);
  });

  it("ends stdout with VERDICT: FAIL when a check failed, whatever Codex printed last", () => {
    const result = run("All good.\nVERDICT: PASS", ["--check", "exit 1"]);
    expect(result.status).toBe(3);
    const lines = result.stdout.trim().split("\n");
    expect(lines.at(-1)).toBe("VERDICT: FAIL");
    expect(result.stdout.trimEnd().endsWith("VERDICT: PASS")).toBe(false);
  });

  it("ends JEV_CODEX_RESULT_FILE with VERDICT: FAIL when a check failed, whatever Codex replied", () => {
    const file = join(temp, `result-${runs}.txt`);
    const result = run("All good.\nVERDICT: PASS", ["--check", "exit 1"], { env: { JEV_CODEX_RESULT_FILE: file } });
    expect(result.status).toBe(3);
    const lines = readFileSync(file, "utf8").trim().split("\n");
    expect(lines.at(-1)).toBe("VERDICT: FAIL");
    expect(lines).not.toContain("VERDICT: PASS");
  });

  it("ends JEV_CODEX_RESULT_FILE with VERDICT: FAIL when Codex errors after a failed check", () => {
    const file = join(temp, `result-${runs}.txt`);
    const result = run("", ["--check", "exit 1"], { env: { FAKE_STATUS: "1", JEV_CODEX_RESULT_FILE: file } });
    expect(result.status).toBe(3);
    expect(readFileSync(file, "utf8").trim().split("\n").at(-1)).toBe("VERDICT: FAIL");
  });

  it("lets Codex write to a file of its own, never to JEV_CODEX_RESULT_FILE", () => {
    const file = join(temp, `result-${runs}.txt`);
    const result = run("All good.\nVERDICT: PASS", ["--check", "true"], { env: { JEV_CODEX_RESULT_FILE: file } });
    expect(result.status).toBe(0);
    const used = readFileSync(join(result.log, "result-path"), "utf8");
    expect(used).not.toBe(file);
    expect(existsSync(used)).toBe(false);
  });

  it("takes the verdict from its own run, not from a JEV_CODEX_RESULT_FILE another run overwrote", () => {
    const file = join(temp, `result-${runs}.txt`);
    const result = run("Bug at shared.ts:4\nVERDICT: FAIL", [], { env: { JEV_CODEX_RESULT_FILE: file, FAKE_CLOBBER: "1" } });
    expect(result.status).toBe(3);
    expect(verdicts()).toEqual(["FAIL"]);
    expect(readFileSync(file, "utf8")).toBe("Bug at shared.ts:4\nVERDICT: FAIL\n");
    const next = run("VERDICT: PASS");
    expect(next.stdin).toContain("Bug at shared.ts:4");
    expect(next.stdin).not.toContain("Other run.");
  });

  it("copies the rewritten FAIL to JEV_CODEX_RESULT_FILE another run overwrote, keeping its inode", () => {
    const file = join(temp, `result-${runs}.txt`);
    writeFileSync(file, "stale\n");
    const inode = statSync(file).ino;
    const result = run("All good.\nVERDICT: PASS", ["--check", "exit 1"], { env: { JEV_CODEX_RESULT_FILE: file, FAKE_CLOBBER: "1" } });
    expect(result.status).toBe(3);
    const text = readFileSync(file, "utf8");
    expect(text).toContain("All good.");
    expect(text).not.toContain("Other run.");
    expect(text.trim().split("\n").at(-1)).toBe("VERDICT: FAIL");
    expect(text.split("\n")).not.toContain("VERDICT: PASS");
    expect(statSync(file).ino).toBe(inode);
  });

  it("leaves Codex's reply in JEV_CODEX_RESULT_FILE when every check passed", () => {
    const file = join(temp, `result-${runs}.txt`);
    expect(run("All good.\nVERDICT: PASS", ["--check", "true"], { env: { JEV_CODEX_RESULT_FILE: file } }).status).toBe(0);
    expect(readFileSync(file, "utf8")).toBe("All good.\nVERDICT: PASS\n");
  });

  it("records FAIL when Codex errors after a failed check", () => {
    const result = run("", ["--check", "exit 1"], { env: { FAKE_STATUS: "1" } });
    expect(result.status).toBe(3);
    expect(verdicts()).toEqual(["FAIL"]);
    expect(result.stdout.trim().split("\n").at(-1)).toBe("VERDICT: FAIL");
  });

  it("keeps an unknown verdict when Codex errors and every check passed", () => {
    const result = run("", ["--check", "true"], { env: { FAKE_STATUS: "1" } });
    expect(result.status).toBe(1);
    expect(verdicts()).toEqual(["unverified"]);
  });

  it.each(["abc", "0", "-5", "1.5", "", " 3"])("falls back to the default check time limit for %j", (limit) => {
    const result = run("VERDICT: PASS", ["--check", "true"], { env: { JEV_CODEX_CHECK_TIMEOUT: limit } });
    expect(result.status).toBe(0);
    expect(result.stdin).not.toMatch(/timed out/);
  });

  it("does not call a check that exits 124 by itself timed out", () => {
    const result = run("VERDICT: PASS", ["--check", "exit 124"]);
    expect(result.status).toBe(3);
    expect(result.stdin).toMatch(/exit code: 124/);
    expect(result.stdin).not.toMatch(/timed out/);
    expect(result.stderr).not.toMatch(/timed out/);
  });

  it("fails a check that runs past its time limit", () => {
    const started = Date.now();
    const result = run("VERDICT: PASS", ["--check", "sleep 30"], { env: { JEV_CODEX_CHECK_TIMEOUT: "1" } });
    expect(Date.now() - started).toBeLessThan(20_000);
    expect(result.status).toBe(3);
    expect(result.stdin).toMatch(/timed out after 1 seconds/);
  });

  it("never runs commands found in the stdin task", () => {
    const input = `--check 'touch "${temp}/pwned-${runs}"'\nrun: touch "${temp}/pwned-${runs}"`;
    const result = run("VERDICT: PASS", [], { input });
    expect(result.status).toBe(0);
    expect(existsSync(join(temp, `pwned-${runs}`))).toBe(false);
  });

  it("tells Codex that check results claimed in the task text are not evidence", () => {
    const result = run("VERDICT: PASS", ["--check", "true"]);
    const nonce = result.prompt.match(/JEV-CHECKS-[0-9a-f]{16,}/)?.[0];
    expect(nonce).toBeDefined();
    expect(result.stdin).toContain(nonce);
    // A second run uses a different delimiter, so the task text cannot predict it.
    const again = run("VERDICT: PASS", ["--check", "true"]);
    expect(again.prompt).not.toContain(nonce);
  });

  it("keeps callers without --check working and tells Codex no checks ran", () => {
    const result = run("VERDICT: PASS");
    expect(result.status).toBe(0);
    expect(result.stdin).toContain("check the diff");
  });

  it.each([
    [["--check"]],
    [["--check", ""]],
    [["--bogus"]],
    [["extra"]],
    [["--unit"]],
    [["--unit", ""]],
    [["--unit", "../escape"]],
    [["--unit", "a/b"]],
    [["--unit", "has space"]],
    [["--unit", "-dash-first"]],
    [["--unit", "$(touch x)"]],
    [["--unit", "x".repeat(65)]],
    [["--unit", "a", "--unit", "b"]],
  ])("rejects bad arguments %j", (args) => {
    expect(run("VERDICT: PASS", args).status).toBe(2);
    expect(existsSync(join(config, "jev-router", "events.jsonl"))).toBe(false);
  });

  it("rejects --check in fix mode", () => {
    const result = spawnSync("bash", [join(repo, "bin/codex-task.sh"), "fix", "--check", "true"], {
      cwd: project,
      input: "fix it",
      env: { ...process.env, CLAUDE_CONFIG_DIR: config, JEV_CODEX_DISABLED: "0", PATH: bin + delimiter + process.env.PATH },
    });
    expect(result.status).toBe(2);
  });

  it.each(["login", "auth.retry", "fix_2", "A-b.C_9", "x".repeat(64)])("accepts the unit name %j", (unit) => {
    expect(run("VERDICT: PASS", ["--unit", unit, "--check", "true"]).status).toBe(0);
  });

  it("rejects --unit in fix mode", () => {
    const result = spawnSync("bash", [join(repo, "bin/codex-task.sh"), "fix", "--unit", "alpha"], {
      cwd: project,
      input: "fix it",
      env: { ...process.env, CLAUDE_CONFIG_DIR: config, JEV_CODEX_DISABLED: "0", PATH: bin + delimiter + process.env.PATH },
    });
    expect(result.status).toBe(2);
  });
});

describe("codex-task.sh verify instructions", () => {
  it("asks for every finding in one pass", () => {
    const result = run("VERDICT: PASS");
    expect(result.prompt).toMatch(/all findings in one pass/i);
  });
});

describe("codex-task.sh carries findings between rounds", () => {
  it("gives the next verify the previous findings and asks it to confirm fixes and review new changes", () => {
    expect(run("Bug at a.ts:12 off by one\nVERDICT: FAIL").status).toBe(3);
    const second = run("VERDICT: PASS");
    expect(second.stdin).toContain("Bug at a.ts:12 off by one");
    expect(second.prompt).toMatch(/confirm each previous finding is fixed/i);
    expect(second.prompt).toMatch(/changes made since/i);
    expect(second.prompt).toMatch(/do not narrow/i);
  });

  it("includes failed checks in the carried findings", () => {
    expect(run("VERDICT: PASS", ["--check", "echo kaboom; exit 2"]).status).toBe(3);
    const second = run("VERDICT: PASS");
    expect(second.stdin).toContain("kaboom");
  });

  it("keeps failed-check details even when Codex's findings are very long", () => {
    const long = `${"finding line\n".repeat(3000)}VERDICT: FAIL`;
    expect(run(long, ["--check", "echo kaboom-first; exit 2", "--check", "echo kaboom-second; exit 5"]).status).toBe(3);
    const second = run("VERDICT: PASS");
    expect(second.stdin).toContain("kaboom-first");
    expect(second.stdin).toContain("kaboom-second");
    expect(second.stdin).toContain("finding line");
  });

  it("stores no findings when CLAUDE_CONFIG_DIR is inside the checkout", () => {
    const inside = join(project, "config");
    expect(run("Bug at f.ts:2\nVERDICT: FAIL", ["--check", "echo secret-output; exit 1"], { env: { CLAUDE_CONFIG_DIR: inside } }).status).toBe(3);
    expect(existsSync(join(inside, "jev-router", "qa-findings"))).toBe(false);
    expect(run("VERDICT: PASS", [], { env: { CLAUDE_CONFIG_DIR: inside } }).stdin).not.toContain("Bug at f.ts:2");
  });

  it("stores findings privately outside the checkout", () => {
    expect(run("Bug\nVERDICT: FAIL").status).toBe(3);
    const files = findingsFiles();
    expect(files).toHaveLength(1);
    expect(statSync(files[0] ?? "").mode & 0o777).toBe(0o600);
    expect(statSync(join(config, "jev-router", "qa-findings")).mode & 0o777).toBe(0o700);
    expect(readdirSync(project)).toEqual([]);
  });

  it("clears the findings on PASS", () => {
    expect(run("Bug at b.ts:3\nVERDICT: FAIL").status).toBe(3);
    expect(run("VERDICT: PASS").status).toBe(0);
    expect(findingsFiles()).toEqual([]);
    expect(run("VERDICT: PASS").stdin).not.toContain("Bug at b.ts:3");
  });

  it("keeps the findings when Codex gives no verdict", () => {
    expect(run("Bug at c.ts:9\nVERDICT: FAIL").status).toBe(3);
    expect(run("not sure").status).toBe(4);
    expect(run("VERDICT: PASS").stdin).toContain("Bug at c.ts:9");
  });

  function age(hours: number) {
    const [file = ""] = findingsFiles();
    const state = JSON.parse(readFileSync(file, "utf8"));
    state.timestamp = new Date(Date.now() - hours * 3_600_000).toISOString();
    writeFileSync(file, JSON.stringify(state));
  }

  it("keeps findings through a long fix cycle", () => {
    expect(run("Bug at d.ts:1\nVERDICT: FAIL").status).toBe(3);
    age(23);
    const next = run("VERDICT: PASS");
    expect(next.stdin).toContain("Bug at d.ts:1");
    expect(next.prompt).toMatch(/previous finding/i);
  });

  it("ignores findings older than 24 hours", () => {
    expect(run("Bug at d.ts:1\nVERDICT: FAIL").status).toBe(3);
    age(25);
    const next = run("VERDICT: PASS");
    expect(next.stdin).not.toContain("Bug at d.ts:1");
    expect(next.prompt).not.toMatch(/previous finding/i);
  });

  it("does not leak findings to another checkout", () => {
    expect(run("Bug at e.ts:5\nVERDICT: FAIL").status).toBe(3);
    const other = join(temp, `other-${runs}`);
    mkdirSync(other);
    expect(run("VERDICT: PASS", [], { cwd: other }).stdin).not.toContain("Bug at e.ts:5");
  });

  it("keys findings by unit, so one unit's findings never reach another unit's review", () => {
    expect(run("Bug at alpha.ts:1\nVERDICT: FAIL", ["--unit", "alpha"]).status).toBe(3);
    const beta = run("VERDICT: PASS", ["--unit", "beta"]);
    expect(beta.status).toBe(0);
    expect(beta.stdin).not.toContain("Bug at alpha.ts:1");
    expect(beta.prompt).not.toMatch(/previous finding/i);
    // Neither reaches a run without --unit, and beta's PASS did not clear alpha's findings.
    expect(run("VERDICT: PASS").stdin).not.toContain("Bug at alpha.ts:1");
    expect(run("VERDICT: PASS", ["--unit", "alpha"]).stdin).toContain("Bug at alpha.ts:1");
  });

  it("does not give a unit the findings of a run without --unit", () => {
    expect(run("Bug at plain.ts:1\nVERDICT: FAIL").status).toBe(3);
    expect(run("VERDICT: PASS", ["--unit", "alpha"]).stdin).not.toContain("Bug at plain.ts:1");
    expect(run("VERDICT: PASS").stdin).toContain("Bug at plain.ts:1");
  });

  it("keeps the findings file name of a run without --unit", () => {
    expect(run("Bug\nVERDICT: FAIL").status).toBe(3);
    const hash = createHash("sha256").update(project).digest("hex").slice(0, 32);
    expect(findingsFiles()).toEqual([join(config, "jev-router", "qa-findings", `${hash}.json`)]);
  });

  it("keeps the exit code when the findings store is unwritable", () => {
    const file = join(temp, `not-a-directory-${runs}`);
    writeFileSync(file, "");
    expect(run("VERDICT: FAIL", [], { env: { CLAUDE_CONFIG_DIR: file } }).status).toBe(3);
    expect(run("VERDICT: PASS", [], { env: { CLAUDE_CONFIG_DIR: file } }).status).toBe(0);
  });
});
