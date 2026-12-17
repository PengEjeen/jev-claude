import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { claudeIntent, hardBan, routerShortcut } from "../src/claude-intent.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { record } from "../src/claude-telemetry.ts";
import { fakeJev } from "./helpers.ts";

vi.mock("../src/claude-telemetry.ts", () => ({ record: vi.fn() }));

const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-mutability-"));
const config = join(temp, "config");
mkdirSync(join(config, "agents"), { recursive: true });
for (const agent of ["jev-explorer", "jev-builder", "jev-architect"]) {
  writeFileSync(join(config, "agents", `${agent}.md`),
    `---\nname: ${agent}\ntools: Read, Glob, Grep, Edit, Write, Bash, Skill\n---\n`);
}

beforeEach(() => vi.stubEnv("CLAUDE_CONFIG_DIR", config));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
afterAll(() => rmSync(temp, { recursive: true, force: true }));

interface Reply {
  mutability?: string;
  confidence?: number;
  execution?: number;
  prohibited?: number;
  tools?: readonly string[];
  /** Answers the reply leaves out. */
  omit?: readonly string[];
}

function classifier(reply: Reply = {}) {
  vi.stubEnv("JEV_PROVIDER", "inference");
  vi.stubEnv("INFERENCE_API_KEY", "test-key");
  vi.stubEnv("JEV_CODEX_DISABLED", "0");
  const infer = vi.fn(async (_url: string, request: RequestInit) => {
    const { input } = JSON.parse(String(request.body)) as {
      input: { choices: { id: string; options: { name: string }[] }[]; scores: { id: string }[]; nouls: { id: string }[] };
    };
    return Response.json({ data: { status: 10, output: {
      choices: Object.fromEntries(input.choices.map(({ id, options }) => {
        const mutability = id === "turn::mutability";
        const choice = mutability ? reply.mutability ?? "LOCAL_WRITE" : options.at(-1)!.name;
        return [id, { choice, confidence: mutability ? reply.confidence ?? 1 : 1, probabilities: { [choice]: 1 } }];
      })),
      scores: Object.fromEntries(input.scores.map(({ id }) => [id, { score: 1, confidence: 1, probabilities: { 1: 1 } }])),
      nouls: Object.fromEntries(input.nouls.filter(({ id }) => !reply.omit?.includes(id)).map(({ id }) => [id, { noul:
        id === "turn::execution" ? reply.execution ?? 0 :
        id === "turn::prohibited" ? reply.prohibited ?? 0 :
        reply.tools?.includes(id.replace("tool::", "")) ? 0.99 : 0,
      }])),
    } } });
  });
  vi.stubGlobal("fetch", infer);
  return infer;
}

function offline() {
  vi.stubEnv("JEV_PROVIDER", "inference");
  vi.stubEnv("INFERENCE_API_KEY", "test-key");
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
}

const route = (message: string, stage = "prompt", transcript?: string) =>
  routeClaudeTask(message, temp, "test", stage, transcript);

function transcript(content: string) {
  const path = join(temp, "session.jsonl");
  writeFileSync(path, JSON.stringify({ type: "user", sessionId: "test", message: { content } }));
  return path;
}

const ALL = ["Read", "Edit", "Write", "Bash"];
const lastEvent = () => vi.mocked(record).mock.calls.at(-1)?.[1];

