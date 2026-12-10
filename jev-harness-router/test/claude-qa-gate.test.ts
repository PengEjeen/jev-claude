import { execFileSync, spawnSync } from "node:child_process";
import { chmodSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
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

function hookContext(prompt: string): string {
  const output = execFileSync(join(root, "node_modules/.bin/tsx"), ["--import", pathToFileURL(offline).href, "bin/claude-hook.ts"], {
    cwd: root,
    input: JSON.stringify({ prompt, cwd: temp, session_id: "test" }),
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "typesafe", TYPESAFE_API_KEY: "test-key", JEV_CODEX_DISABLED: "0" },
    stdio: ["pipe", "pipe", "ignore"],
  }).toString();
  return JSON.parse(output).hookSpecificOutput.additionalContext;
}

describe("prompt hook QA gate", () => {
  it("requires a Codex verdict after code changes", () => {
    const context = hookContext("Implement a retry in the HTTP client");
    expect(context).toContain("QA GATE");
    expect(context).toContain("VERDICT: PASS");
  });

  it("drops Codex verification when the user turns QA off", () => {
    const context = hookContext("no qa, implement a retry in the HTTP client");
    expect(context).toContain("skip QA");
    expect(context).not.toContain("QA GATE");
    expect(context).not.toContain("codex-task.sh' verify");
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
