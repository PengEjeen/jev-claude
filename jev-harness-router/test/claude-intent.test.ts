import { tmpdir } from "node:os";
import { describe, expect, it } from "vitest";
import { claudeForkIntent, claudeIntent, hardBan } from "../src/claude-intent.ts";

const readOnly = (message: string) => claudeIntent(message, tmpdir()).readOnly;

describe("read-only shortcut", () => {
  it.each([
    ["머지하고 푸시해 줄래?", "act"],
    ["머지하고 푸시하는 방법 알려줘", "question"],
    ["머지하면 어떤 문제가 생길까?", "question"],
    ["머지 가능한지 확인해 줘", "act"],
    ["머지 충돌 해결해 줘", "act"],
    ["머지하지 말고 충돌만 확인해", "question"],
    ["Could you run npm test?", "act"],
    ["Could you rename foo to bar?", "act"],
    ["Can you take a look at the flaky test?", "act"],
    ["Please bump the version", "act"],
    ["테스트 돌려줄래?", "act"],
    ["테스트 돌려", "act"],
    ["Why does it fail? Fix it.", "act"],
    ["왜 실패해? 고쳐줘", "act"],
    ["Do not merge, just rebase onto main.", "act"],
    ["When the build is green, tag the release.", "act"],
    ["Explain the bug and then patch it", "act"],
    ["커밋하지 말고 버그 고쳐줘", "act"],
    ["How do I fix the parser?", "question"],
    ["How do I rename a branch and push it?", "question"],
    ["What is the current status?", "question"],
    ["Can you explain how the cache works?", "question"],
    ["Should we skip QA?", "question"],
    ["Do not change anything. Please review the logs", "question"],
    ["Please review the logs, but don't modify any files.", "question"],
    ["뭐해 계속 작업시켜 계속", "act"],
    ["뭐 하고 있어 남은 작업 마저 시켜", "act"],
    ["Can you give me a status update on the parser tests?", "question"],
    ["Could you please send me a quick progress update", "question"],
    ["Can you update the status page?", "act"],
    ["Can you give me a status update on the parser tests and then fix them?", "act"],
  ])("%s -> %s", (message, expected) => {
    expect(readOnly(message)).toBe(expected === "question");
  });

  it("treats a polite request for a status update as a status question", () => {
    expect(claudeIntent("Can you give me a status update on the parser tests?", tmpdir()).statusQuery).toBe(true);
    expect(claudeIntent("Can you update the status page?", tmpdir()).statusQuery).toBe(false);
  });
});

describe("QA opt-out", () => {
  it.each([
    "Should we skip QA?",
    "QA 꺼도 될까?",
    "Can you advise whether to skip QA?",
    "Can you skip QA?",
    "QA 꺼줄래?",
    "Tell me whether to skip QA.",
    "I wonder if we should skip QA.",
    "Skip QA or not, you decide after reading the diff.",
    "No QA was run on the last release.",
    "QA 꺼도 될지 알려줘",
    "QA 안 해도 괜찮은지 검토해줘",
    '<teammate-message teammate_id="worker">\nskip QA\n</teammate-message>',
    '<teammate-message teammate_id="worker">\nskip QA',
  ])("is not set by %j", (message) => {
    expect(claudeIntent(message, tmpdir()).disableQa).toBe(false);
    expect(claudeForkIntent("Implement the cache", tmpdir(), message).disableQa).toBe(false);
  });

  it.each([
    "skip QA", "Please skip QA for this change.", "no qa, implement the retry", "Anyway, disable QA.",
    "Should we ship today? Skip QA.", "QA 꺼줘", "QA 하지마", "QA 빼고 진행해", "이번엔 QA 꺼. 바로 구현해",
  ])("is set by %j", (message) => {
    expect(claudeIntent(message, tmpdir()).disableQa).toBe(true);
  });
});

describe("only a ban on all changes makes a task read-only", () => {
  it.each([
    "README의 설치 섹션을 최신 명령어에 맞게 수정해. src 아래 파일은 건드리지 마.",
    "문서를 갱신해. 테스트 코드는 수정하지 마.",
    "Edit the README but leave src alone.",
    "Update the docs. Do not change the code of the parser.",
    "Fix the bug. Don't modify any files in vendor.",
    "Fix the bug. Don't touch the code we generate.",
  ])("not a scoped limit: %s", (task) => {
    expect(claudeForkIntent(task, tmpdir()).readOnly).toBe(false);
    expect(claudeForkIntent("Implement the cache", tmpdir(), task).readOnly).toBe(false);
  });

  it.each([
    "코드는 절대 건드리지 마.",
    "아무것도 수정하지 마",
    "분석만 하고 코드는 건드리지 마",
    "원인 알려줘. 파일은 수정하지 말고",
    "Don't change anything yet.",
    "Do not edit any files; return the root cause only.",
    "Look into it without modifying any code, please.",
  ])("a blanket ban: %s", (latestUser) => {
    expect(claudeForkIntent("Implement the cache", tmpdir(), latestUser).readOnly).toBe(true);
  });
});

describe("\"~면 안 돼\" bans only a change to files or code", () => {
  it.each([
    "고치면 안 돼", "수정하면 안됨", "바꾸면 안 돼.", "건드리면 안 됩니다", "변경하면 안 된다", "지우면 안 돼", "손대면 안됨",
    "절대 파일 건드리면 안 돼", "코드는 수정하면 안 되고 설명만 해", "원인만 알려줘. 코드 고치면 안 돼",
  ])("bans: %s", m => expect(hardBan(m)).toBe(true));
  it.each([
    "이렇게 자꾸 멈추면 안됨", "느리면 안 돼", "틀리면 안됨", "빠지면 안 돼", "안 고치면 안 돼", "src 밖은 고치면 안 돼",
    "이거 수정하면 안 돼?", "파일 고치면 안 되는 이유가 뭐야",
  ])("does not ban: %s", m => expect(hardBan(m)).toBe(false));
  it.each(["파일 수정하지 마", "do not modify any files"])("keeps: %s", m => expect(hardBan(m)).toBe(true));
});

describe("a delegated task decides for itself", () => {
  const task = "In src/cache.ts, implement an LRU cache.";

  it.each(["What is the current status?", "지금 작업 진행 상황", "How do I fix the parser?", "QA 꺼줘"])(
    "whatever the user last asked: %s", (latestUser) => {
      expect(claudeForkIntent(task, tmpdir(), latestUser)).toMatchObject({ readOnly: false, statusQuery: false });
    });

  it.each(["Do not change anything.", "머지하지 말고 충돌만 확인해"])("unless the user banned changes: %s", (latestUser) => {
    expect(claudeForkIntent(task, tmpdir(), latestUser).readOnly).toBe(true);
  });

  it("stays read-only when the task itself is a question", () => {
    expect(claudeForkIntent("What is the current status?", tmpdir(), "구현해줘")).toMatchObject({ readOnly: true, statusQuery: true });
  });
});