describe("the classifier decides whether a turn needs writes", () => {
  it.each(["이 파일의 목적이 뭐야?", "How do I fix the parser?", "지금 작업 진행 상황", "언제까지 할거래"])(
    "sends a question-looking prompt to the classifier and believes it: %s", async (message) => {
      const infer = classifier({ mutability: "LOCAL_WRITE", tools: ALL });
      const decision = await route(message);
      expect(infer).toHaveBeenCalled();
      expect(decision.readOnly).toBe(false);
      expect(decision.statusQuery).toBe(false);
      expect(decision.route.tools).toContain("Edit");
    });

  it("drops every non-read tool on a read-only turn", async () => {
    classifier({ mutability: "READ_ONLY", tools: ALL });
    const decision = await route("Walk through the parser");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).toContain("Read");
    for (const tool of ["Edit", "Write", "Bash"]) {
      expect(decision.route.tools).not.toContain(tool);
      expect(decision.candidateTools).not.toContain(tool);
    }
  });

  it("keeps Bash on a read-only turn that asks for something to be run", async () => {
    classifier({ mutability: "READ_ONLY", execution: 0.9, tools: ALL });
    const decision = await route("테스트 돌려봐");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).toContain("Bash");
    expect(decision.route.tools).not.toContain("Edit");
  });

  it("is read-only when the classifier sees a ban the regex missed", async () => {
    classifier({ mutability: "LOCAL_WRITE", prohibited: 0.8, tools: ALL });
    const decision = await route("손은 대지 마라");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).not.toContain("Edit");
  });

  it("does not restrict an uncertain turn", async () => {
    classifier({ mutability: "READ_ONLY", confidence: 0.4, tools: ALL });
    const decision = await route("알아서해 줘 좀");
    expect(decision.route.mutability).toBe("UNCERTAIN");
    expect(decision.readOnly).toBe(false);
  });

  it.each(["이 파일의 목적이 뭐야?", "What does the retry option do?", "테스트는 어떻게 돌려?"])(
    "reads a plain question as read-only on a fallback route, by its wording: %s", async (message) => {
      offline();
      const decision = await route(message);
      expect(decision.route.source).toBe("fallback");
      expect(decision.route.mutability).toBe("UNCERTAIN");
      expect(decision.readOnly).toBe(true);
    });

  it.each(["prompt", "fork"])("keeps a status question a status question on a %s fallback, without a skill", async (stage) => {
    offline();
    const decision = await route("Can you give me a status update on the parser tests?", stage);
    expect(decision.route.source).toBe("fallback");
    expect(decision).toMatchObject({ statusQuery: true, readOnly: true, candidateSkill: null });
    expect(decision.route.skill).toBeNull();
    expect(decision.fallbackPlugins?.skills ?? []).toEqual([]);
  });

  it("offers Codex to the classifier even for a question", async () => {
    const infer = classifier({ mutability: "READ_ONLY", execution: 0.9, tools: ["CodexVerify"] });
    const decision = await route("Is the parser regression still there?? check it");
    expect(infer.mock.calls[0]?.[1].body).toContain("tool::CodexVerify");
    expect(decision.codexMode).toBe("verify");
  });

  it("never picks a Codex repair on a read-only turn", async () => {
    classifier({ mutability: "READ_ONLY", execution: 0.9, tools: ["CodexFix"] });
    expect((await route("Look at the failing parser test")).codexMode).toBeNull();
  });
});

describe("router shortcut", () => {
  it.each([
    "QA 꺼줘",
    "Skip QA",
  ])("skips the router for a bare QA toggle without restricting anything: %j", async (message) => {
    vi.mocked(record).mockClear();
    const infer = classifier();
    expect(routerShortcut(message)).toBe("qa-toggle");
    const decision = await route(message);
    expect(infer).not.toHaveBeenCalled();
    expect(decision).toMatchObject({ disableQa: true, readOnly: false });
    expect(decision.route).toMatchObject({ source: "shortcut", mutability: "UNCERTAIN", tools: [] });
    expect(lastEvent()).toMatchObject({ mutability: "UNCERTAIN", mutabilitySource: "qa-toggle" });
  });

  it("asks the classifier about a regex ban and follows its answer", async () => {
    const message = "Do not modify any files. Review the parser.";
    expect(routerShortcut(message)).toBe("hard-ban");
    const banning = classifier({ prohibited: 0.9 });
    const banned = await route(message);
    expect(banning).toHaveBeenCalled();
    expect(banned.route.source).toBe("shortcut");
    expect(banned.readOnly).toBe(true);
    classifier({ prohibited: 0.1 });
    expect((await route(message)).readOnly).toBe(false);
  });

  it("bans through the regex when the classifier's reply omits the prohibition answer", async () => {
    vi.mocked(record).mockClear();
    vi.stubEnv("JEV_PROVIDER", "typesafe");
    vi.stubEnv("TYPESAFE_API_KEY", "test-key");
    const full = fakeJev({ noul: 0.99, answers: { "turn::mutability": { type: "choice", choice: "LOCAL_WRITE", confidence: 1, probabilities: { LOCAL_WRITE: 1 } } } });
    vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
      const body = await (await full(input, init)).json() as { answers: Record<string, unknown> };
      delete body.answers["turn::prohibited"];
      return Response.json(body, { headers: { "x-typesafe-request-id": "req_test" } });
    }));
    const decision = await route("Do not modify any files. Look over the lexer.");
    expect(decision.route.source).not.toBe("fallback");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).not.toContain("Edit");
    expect(lastEvent()).toMatchObject({ mutabilitySource: "hard-ban" });
    // Recorded as unanswered, so it supersedes an older answer for the same text.
    expect(lastEvent()).toMatchObject({ banKey: expect.any(String), prohibited: null });
  });

  it("keeps the classifier's ban when Inference.sh leaves another answer out", async () => {
    vi.mocked(record).mockClear();
    classifier({ prohibited: 0.99, tools: ALL, omit: ["turn::execution"] });
    const decision = await route("Leave the filesystem untouched. Explain the parser.");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).not.toContain("Edit");
    expect(lastEvent()).toMatchObject({ mutabilitySource: "classifier-ban", prohibited: true });
  });

  it("keeps the classifier's ban when TypeSafe leaves a required answer out", async () => {
    vi.mocked(record).mockClear();
    vi.stubEnv("JEV_PROVIDER", "typesafe");
    vi.stubEnv("TYPESAFE_API_KEY", "test-key");
    vi.stubGlobal("fetch", fakeJev({ answers: { "turn::difficulty": undefined, "turn::prohibited": { type: "noul", noul: 0.99 } } }));
    const decision = await route("Leave the filesystem untouched. Explain the parser.");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).not.toContain("Edit");
    expect(lastEvent()).toMatchObject({ failure: "protocol", mutabilitySource: "classifier-ban", prohibited: true });
  });

  it("bans through the regex when the classifier is unavailable", async () => {
    vi.mocked(record).mockClear();
    offline();
    const decision = await route("Do not modify any files. Review the parser.");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).not.toContain("Edit");
    expect(lastEvent()).toMatchObject({ banKey: expect.any(String), prohibited: null });
  });

  it.each(["지금 작업 진행 상황", "이 파일의 목적이 뭐야?", "no qa, implement the retry", "How do I fix the parser?"])(
    "classifies everything else: %j", (message) => {
      expect(routerShortcut(message)).toBeNull();
    });
});

