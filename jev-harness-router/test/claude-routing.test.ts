import { afterEach, describe, expect, it, vi } from "vitest";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { record } from "../src/claude-telemetry.ts";

vi.mock("../src/claude-telemetry.ts", () => ({ record: vi.fn() }));

function stubInference(selectedTools: readonly string[]) {
  vi.stubEnv("JEV_PROVIDER", "inference");
  vi.stubEnv("INFERENCE_API_KEY", "test-key");
  vi.stubEnv("JEV_CODEX_DISABLED", "0");
  const infer = vi.fn(async (_url: string, request: RequestInit) => {
    const { input } = JSON.parse(String(request.body)) as {
      input: {
        choices: { id: string; options: { name: string }[] }[];
        scores: { id: string }[];
        nouls: { id: string }[];
      };
    };
    return Response.json({ data: { status: 10, output: {
      choices: Object.fromEntries(input.choices.map(({ id, options }) => {
        const choice = options[0]!.name;
        return [id, { choice, confidence: 1, probabilities: { [choice]: 1 } }];
      })),
      scores: Object.fromEntries(input.scores.map(({ id }) => [
        id, { score: 1, confidence: 1, probabilities: { 1: 1 } },
      ])),
      nouls: Object.fromEntries(input.nouls.map(({ id }) => [
        id, { noul: selectedTools.includes(id) ? 0.99 : 0 },
      ])),
    } } });
  });
  vi.stubGlobal("fetch", infer);
  return infer;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("Claude Code runner selection", () => {
  it.each([
    "아니 tool 분배랑 아까 문제점들 고쳐졌냐고",
    "언제까지 할거래",
    "지금 작업 진행 상황",
    "아직 잘 돌아가고 있어",
  ])("routes operational status questions without inference: %s", async (message) => {
    const infer = stubInference(["tool::WebSearch", "tool::CodexVerify"]);
    const decision = await routeClaudeTask(message, process.cwd(), "test", "prompt");
    expect(decision.statusQuery).toBe(true);
    expect(decision.agent).toBe("jev-haiku");
    expect(decision.route.model).toBe("claude-haiku-5-5");
    expect(decision.route.effort).toBe("medium");
    expect(decision.codexMode).toBeNull();
    expect(infer).not.toHaveBeenCalled();
  });

  it("keeps an explicit repair request on the normal route even when it mentions status", async () => {
    const infer = stubInference([]);
    const decision = await routeClaudeTask("지금 작업 상태 확인하고 파서 버그 고쳐줘", process.cwd(), "test", "prompt");
    expect(decision.statusQuery).toBe(false);
    expect(decision.readOnly).toBe(false);
    expect(infer).toHaveBeenCalled();
  });
  it("keeps a plain question on Haiku without an inference call or external tools", async () => {
    const infer = stubInference(["tool::WebSearch", "tool::CodexVerify"]);
    const decision = await routeClaudeTask("질문입니다. 이 파일의 목적이 뭐야?", process.cwd(), "test", "prompt");
    expect(decision.agent).toBe("jev-haiku");
    expect(decision.route.effort).toBe("medium");
    expect(decision.route.source).toBe("shortcut");
    expect(decision.route.tools).not.toContain("WebSearch");
    expect(decision.codexMode).toBeNull();
    expect(infer).not.toHaveBeenCalled();
  });

  it("does not advertise tools unavailable to the selected agent", async () => {
    stubInference(["tool::Edit", "tool::TodoWrite", "tool::WebSearch"]);
    const decision = await routeClaudeTask("Read the parser code", process.cwd(), "test", "fork");
    expect(decision.agent).toBe("jev-haiku");
    expect(decision.route.tools).not.toContain("Edit");
    expect(decision.route.tools).not.toContain("TodoWrite");
  });
  it.each([
    [["tool::CodexVerify"], "verify"],
    [["tool::CodexFix"], "fix"],
    [["tool::CodexVerify", "tool::CodexFix"], "verify"],
    [[], null],
  ] as const)("maps %j to %s without exposing internal tool names", async (tools, mode) => {
    stubInference(tools);
    const decision = await routeClaudeTask("Check the regression in the parser", process.cwd(), "test", "prompt");

    expect(decision.route.source).toBe("jev");
    expect(decision.codexMode).toBe(mode);
    expect(decision.route.tools).not.toContain("CodexVerify");
    expect(decision.route.tools).not.toContain("CodexFix");
  });

  it.each(["fork", "disabled"])("keeps the %s path on Claude", async (path) => {
    const infer = stubInference(["tool::CodexFix"]);
    if (path === "disabled") vi.stubEnv("JEV_CODEX_DISABLED", "1");

    const decision = await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", path === "fork" ? "fork" : "prompt");

    expect(decision.route.source).toBe("jev");
    expect(decision.codexMode).toBeNull();
    expect(infer.mock.calls[0]?.[1].body).not.toContain("tool::Codex");
  });

  it("keeps routing failures on Claude", async () => {
    stubInference([]).mockRejectedValueOnce(new Error("backend unavailable"));

    const decision = await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "prompt");

    expect(decision.route.source).toBe("fallback");
    expect(decision.codexMode).toBeNull();
  });

  it("records the failure class on fallback routes and null otherwise", async () => {
    vi.mocked(record).mockClear();
    stubInference([]).mockRejectedValueOnce(new Error("HTTP 402: insufficient balance"));
    const failed = await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "prompt");
    expect(failed.route.failure).toBe("network");
    expect(vi.mocked(record).mock.calls.at(-1)?.[1]).toMatchObject({ source: "fallback", failure: "network" });
    expect(failed.route.why[0]).toContain("insufficient balance");

    stubInference([]);
    await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "fork");
    expect(vi.mocked(record).mock.calls.at(-1)?.[1]).toMatchObject({ source: "jev", failure: null });
  });

  it("surfaces plugin candidates on fallback routes", async () => {
    stubInference([]).mockRejectedValueOnce(new Error("backend unavailable"));
    const decision = await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "prompt");
    expect(decision.route.source).toBe("fallback");
    expect(decision.fallbackPlugins).not.toBeNull();
    expect(decision.fallbackPlugins).toEqual(expect.objectContaining({
      skills: expect.any(Array), agents: expect.any(Array), mcpServers: expect.any(Array),
    }));
  });
});
