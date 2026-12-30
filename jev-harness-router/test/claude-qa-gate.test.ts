import { execFileSync, spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, describe, expect, it } from "vitest";
import { claudeIntent } from "../src/claude-intent.ts";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-qa-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

describe("action requests are never treated as read-only questions", () => {
  it.each([
    "메인에 머지하고 푸시해 줄래?",
    "이 버그 고칠 수 있어?",
    "로그인 기능 추가해줘. 어떻게 할지는 알아서 해",
    "왜 실패하는지 찾아서 고치고 커밋해",
    "README 업데이트해 줄 수 있어?",
    "설정 파일 삭제해줘, 뭐야 이게",
    "캐시 만료 처리 만들어 줄래?",
    "Can you add a retry to the client?",
    "How about you refactor this module?",
  ])("%s", (message) => {
    expect(claudeIntent(message, temp).readOnly).toBe(false);
  });

  it.each([
    "이 파일의 목적이 뭐야?",
    "캐시는 어떻게 동작해?",
    "왜 이렇게 만들어졌어?",
    "머지랑 리베이스 차이 알려줘",
    "What does the retry option do?",
  ])("keeps a plain question read-only: %s", (message) => {
    expect(claudeIntent(message, temp).readOnly).toBe(true);
  });
});

// An unreachable router, so the hook takes its fallback path without leaving the machine.
const offline = join(temp, "offline.mjs");
writeFileSync(offline, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');

function hookContext(prompt: string, cwd = temp, env: Record<string, string> = {}): string {
  const output = execFileSync(join(root, "node_modules/.bin/tsx"), ["--import", pathToFileURL(offline).href, "bin/claude-hook.ts"], {
    cwd: root,
    input: JSON.stringify({ prompt, cwd, session_id: "test" }),
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "typesafe", TYPESAFE_API_KEY: "test-key", JEV_CODEX_DISABLED: "0", ...env },
    stdio: ["pipe", "pipe", "ignore"],
  }).toString();
  return JSON.parse(output).hookSpecificOutput.additionalContext;
}

describe("prompt hook QA gate", () => {
  it("with the classifier off, tells the lead to route itself", () => {
    const context = hookContext("Implement a retry in the HTTP client", temp, { JEV_PROVIDER: "none" });
    expect(context).toContain("Classifier off");
    expect(context).toContain("SELF-ROUTING by task");
    expect(context).not.toContain("fell back");
    expect(context).not.toContain("unavailable on every configured provider");
    expect(context).not.toContain("did not complete selection");
  });

  it("requires a Codex verdict after code changes", () => {
    const context = hookContext("Implement a retry in the HTTP client");
    expect(context).toContain("QA GATE");
    expect(context).toContain("VERDICT: PASS");
  });

  it("asks for one unit of change per verify, with checks covering only the changed files", () => {
    const gate = hookContext("Implement a retry in the HTTP client").split("\n").find(line => line.startsWith("QA GATE")) ?? "";
    expect(gate).toMatch(/one unit of change at a time/i);
    expect(gate).toContain("--unit");
    expect(gate).toMatch(/only checks covering the changed files/i);
    expect(gate).toMatch(/full suite and build once, right before a push or merge/i);
    expect(gate.length).toBeLessThan(500);
  });

  it("drops Codex verification when the user turns QA off", () => {
    const context = hookContext("no qa, implement a retry in the HTTP client");
    expect(context).toContain("skip QA");
    expect(context).not.toContain("QA GATE");
    expect(context).not.toContain("codex-task.sh' verify");
  });

  it("points a writable turn at the reviewer and the researcher", () => {
    const context = hookContext("로그인 기능 추가해줘");
    expect(context).toContain("jev-reviewer only when independent review is needed");
    expect(context).toContain(", before the QA gate;");
    expect(context).toContain("research before planning jev-researcher");
    expect(context).toContain("QA GATE");
  });

  it("lists the researcher and the reviewer when the router is unavailable", () => {
    const context = hookContext("로그인 기능 추가해줘");
    expect(context).toContain("research before planning jev-researcher");
    expect(context).toContain("review jev-reviewer");
  });

  it("asks for a report on the change when QA is disabled by the environment", () => {
    const context = hookContext("로그인 기능 추가해줘", temp, { JEV_CODEX_DISABLED: "1" });
    expect(context).toContain("jev-reviewer only when independent review is needed");
    expect(context).not.toContain(", before the QA gate;");
    expect(context).not.toContain("QA GATE");
  });

  it("keeps the reviewer line without naming a QA gate when QA is turned off", () => {
    const context = hookContext("QA 꺼줘. 로그인 기능 추가해줘");
    expect(context).toContain("jev-reviewer only when independent review is needed");
    expect(context).not.toContain("before the QA gate");
    expect(context).not.toContain("QA GATE");
  });

  it("adds no reviewer line to a read-only question", () => {
    const context = hookContext("Do not modify any files. 이 파일의 목적이 뭐야?");
    expect(context).toContain("This turn is read-only");
    expect(context).not.toContain("jev-reviewer");
  });

  it("gives a Django review turn no extra reviewer line", () => {
    const dir = mkdtempSync(join(temp, "django-"));
    writeFileSync(join(dir, "manage.py"), "");
    expect(hookContext("이 뷰 리뷰해줘", dir)).not.toContain("jev-reviewer only when independent review is needed");
  });
});

