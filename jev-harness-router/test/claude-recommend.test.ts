import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, it } from "vitest";
import { discoverClaudeCapabilities, mcpPrefix, rankCapabilities, recommendServers, recommendSkills, strongMatch, type CapabilityCard } from "../src/claude-plugins.ts";

const sp = (name: string, description: string): [string, CapabilityCard] => [`superpowers:${name}`, { description }];
const CATALOG = new Map<string, CapabilityCard>([
  sp("brainstorming", "You MUST use this before any creative work - creating features, building components, adding functionality, modifying behavior, or planning anything new"),
  sp("systematic-debugging", "Use when encountering any bug, test failure, or unexpected behavior, before proposing fixes"),
  sp("test-driven-development", "Use when implementing any feature or bugfix, before writing implementation code"),
  sp("requesting-code-review", "Use when completing tasks, implementing major features, or before merging to verify work meets requirements"),
  sp("receiving-code-review", "Use when receiving code review feedback, before implementing suggestions, especially if feedback seems unclear or technically questionable"),
  sp("writing-plans", "Use when you have a spec or requirements for a multi-step task, before touching code"),
  sp("verification-before-completion", "Use when about to claim work is complete, fixed, or passing, before committing or creating PRs - requires running verification commands"),
  sp("dispatching-parallel-agents", "Use when facing 2+ independent tasks that can be worked on without shared state or sequential dependencies"),
  ["ponytail:ponytail-review", { description: "Quality review of a change: is the logic right, is it safe, does it hold under real load, is risky code tested. Use for review this, code review, review my PR, is this over-engineered" }],
  ["ponytail:ponytail", { description: "Lazy senior dev mode: the smallest change that fully solves the task. Use on any coding task and when the user says simplest solution, yagni, or complains about over-engineering" }],
  ["creative-web-development", { description: "Build original immersive 3D websites with Three.js or React Three Fiber - WebGL shaders, GPU particles, scroll-driven cinematic camera. Use for 3D 웹사이트, 셰이더, 파티클" }],
  ["qa", { description: "Systematically QA test a web application and fix bugs found." }],
  ["design-review", { description: "Designer's eye QA: finds visual inconsistency, spacing issues, hierarchy problems, AI slop patterns, and slow interactions — then fixes them." }],
  ["investigate", { description: "Systematic debugging with root cause investigation." }],
  ["document-release", { description: "Post-ship documentation update." }],
  ["land-and-deploy", { description: "Land and deploy workflow." }],
]);

const SP = (n: string) => `superpowers:${n}`;
const REVIEW = [SP("requesting-code-review"), "ponytail:ponytail-review"];
// [prompt, acceptable ids or null for "no recommendation"]
const GOLDEN: [string, (string | null)[]][] = [
  ["이 버그 원인 좀 찾아줘, 테스트가 계속 실패해", [SP("systematic-debugging"), "investigate"]],
  ["the tests are failing with an unexpected error, help me debug it", [SP("systematic-debugging"), "investigate"]],
  ["로그인할 때 오류가 나는데 왜 그런지 봐줘", [SP("systematic-debugging"), "investigate"]],
  ["add a new feature for exporting reports", [SP("brainstorming"), SP("test-driven-development")]],
  ["새 기능 추가하고 싶어, 알림 설정 화면", [SP("brainstorming"), SP("test-driven-development")]],
  ["review my change", REVIEW],
  ["코드 리뷰 해줘", REVIEW],
  ["can you review the diff before I merge", REVIEW],
  ["I received review feedback on my PR, how should I address the comments", [SP("receiving-code-review")]],
  ["리뷰 코멘트 반영해줘", [SP("receiving-code-review")]],
  ["write a plan for the database migration", [SP("writing-plans")]],
  ["구현 계획 세워줘", [SP("writing-plans"), SP("brainstorming")]],
  ["verify everything passes before I claim it is complete", [SP("verification-before-completion")]],
  ["3D 웹사이트 만들어줘, three.js 셰이더랑 파티클", ["creative-web-development"]],
  ["QA test the web app and fix the bugs you find", ["qa"]],
  ["landing page spacing and visual hierarchy look off, review the design", ["design-review"]],
  ["implement the parser using TDD", [SP("test-driven-development")]],
  ["테스트 먼저 작성하고 구현해줘", [SP("test-driven-development")]],
  ["is this over-engineered? ponytail review of the diff", ["ponytail:ponytail-review"]],
  ["fix the failing test", [SP("systematic-debugging"), SP("test-driven-development"), "investigate"]],
  ["브레인스토밍 해보자, 새로운 기능 아이디어", [SP("brainstorming")]],
  ["hello", [null]],
  ["what time is it in Seoul", [null]],
  ["이 함수가 뭐 하는지 설명해줘", [null]],
  ["rename this variable to count", [null]],
  ["git push the branch", [null]],
  ["how does the router pick models?", [null]],
  ["이 파일 읽어봐", [null]],
  ["the app crashes on startup with an exception, find the root cause", [SP("systematic-debugging"), "investigate"]],
  ["PR에 달린 리뷰 피드백 처리해줘", [SP("receiving-code-review")]],
  ["let's build a new feature: dark mode toggle", [SP("brainstorming"), SP("test-driven-development")]],
  ["list the files in src", [null]],
  ["빌드가 왜 이렇게 느려?", [null]],
];

// The golden set asserts the soft hint list (top entry); strongMatch forces a skill and needs a name-level hit.
const hinted = (prompt: string) => recommendSkills(CATALOG, prompt)[0] ?? null;
const score = (set: [string, (string | null)[]][]) => set.filter(([prompt, ok]) => ok.includes(hinted(prompt))).length;

