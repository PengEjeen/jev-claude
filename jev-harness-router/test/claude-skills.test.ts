import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createClaudeCatalog } from "../src/claude-catalog.ts";
import { shortlist, strongMatch } from "../src/claude-plugins.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";
import { record } from "../src/claude-telemetry.ts";

vi.mock("../src/claude-telemetry.ts", () => ({ record: vi.fn() }));

const repo = fileURLToPath(new URL("..", import.meta.url));
const PROMPT = "로그인 기능 테스트 먼저 작성하고 구현해줘";
const SKILL = "ecc:tdd-workflow";

let root: string;
let config: string;
let project: string;

function write(path: string, data: string) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, data);
}
const card = (description: string) => `---\ndescription: ${description}\n---\n`;

/** Answers like Inference.sh and picks `skill` whenever it was offered. Self-contained so it can be preloaded into a hook. */
function stubRouter(skill: string, prohibited = 0) {
  return async (_url: unknown, request: { body: string }) => {
    const { input } = JSON.parse(request.body);
    return Response.json({ data: { status: 10, output: {
      choices: Object.fromEntries(input.choices.map(({ id, options }: { id: string; options: { name: string }[] }) => {
        const choice = id === "skill::which" && options.some(o => o.name === skill) ? skill : options.at(-1)!.name;
        return [id, { choice, confidence: 1, probabilities: { [choice]: 1 } }];
      })),
      scores: Object.fromEntries(input.scores.map(({ id }: { id: string }) => [id, { score: 1, confidence: 1, probabilities: { 1: 1 } }])),
      nouls: Object.fromEntries(input.nouls.map(({ id }: { id: string }) => [
        id, { noul: id === "turn::prohibited" ? prohibited : id.startsWith("gate::") && id !== "gate::prose_suffices" ? 0.99 : 0 },
      ])),
    } } });
  };
}

function useRouter(fetch: unknown) {
  vi.stubEnv("JEV_PROVIDER", "inference");
  vi.stubEnv("INFERENCE_API_KEY", "test-key");
  vi.stubGlobal("fetch", fetch);
}
const offline = () => useRouter(vi.fn().mockRejectedValue(new TypeError("fetch failed")));
const lastEvent = () => vi.mocked(record).mock.calls.at(-1)?.[1];

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "jev-skills-"));
  config = join(root, "config");
  project = join(root, "project");
  mkdirSync(project, { recursive: true });
  const ecc = join(config, "plugins/cache/ecc");
  write(join(ecc, "skills/tdd-workflow/SKILL.md"),
    card("Test-driven development. Write the tests first, then implement the feature. Use when implementing new features."));
  write(join(ecc, "skills/zz-unrelated/SKILL.md"), card("Generate marketing posters"));
  write(join(config, "plugins/installed_plugins.json"),
    JSON.stringify({ plugins: { "ecc@ecc": [{ scope: "user", installPath: ecc }] } }));
  write(join(ecc, ".claude-plugin/plugin.json"), JSON.stringify({ name: "ecc" }));
  for (let i = 0; i < 80; i++) write(join(ecc, "commands", `aa-${String(i).padStart(2, "0")}.md`), card("Miscellaneous command"));
  for (const agent of ["jev-explorer", "jev-builder", "jev-architect"]) {
    const tools = agent === "jev-builder" ? "Read, Glob, Grep, Edit, Write, Bash, Skill" : "Read, Glob, Grep, Skill";
    write(join(config, "agents", `${agent}.md`), `---\nname: ${agent}\ntools: ${tools}\n---\n`);
  }
  vi.stubEnv("CLAUDE_CONFIG_DIR", config);
  vi.mocked(record).mockClear();
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  rmSync(root, { recursive: true, force: true });
});

