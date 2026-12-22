import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { claudeIntent } from "../src/claude-intent.ts";

vi.mock("../src/claude-telemetry.ts", () => ({ record: vi.fn() }));

const temp = mkdtempSync(join(tmpdir(), "jev-fallback-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
// No provider key: the router falls back at once, so what is tested is the keyword route.
beforeEach(() => { vi.stubEnv("CLAUDE_CONFIG_DIR", temp); vi.stubEnv("JEV_PROVIDER", "typesafe"); });
afterEach(() => vi.unstubAllEnvs());

const route = (prompt: string) => routeClaudeTask(prompt, temp, "test", "prompt");

describe("fallback tier for Korean prompts", () => {
  it.each([
    ["이 코드 리뷰해줘", "claude-opus-5-6"],
    ["아키텍처 설계 검토", "claude-opus-5-6"],
    ["실패 원인 분석", "claude-opus-5-6"],
    ["파서 버그 수정", "claude-sonnet-5-6"],
    ["테스트 추가", "claude-sonnet-5-6"],
    ["함수 리팩터", "claude-sonnet-5-6"],
  ])("%s", async (prompt, model) => {
    const decision = await route(prompt);
    expect(decision.route.source).toBe("fallback");
    expect(decision.route.model).toBe(model);
  });
});

describe("fallback agent recommendation", () => {
  it.each([
    ["Please review this change", "jev-reviewer", "claude-opus-5-6"],
    ["코드 검토 해줘", "jev-reviewer", "claude-opus-5-6"],
    ["전체 프로세스 검증좀 해봐라 superpower부터 각 에이전트들 까지 코드 돌려보라는게 아냐 너 코드검토 가능하잖아", "jev-reviewer", "claude-opus-5-6"],
    ["research the latest version of vitest and compare libraries", "jev-researcher", "claude-sonnet-5-6"],
    ["선행 사례 조사해줘", "jev-researcher", "claude-sonnet-5-6"],
    ["Fix the failing parser test", "jev-builder", "claude-sonnet-5-6"],
    ["구현하고 리뷰해줘", "jev-architect", "claude-opus-5-6"],
    ["입력 검증 로직 넣어줘", "jev-builder", "claude-sonnet-5-6"],
    ["Change the review page layout", "jev-builder", "claude-sonnet-5-6"],
    ["Update the docs for the retry option", "jev-builder", "claude-sonnet-5-6"],
    ["최신 버전으로 업그레이드해줘", "jev-builder", "claude-sonnet-5-6"],
    // The leading verb is the ask; "fix" and "build" here only name what is reviewed or researched.
    ["Review the parser fix", "jev-reviewer", "claude-opus-5-6"],
    ["Research the latest build tools", "jev-researcher", "claude-sonnet-5-6"],
    ["Fix the parser and update its review notes", "jev-builder", "claude-sonnet-5-6"],
  ])("%s", async (prompt, agent, model) => {
    const decision = await route(prompt);
    expect(decision.route.source).toBe("fallback");
    expect(decision.agent).toBe(agent);
    expect(decision.route.model).toBe(model);
  });

  // A negated or deferred clause asks for nothing; any work clause left keeps an agent that can edit.
  it.each([
    ["Don't fix it yet, just review the diff", "jev-reviewer"],
    ["Implement the parser and review it", "jev-builder"],
    ["Don't add tests, just review the parser", "jev-reviewer"],
    ["Don't review it, just fix the typo", "jev-builder"],
    ["로그인 버그 고쳐줘. 리뷰는 내가 할게", "jev-builder"],
    ["로그인 버그 fix해줘. review는 나중에", "jev-builder"],
    ["의존성 업데이트해줘, 최신 버전으로", "jev-builder"],
    ["Look up the error in the logs and fix it", "jev-builder"],
    ["Research the options and implement the best one", "jev-builder"],
    ["Apply the review comments on PR 12", "jev-builder"],
    ["리뷰 코멘트 반영해줘", "jev-builder"],
    ["fix the bug 그리고 검증까지", "jev-builder"],
    ["Let's fix the review page", "jev-builder"],
    ["Help me fix the review page", "jev-builder"],
    ["I need you to fix the review bot", "jev-builder"],
    ["Now fix the review page", "jev-builder"],
    ["Would you fix the review endpoint", "jev-builder"],
    ["We should add a code review step to CI", "jev-builder"],
    ["코드리뷰 결과 적용해줘", "jev-builder"],
    ["리뷰 피드백 처리해줘", "jev-builder"],
    ["리뷰 코멘트 대응해줘", "jev-builder"],
    ["검증 로직 손봐줘", "jev-builder"],
    ["Address the review comments on PR 12", "jev-builder"],
    ["Resolve the review feedback", "jev-builder"],
    ["Incorporate the review suggestions", "jev-builder"],
    ["최신 버전으로 올려줘", "jev-builder"],
    ["의존성 최신으로 올려줘", "jev-builder"],
  ])("clauses: %s", async (prompt, agent) => {
    const decision = await route(prompt);
    expect(decision.route.source).toBe("fallback");
    expect(decision.agent).toBe(agent);
  });

  it("recommends jev-architect for a review that must not change anything", async () => {
    const decision = await route("Review this change. Do not change any files.");
    expect(decision.agent).toBe("jev-architect");
  });

  it.each([
    "Review the parser fix. Do not edit any files.",
    "파서 수정 내용 리뷰해줘. 코드는 수정하지 마",
    "구현하고 리뷰해줘. 수정하지 마",
  ])("recommends jev-architect for a banned review of a fix: %s", async (prompt) => {
    const decision = await route(prompt);
    expect(decision.agent).toBe("jev-architect");
    expect(decision.readOnly).toBe(true);
  });
});

describe("a question under fallback is read-only", () => {
  it.each([
    "반갑다 너 이제 ponytail 제대로 쓰냐",
    "What does the retry option do?",
    "캐시는 어떻게 동작해?",
  ])("%s", async (prompt) => {
    const decision = await route(prompt);
    expect(decision.route.source).toBe("fallback");
    expect(decision.readOnly).toBe(true);
  });

  it.each([
    "고쳐줄래?",
    "Can you fix the parser?",
    "이 버그 고칠 수 있어?",
    "해봐라",
    "전체 프로세스 검증좀 해봐라",
    "로그인에 재시도 추가하는 건 어때?",
  ])("%s is still work", async (prompt) => {
    expect(claudeIntent(prompt, temp).readOnly).toBe(false);
    expect((await route(prompt)).readOnly).toBe(false);
  });
});
