import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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
        const choice = id === "turn::mutability" ? "LOCAL_WRITE" : options[0]!.name;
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

// A refused provider is remembered on disk, which must not leak between tests or into the real log.
beforeEach(() => { vi.stubEnv("CLAUDE_CONFIG_DIR", mkdtempSync(join(tmpdir(), "jev-routing-"))); });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("Claude Code runner selection", () => {
  it("keeps an explicit repair request on the normal route even when it mentions status", async () => {
    const infer = stubInference([]);
    const decision = await routeClaudeTask("지금 작업 상태 확인하고 파서 버그 고쳐줘", process.cwd(), "test", "prompt");
    expect(decision.statusQuery).toBe(false);
    expect(decision.readOnly).toBe(false);
    expect(infer).toHaveBeenCalled();
  });
  it("does not advertise tools unavailable to the selected agent", async () => {
    stubInference(["tool::Edit", "tool::TodoWrite", "tool::WebSearch"]);
    const decision = await routeClaudeTask("Read the parser code", process.cwd(), "test", "fork");
    expect(decision.agent).toBe("jev-explorer");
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

  it("keeps a delegated implementation writable when the latest chat message is a status question", async () => {
    stubInference([]);
    const root = mkdtempSync(join(tmpdir(), "jev-route-"));
    try {
      const transcript = join(root, "session.jsonl");
      writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: "지금 작업 진행 상황" } }));
      const decision = await routeClaudeTask('Implement the parser fix. The log said "no qa".', process.cwd(), "test", "fork", transcript);
      expect(decision).toMatchObject({ readOnly: false, statusQuery: false, disableQa: false });
      expect(decision.route.source).toBe("jev");
    } finally { rmSync(root, { recursive: true, force: true }); }
  });

  it("takes the fork's ban answer as given, without looking the user's message up again", async () => {
    stubInference([]);
    const root = mkdtempSync(join(tmpdir(), "jev-route-"));
    try {
      const transcript = join(root, "session.jsonl");
      writeFileSync(transcript, JSON.stringify({ type: "user", sessionId: "test", message: { content: "코드는 수정하지 마" } }));
      const given = await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "fork", transcript, { latestUser: undefined, userBanned: false });
      expect(given.banned).toBe(false);
      const banned = await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "fork", undefined, { latestUser: "Fix it", userBanned: true });
      expect(banned.banned).toBe(true);
    } finally { rmSync(root, { recursive: true, force: true }); }
  });

  it("does not pick Codex verification when the user turns QA off", async () => {
    stubInference(["tool::CodexVerify"]);
    const decision = await routeClaudeTask("no qa, check the regression in the parser", process.cwd(), "test", "prompt");
    expect(decision.disableQa).toBe(true);
    expect(decision.codexMode).toBeNull();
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

  it.each([
    ["an error body", () => Response.json({ detail: "Credential was synthetic-short-value" }, { status: 402 }), "inference api HTTP 402"],
    ["a task status", () => Response.json({ data: { status: 3, status_text: "Credential was synthetic-short-value" } }), "inference protocol"],
    ["a transport error", () => { throw new Error("Credential was synthetic-short-value"); }, "inference network"],
  ])("records only the provider, class and status, never text from %s", async (_name, reply, reason) => {
    vi.mocked(record).mockClear();
    stubInference([]).mockImplementationOnce(async () => reply());
    await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "prompt");

    expect(vi.mocked(record).mock.calls.at(-1)?.[1]).toMatchObject({ source: "fallback", reason });
    expect(JSON.stringify(vi.mocked(record).mock.calls)).not.toContain("synthetic-short-value");
  });

  it("records every provider in the chain", async () => {
    vi.mocked(record).mockClear();
    stubInference([]).mockImplementation(async (url: string) =>
      new Response("synthetic-short-value", { status: url.includes("inference.sh") ? 402 : 401 }));
    vi.stubEnv("JEV_PROVIDER", "typesafe,inference");
    vi.stubEnv("TYPESAFE_API_KEY", "test-key");
    await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "prompt");

    expect(vi.mocked(record).mock.calls.at(-1)?.[1]).toMatchObject({ reason: "typesafe api HTTP 401; inference api HTTP 402" });
    expect(JSON.stringify(vi.mocked(record).mock.calls)).not.toContain("synthetic-short-value");
  });

  it("records no reason when routing worked", async () => {
    stubInference([]);
    await routeClaudeTask("Fix the failing parser test", process.cwd(), "test", "fork");
    expect(vi.mocked(record).mock.calls.at(-1)?.[1]).toMatchObject({ source: "jev", reason: null });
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