// Written independently of the regexes, not tuned against.
const HELD_OUT: [string, (string | null)[]][] = [
  ["the checkout page throws an exception when the cart is empty, figure out why", [SP("systematic-debugging"), "investigate"]],
  ["서버가 시작하자마자 죽는데 원인을 찾아줘", [SP("systematic-debugging"), "investigate"]],
  ["I want to add a new feature that lets users export their data", [SP("brainstorming"), SP("test-driven-development")]],
  ["새 기능 추가: 사용자 프로필 사진 업로드", [SP("brainstorming"), SP("test-driven-development")]],
  ["please do a code review of my last commit", REVIEW],
  ["리뷰어가 남긴 코멘트 처리하는 것 좀 도와줘", [SP("receiving-code-review")]],
  ["draft a plan for splitting the monolith into services", [SP("writing-plans")]],
  ["make sure the tests pass before we call this done, verify it", [SP("verification-before-completion")]],
  ["write the cache layer test-first", [SP("test-driven-development")]],
  ["what does this regex match?", [null]],
  ["최근 커밋 로그 보여줘", [null]],
  ["translate this paragraph into Korean", [null]],
];
// Prompts where an intent keyword appears in another sense: no forced skill, and no skill hint.
const NOT_FORCED: [string, (string | null)[]][] = [
  ["add error handling to the JSON parser", [null]],
  ["에러 메시지 문구를 더 친절하게 바꿔줘", [null]],
  ["update the docs to describe the plan command", [null]],
  ["I plan to rename the module, do it", [null]],
  ["verify the email address format in the signup form", [null]],
  ["give me feedback on my essay", [null]],
];

describe("skill recommendation golden set", () => {
  for (const [prompt, ok] of GOLDEN) {
    it(`${prompt} -> ${ok.join(" | ")}`, () => expect(ok).toContain(hinted(prompt)));
  }
  it("accuracy", () => {
    console.log(`GOLDEN ACCURACY ${((score(GOLDEN) / GOLDEN.length) * 100).toFixed(1)}% of ${GOLDEN.length}`);
    expect(score(GOLDEN) / GOLDEN.length).toBeGreaterThanOrEqual(0.9);
  });
  it("held-out accuracy", () => {
    const n = score(HELD_OUT);
    console.log(`HELD-OUT ACCURACY ${n}/${HELD_OUT.length}`, HELD_OUT.filter(([p, ok]) => !ok.includes(hinted(p))).map(([p]) => `${p} -> ${hinted(p)}`));
    expect(n / HELD_OUT.length).toBeGreaterThanOrEqual(0.75);
  });
  it.each(NOT_FORCED)("%s is never forced or hinted", prompt => {
    expect(strongMatch(CATALOG, prompt)).toBeNull();
    expect(hinted(prompt)).toBeNull();
  });
  it("an intent hit alone never forces a skill", () => {
    for (const [prompt] of [...GOLDEN, ...HELD_OUT]) {
      const forced = strongMatch(CATALOG, prompt);
      if (forced) expect(rankCapabilities(CATALOG, prompt).find(r => r.id === forced)?.nameHit).toBe(true);
    }
  });
});

describe("MCP server hints", () => {
  const temp = mkdtempSync(join(tmpdir(), "jev-recommend-"));
  afterAll(() => rmSync(temp, { recursive: true, force: true }));
  const config = join(temp, ".claude");
  const project = join(temp, "project");
  mkdirSync(config, { recursive: true });
  mkdirSync(project, { recursive: true });
  writeFileSync(join(temp, ".claude.json"), JSON.stringify({ mcpServers: { notion: { command: "x", env: { TOKEN: "SECRET-VALUE" } }, "google-maps": { url: "http://x" } } }));
  writeFileSync(join(project, ".mcp.json"), JSON.stringify({ mcpServers: { sentry: { env: { K: "SECRET-VALUE" } } } }));
  const { servers } = discoverClaudeCapabilities(project, config);
  servers.set("claude-platform:docs", { description: "docs" });

  it("discovers user and project server names, never their values", () => {
    expect([...servers.keys()].sort()).toEqual(["claude-platform:docs", "mcp:google-maps", "mcp:notion", "mcp:sentry"]);
    expect(JSON.stringify([...servers])).not.toContain("SECRET-VALUE");
  });

  it.each([
    ["노션에 회의록 정리해줘", ["mcp:notion"]],
    ["summarize this notion page", ["mcp:notion"]],
    ["여기서 강남역까지 경로 알려줘", ["mcp:google-maps"]],
    ["look at the sentry errors from yesterday", ["mcp:sentry"]],
    ["notion이랑 sentry 둘 다 확인", ["mcp:notion", "mcp:sentry"]],
    ["explain the Claude API pricing", []],
    ["refactor this function", []],
  ])("%s -> %j", (prompt, expected) => expect(recommendServers(servers, prompt).sort()).toEqual(expected));

  it("caps at two servers and names the tool prefix to search for", () => {
    expect(recommendServers(servers, "notion sentry maps 다 봐줘")).toHaveLength(2);
    expect(mcpPrefix("mcp:notion")).toBe("mcp__notion__*");
    expect(mcpPrefix("ecc:chrome-devtools")).toBe("mcp__plugin_ecc_chrome-devtools__*");
  });
});

describe("skill hints are few and sure", () => {
  it("names nothing for a chat message, and at most 3 for a review", () => {
    expect(recommendSkills(CATALOG, "hello")).toEqual([]);
    const hint = recommendSkills(CATALOG, "review my change");
    expect(hint.length).toBeLessThanOrEqual(3);
    expect(hint).not.toContain(SP("receiving-code-review"));
  });
});