describe("Codex QA fail streak", () => {
  const dir = join(temp, "streak-project");
  mkdirSync(dir, { recursive: true });
  mkdirSync(join(temp, "jev-router"), { recursive: true });
  const row = JSON.stringify({ event: "qa_verdict", checkout: realpathSync(dir), verdict: "FAIL", timestamp: new Date().toISOString() });
  writeFileSync(join(temp, "jev-router", "events.jsonl"), (row + "\n").repeat(3));

  it("is reported while Codex QA is in use", () => {
    expect(hookContext("로그인 기능 추가해줘", dir)).toContain("has failed 3 times in a row");
  });

  it.each([
    ["JEV_CODEX_DISABLED=1", "로그인 기능 추가해줘", { JEV_CODEX_DISABLED: "1" }],
    ["a skip-QA instruction", "QA 꺼줘. 로그인 기능 추가해줘", {}],
  ])("is ignored with %s", (_name, prompt, env) => {
    const context = hookContext(prompt, dir, env);
    expect(context).not.toContain("times in a row");
    expect(context).not.toContain("Codex QA");
  });
});

describe("codex-task.sh verdict", () => {
  function run(reply: string, mode = "verify", extra: Record<string, string> = {}) {
    const fake = join(temp, "codex");
    writeFileSync(fake, `#!/usr/bin/env bash
cat >/dev/null
sleep "\${FAKE_SLEEP:-0}"
while [[ $# -gt 0 ]]; do
  if [[ $1 == --output-last-message ]]; then printf '%s\\n' "$FAKE_REPLY" > "$2"; fi
  shift
done
`);
    chmodSync(fake, 0o755);
    return spawnSync("bash", [join(root, "bin/codex-task.sh"), mode], {
      input: "check the diff",
      env: { ...process.env, ...extra, CLAUDE_CONFIG_DIR: temp, JEV_CODEX_DISABLED: "0", FAKE_REPLY: reply, PATH: temp + delimiter + process.env.PATH },
    }).status;
  }

  it.each([
    ["Looks good.\nVERDICT: PASS", 0],
    ["Bug at a.ts:1\nVERDICT: FAIL", 3],
    ["I could not decide.", 4],
    ["VERDICT: PASS\nbut then more findings", 4],
  ])("exits by the last line of %j", (reply, status) => {
    expect(run(reply)).toBe(status);
  });

  it("does not require a verdict in fix mode", () => {
    expect(run("Fixed.", "fix")).toBe(0);
  });

  it("gives up after the configured timeout", () => {
    expect(run("VERDICT: PASS", "verify", { FAKE_SLEEP: "5", JEV_CODEX_TIMEOUT: "1" })).toBe(124);
  });
});

describe("prompt hook policy text", () => {
  it("tells the lead to split work and run several workers of one type", () => {
    const context = hookContext("Implement a retry in the HTTP client");
    expect(context).toContain("Probe first");
    expect(context).toContain("Parallel: 2+ independent, sizeable pieces with disjoint files");
    expect(context).toContain("one jev-builder each");
    expect(context).toContain("Workers must not share files");
    expect(context).not.toContain("must be delegated in parallel");
  });

  it("lets a read-only turn fan out several agents of one type", () => {
    const context = hookContext("캐시는 어떻게 동작해?");
    expect(context).toContain("read-only");
    expect(context).toContain("Strategy: direct");
  });

  it("keeps a question short: no QA gate, no self-routing", () => {
    const context = hookContext("반갑다 너 이제 ponytail 제대로 쓰냐");
    expect(context).toContain("read-only");
    expect(context).not.toContain("QA GATE");
    expect(context).not.toContain("SELF-ROUTING");
    expect(context).not.toContain("Use jev-builder");
  });

  it("lists the agents once, points at no ecc, and names the heredoc delimiter", () => {
    const context = hookContext("Implement a retry in the HTTP client");
    expect(context.match(/jev-explorer/g)).toHaveLength(1);
    expect(context).not.toMatch(/ecc/i);
    expect(context).not.toContain("candidates above");
    expect(context).toContain("JEV_TASK_EOF");
  });
});