function runHook(script: string, input: object) {
  const preload = join(root, "router.mjs");
  // tsx may wrap functions in a __name helper that does not exist in the preloaded module.
  writeFileSync(preload, `const __name = fn => fn;\nglobalThis.fetch = (${stubRouter.toString()})(${JSON.stringify(SKILL)});\n`);
  const result = spawnSync(join(repo, "node_modules/.bin/tsx"), ["--import", pathToFileURL(preload).href, script], {
    cwd: repo,
    input: JSON.stringify(input),
    env: { ...process.env, HOME: root, CLAUDE_CONFIG_DIR: config, MOCK: "0", JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key" },
    encoding: "utf8",
    timeout: 10_000,
  });
  return JSON.parse(result.stdout).hookSpecificOutput;
}

describe("a Korean prompt reaches the matching skill end to end", () => {
  it("puts the skill into the catalog despite many unrelated commands", () => {
    const catalog = createClaudeCatalog(project, false, PROMPT);
    expect(catalog.skillIds[0]).toBe(SKILL);
  });

  it("names it in the prompt hook output", () => {
    const output = runHook("bin/claude-hook.ts", { prompt: PROMPT, cwd: project, session_id: "test" });
    expect(output.additionalContext).toContain("Source: jev");
    expect(output.additionalContext).toContain(`Skill: ${SKILL}`);
  }, 15_000);

  it("names it in the fork hook output", () => {
    const output = runHook("bin/claude-fork.ts", {
      tool_input: { subagent_type: "jev-builder", prompt: PROMPT }, cwd: project, session_id: "test",
    });
    expect(output.updatedInput.prompt).toContain(`Recommended skill: ${SKILL}`);
  }, 15_000);
});

describe("S1: fallback routes", () => {
  it("applies a strong shortlist match", async () => {
    offline();
    const decision = await routeClaudeTask(PROMPT, project, "test", "prompt");
    expect(decision.route.source).toBe("fallback");
    expect(decision.route.skill).toBe(SKILL);
  });

  it.each(["Rename the variable in the parser", "테스트 돌려줘"])("applies no skill on a weak match: %s", async (message) => {
    offline();
    const decision = await routeClaudeTask(message, project, "test", "prompt");
    expect(decision.route.source).toBe("fallback");
    expect(decision.route.skill).toBeNull();
  });
});

describe("fallback status questions", () => {
  it.each(["fork", "prompt"])("neither applies nor suggests a skill, although the words match (%s)", async (stage) => {
    offline();
    const decision = await routeClaudeTask("로그인 기능 테스트 작성하고 구현하는 거 다 끝났어?", project, "test", stage);
    expect(decision.route.source).toBe("fallback");
    expect(decision.route.skill).toBeNull();
    expect(decision.fallbackPlugins?.skills).toEqual([]);
  });

  it("still suggests the skill for a request with the same words", async () => {
    offline();
    const decision = await routeClaudeTask(PROMPT, project, "test", "prompt");
    expect(decision.fallbackPlugins?.skills).toContain(SKILL);
  });
});

describe("S2: read-only turns", () => {
  const transcript = (content: string) => {
    const path = join(root, "session.jsonl");
    writeFileSync(path, JSON.stringify({ type: "user", sessionId: "test", message: { content } }));
    return path;
  };
  const task = "Explain how test-driven development would apply when implementing this feature. Do not modify any files.";

  it("still gives a forked subtask a skill from its own text, with read-only tools", async () => {
    useRouter(stubRouter(SKILL, 0.9));
    const decision = await routeClaudeTask(task, project, "test", "fork", transcript("지금 작업 진행 상황"));
    expect(decision.readOnly).toBe(true);
    expect(decision.route.skill).toBe(SKILL);
    expect(decision.route.tools.sort()).toEqual(["Glob", "Grep", "Read", "Skill"]);
    expect(decision.agent).toBe("jev-explorer");
  });

  it("keeps the read-only restriction when inference is down", async () => {
    offline();
    const decision = await routeClaudeTask(task, project, "test", "fork", transcript("코드는 수정하지 마"));
    expect(decision.route.source).toBe("shortcut");
    expect(decision.readOnly).toBe(true);
    expect(decision.route.tools).not.toContain("Edit");
  });

  it("leaves a banned user prompt without a skill", async () => {
    // The classifier is asked: its answer on the ban decides.
    const infer = vi.fn(stubRouter(SKILL, 0.9));
    useRouter(infer);
    const decision = await routeClaudeTask("Do not change anything.", project, "test", "prompt");
    expect(infer).toHaveBeenCalled();
    expect(decision.readOnly).toBe(true);
    expect(decision.route.skill).toBeNull();
  });
});

describe("S3: shortlist", () => {
  it.each([
    ["구현", "implement"], ["수정", "fix"], ["고쳐줘", "fix"], ["버그", "debug"], ["리뷰", "review"],
    ["리팩터링", "refactor"], ["성능", "performance"], ["커밋", "commit"], ["PR 올려줘", "pr"],
    ["테스트", "testing"], ["마이그레이션", "migration"], ["보안", "security"], ["문서", "documentation"],
  ])("matches %s to an English skill", (message, id) => {
    const cards = new Map([["aaa", { description: "Nothing" }], [id, { description: "Nothing" }]]);
    expect(shortlist(cards, message, 1)[0]?.[0]).toBe(id);
  });

  it("keeps two-letter Hangul words", () => {
    const cards = new Map([["aaa", { description: "Nothing" }], ["billing", { description: "결제 처리" }]]);
    expect(shortlist(cards, "결제 화면", 1)[0]?.[0]).toBe("billing");
  });

  it("does not let unmatched commands crowd out skills", () => {
    const ids = createClaudeCatalog(project, false, "안녕하세요 반가워요").skillIds;
    expect(ids).toEqual(expect.arrayContaining([SKILL, "ecc:zz-unrelated"]));
    expect(ids.length).toBeLessThanOrEqual(64);
  });

  it("does not suggest items that matched nothing", async () => {
    offline();
    const decision = await routeClaudeTask("Rename the variable in the parser", project, "test", "prompt");
    expect(decision.fallbackPlugins).toEqual({ skills: [], agents: [], mcpServers: [], tools: [] });
  });
});

describe("ranking-only terms", () => {
  const nothing = { description: "Nothing" };

  it.each([
    ["머지해줘", "git"], ["푸쉬 부탁해", "push"], ["리베이스 해줘", "merge"], ["브랜치 정리", "git"], ["태그 달아줘", "git"],
    ["릴리스 준비", "git"], ["체크아웃이 안 먹어", "git"], ["rebase onto main", "git"], ["커밋해줘", "git"],
    ["깃허브에 올려", "github"], ["PR 열어줘", "github"], ["이슈 정리해", "github"], ["댓글 달아줘", "comment"],
    ["코멘트 확인", "issues"], ["이거 검사해", "verification"], ["점검 부탁", "verify"], ["에러가 나", "error"],
    ["로그인이 안 돼", "defect"], ["빌드가 터지네", "fix"], ["버튼 색깔 바꿔", "frontend"], ["모바일 레이아웃", "design"],
    ["버전 올려", "version"],
  ])("rank a matching skill for %s", (message, id) => {
    const cards = new Map([["aaa", nothing], [id, nothing]]);
    expect(shortlist(cards, message, 1)[0]?.[0]).toBe(id);
  });

  it.each([
    ["머지하고 푸시해", "git-merge-push"],
    ["깃허브 댓글", "github-comment-issues"],
    ["화면 디자인", "frontend-design"],
    ["오류 점검", "error-defect-verification"],
  ])("never apply a skill without the router: %s", (message, id) => {
    const cards = new Map([[id, nothing]]);
    expect(shortlist(cards, message, 1)[0]?.[0]).toBe(id);
    expect(strongMatch(cards, message)).toBeNull();
  });
});

describe("S5: the confidence a pick needs", () => {
  /** Picks SKILL with the given confidence, as when look-alike options split the probability. */
  const unsure = (confidence: number) => async (url: unknown, request: { body: string }) => {
    const body = await (await stubRouter(SKILL)(url, request)).json() as { data: { output: { choices: Record<string, unknown> } } };
    body.data.output.choices["skill::which"] = { choice: SKILL, confidence, probabilities: { [SKILL]: confidence, none: 1 - confidence } };
    return Response.json(body);
  };

  it.each([[0.5, SKILL], [0.4, null]])("applies a pick at confidence %s as %s", async (confidence, skill) => {
    useRouter(unsure(confidence));
    const decision = await routeClaudeTask(PROMPT, project, "test", "prompt");
    expect(decision.route.source).toBe("jev");
    expect(decision.route.skill).toBe(skill);
  });
});

describe("S4: skill telemetry", () => {
  it("records the candidate, the final skill and no drop reason", async () => {
    useRouter(stubRouter(SKILL));
    await routeClaudeTask(PROMPT, project, "test", "prompt");
    expect(lastEvent()).toMatchObject({ candidateSkill: SKILL, skill: SKILL, skillDropReason: null });
  });

  it("says why a candidate was dropped", async () => {
    useRouter(stubRouter(SKILL));
    write(join(config, "agents", "jev-explorer.md"), "---\ntools: Read\n---\n");
    write(join(config, "agents", "jev-builder.md"), "---\ntools: Read\n---\n");
    write(join(config, "agents", "jev-architect.md"), "---\ntools: Read\n---\n");
    await routeClaudeTask(PROMPT, project, "test", "prompt");
    expect(lastEvent()).toMatchObject({ candidateSkill: SKILL, skill: null, skillDropReason: "agent-lacks-skill-tool" });
  });

  it.each([
    ["read-only-shortcut", "Do not change anything.", () => useRouter(stubRouter(SKILL, 0.9))],
    ["router-selected-none", PROMPT, () => useRouter(stubRouter("none"))],
    ["no-strong-fallback-match", "Rename the variable in the parser", offline],
  ])("says why there was no candidate: %s", async (reason, message, arrange) => {
    arrange();
    await routeClaudeTask(message, project, "test", "prompt");
    expect(lastEvent()).toMatchObject({ candidateSkill: null, skill: null, skillDropReason: reason });
  });

  it("records the same fields on the fork event", () => {
    runHook("bin/claude-fork.ts", {
      tool_input: { subagent_type: "jev-builder", prompt: PROMPT }, cwd: project, session_id: "test",
    });
    const events = readFileSync(join(config, "jev-router/events.jsonl"), "utf8")
      .trim().split("\n").map(line => JSON.parse(line));
    for (const event of ["route", "fork"]) {
      expect(events.find(row => row.event === event)).toMatchObject({ candidateSkill: SKILL, skill: SKILL, skillDropReason: null });
    }
  }, 15_000);
});
