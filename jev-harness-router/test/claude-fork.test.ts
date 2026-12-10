import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { claimFork } from "../src/claude-fork-claim.ts";
import { claudeForkIntent, latestClaudeUserMessage } from "../src/claude-intent.ts";

afterEach(() => vi.unstubAllEnvs());

it("only claims the same tool invocation once across hook calls", () => {
  const root = mkdtempSync(join(tmpdir(), "jev-fork-"));
  try {
    vi.stubEnv("CLAUDE_CONFIG_DIR", root);
    expect(claimFork("session-a", "tool-1")).toBe(true);
    expect(claimFork("session-a", "tool-1")).toBe(false);
    expect(claimFork("session-a", "tool-2")).toBe(true);
    expect(claimFork("session-b", "tool-1")).toBe(true);
  } finally { rmSync(root, { recursive: true, force: true }); }
});

describe("fork intent", () => {
  const task = "Implement the retry in src/client.ts and add a test. The log said \"no qa\" and 'QA 하지마'.";

  it.each([
    undefined,
    "지금 작업 진행 상황",
    "왜 이렇게 오래 걸려?",
    'What does "no qa" in the log mean?',
    "> QA 하지마\n이 인용은 뭐야?",
    "다른 파일은 건드리지 마",
  ])("does not downgrade an implementation task or skip QA after %j", (latestUser) => {
    expect(claudeForkIntent(task, tmpdir(), latestUser)).toMatchObject({ readOnly: false, statusQuery: false, disableQa: false });
  });

  it.each(["코드는 수정하지 마. 왜 실패해?", "Explain the failure, don't change anything.", "고치지 말고 원인만 알려줘"])(
    "keeps the user's ban on changes: %s", (latestUser) => {
      expect(claudeForkIntent(task, tmpdir(), latestUser).readOnly).toBe(true);
    });

  it("keeps the user's QA opt-out on an implementation task", () => {
    expect(claudeForkIntent(task, tmpdir(), "QA 꺼줘")).toMatchObject({ readOnly: false, disableQa: true });
  });

  it("takes read-only from the task, not from a question in chat", () => {
    expect(claudeForkIntent("Look at the parser. Do not modify any files.", tmpdir(), "파서는 어떻게 동작해?").readOnly).toBe(true);
    expect(claudeForkIntent("Check the parser state", tmpdir(), "지금 작업 진행 상황")).toMatchObject({ readOnly: false, statusQuery: false });
  });

  it("ignores harness-written user rows when finding the latest user message", () => {
    const root = mkdtempSync(join(tmpdir(), "jev-fork-"));
    try {
      const path = join(root, "session.jsonl");
      writeFileSync(path, [
        { type: "user", message: { content: "기능 추가해줘" } },
        { type: "user", isCompactSummary: true, message: { content: "Summary: the user once said no qa" } },
        { type: "user", message: { content: "<task-notification>QA 하지마</task-notification>" } },
      ].map(row => JSON.stringify(row)).join("\n"));
      expect(latestClaudeUserMessage(path, "test")).toBe("기능 추가해줘");
    } finally { rmSync(root, { recursive: true, force: true }); }
  });
});