describe("at the fork stage", () => {
  it("classifies the delegated task text", async () => {
    const infer = classifier({ mutability: "LOCAL_WRITE", tools: ALL });
    const decision = await route("What is the current status?", "fork", transcript("구현해줘"));
    expect(infer.mock.calls[0]?.[1].body).toContain("What is the current status?");
    expect(decision.readOnly).toBe(false);
  });

  it("lets a hard ban in the user's latest message override the classifier", async () => {
    vi.mocked(record).mockClear();
    classifier({ mutability: "LOCAL_WRITE", tools: ALL });
    const decision = await route("Fix the failing assertion", "fork", transcript("코드는 절대 건드리지 마"));
    expect(decision.readOnly).toBe(true);
    expect(decision.route.mutability).toBe("READ_ONLY");
    expect(decision.route.tools).not.toContain("Edit");
    expect(lastEvent()).toMatchObject({ mutability: "READ_ONLY", mutabilitySource: "hard-ban" });
  });
});

describe("mutability telemetry", () => {
  it.each([
    ["classifier", "READ_ONLY", "Walk through the parser", () => classifier({ mutability: "READ_ONLY" })],
    ["fallback", "UNCERTAIN", "Walk through the parser", offline],
    ["hard-ban", "READ_ONLY", "Do not change anything.", offline],
    ["classifier-ban", "READ_ONLY", "Do not change anything.", () => classifier({ prohibited: 0.9 })],
    ["router-shortcut", "UNCERTAIN", "/compact", () => classifier()],
  ])("records the source %s", async (mutabilitySource, mutability, message, arrange) => {
    vi.mocked(record).mockClear();
    arrange();
    await route(message);
    expect(lastEvent()).toMatchObject({ mutability, mutabilitySource });
  });
});

describe("prompt hook", () => {
  it("says not to modify files on a read-only turn", () => {
    const preload = join(temp, "offline.mjs");
    writeFileSync(preload, 'globalThis.fetch = async () => { throw new TypeError("fetch failed"); };\n');
    const output = execFileSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(preload).href, "bin/claude-hook.ts"], {
      cwd: repo,
      input: JSON.stringify({ prompt: "Do not modify any files. Review the parser.", cwd: temp, session_id: "test" }),
      env: { ...process.env, HOME: temp, JEV_PROVIDER: "typesafe", TYPESAFE_API_KEY: "test-key" },
      stdio: ["pipe", "pipe", "ignore"],
    }).toString();
    expect(JSON.parse(output).hookSpecificOutput.additionalContext).toContain("do not modify files");
  }, 15_000);
});

describe("hard ban wording", () => {
  it.each([
    "Review the implementation. No file changes.",
    "Look at the logs. No code changes please.",
    "이 migration 파일 check만 해줘, no edits please",
    "Do not edit any files.",
  ])("is a ban: %j", (message) => {
    expect(hardBan(message)).toBe(true);
    expect(claudeIntent(message, temp).readOnly).toBe(true);
  });

  it.each([
    "Do not edit any files, except README.md. Fix the installation instructions there.",
    "Don't change anything except the version string.",
    "Do not modify any files other than package.json.",
    "Do not edit anything but README.md.",
    "Fix the bug. No changes to the vendor folder.",
    "No file changes outside src.",
    "No file changes, except the changelog.",
    "There are no changes in the diff, find out why",
  ])("is not a blanket ban: %j", (message) => {
    expect(hardBan(message)).toBe(false);
  });
});
