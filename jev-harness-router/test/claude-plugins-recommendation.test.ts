import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createClaudeCandidates } from "../src/claude-catalog.ts";
import { cacheStats, clearCapabilityCache } from "../src/claude-plugins.ts";
import { recommendationLines, routeClaudeTask } from "../src/claude-routing.ts";

vi.mock("../src/claude-telemetry.ts", () => ({ record: vi.fn() }));
const created = vi.hoisted(() => ({ routers: 0 }));
vi.mock("../src/router.ts", async importOriginal => {
  const real = await importOriginal<typeof import("../src/router.ts")>();
  return { ...real, createRouter: (...args: Parameters<typeof real.createRouter>) => { created.routers++; return real.createRouter(...args); } };
});

const temp = mkdtempSync(join(tmpdir(), "jev-recommend-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
let n = 0;
let config: string;
const write = (path: string, text: string) => { mkdirSync(dirname(path), { recursive: true }); writeFileSync(path, text); };
const skill = (dir: string, name: string, description: string) => write(join(dir, name, "SKILL.md"), `---\nname: ${name}\ndescription: ${description}\n---\nbody\n`);

beforeEach(() => {
  config = join(temp, `c${++n}`);
  vi.stubEnv("CLAUDE_CONFIG_DIR", config);
  vi.stubEnv("JEV_PROVIDER", "none");
  const plugin = join(config, "plugins/cache/superpowers");
  write(join(config, "plugins/installed_plugins.json"), JSON.stringify({ plugins: { "superpowers@sp": [{ scope: "user", installPath: plugin }] } }));
  write(join(plugin, ".claude-plugin/plugin.json"), JSON.stringify({ name: "superpowers" }));
  const skills = join(plugin, "skills");
  skill(skills, "systematic-debugging", "Use when encountering any bug, test failure, or unexpected behavior, before proposing fixes");
  skill(skills, "verification-before-completion", "Use when about to claim work is complete, fixed, or passing, before committing");
  skill(skills, "requesting-code-review", "Use when completing tasks to verify work meets requirements");
  skill(skills, "brainstorming", "Use before any creative work, features or components");
  skill(join(config, "skills"), "quick-fix", "Patch a typo");
  write(join(config, ".claude.json"), JSON.stringify({ mcpServers: { "google-maps": {} } }));
  clearCapabilityCache();
});
afterEach(() => vi.unstubAllEnvs());

// A pasted spec: its headings, table and bullets mention bugs, failure and review, but the ask is the last line.
const SPEC = [
  "# 성능 개선 지시서", "", "## 1. 개발 목표", "최우선 목표는 다음 세 가지다.", "- 작업 완료 품질 유지", "- 전체 토큰 절감",
  "## 2. 연구 근거", "| 연구 | 반영할 핵심 |", "|---|---|", "| CAID | 작업 충돌 방지 |",
  "## 8. 불필요한 검증과 복구 제거", "- 파일 수나 diff 줄 수만으로 reviewer 호출을 결정하지 않는다.", "- 실패한 부분에만 복구를 적용한다.", "- 버그 수정 후 검증 실패 시 리뷰",
  "위 지시사항을 바탕으로 기존 구조를 유지하며 실제 코드 개선을 시작한다.",
].join("\n");

describe("skill matching reads the request, not the pasted document", () => {
  it("forces no skill and hints nothing on a pasted spec", () => {
    const { strongSkill, hintedSkills } = createClaudeCandidates(temp, false, SPEC);
    expect(strongSkill).toBeNull();
    expect(hintedSkills).toEqual([]);
  });
  it("still matches an ordinary short request", () => {
    expect(createClaudeCandidates(temp, false, "버그 원인 분석해줘 로그인이 안 돼").strongSkill).toBe("superpowers:systematic-debugging");
  });
  it("honors a skill the user names, even inside a long paste", () => {
    expect(createClaudeCandidates(temp, false, `Use superpowers:brainstorming for this.\n${SPEC}`).strongSkill).toBe("superpowers:brainstorming");
    expect(createClaudeCandidates(temp, false, `${SPEC}\n/quick-fix 로 진행해`).strongSkill).toBe("quick-fix");
  });
});

describe("one discovery and one ranking per process", () => {
  it("discovers once and ranks a message once across the prompt and fork stages", async () => {
    const before = { ...cacheStats };
    await routeClaudeTask("fix the failing parser test", temp, "t", "prompt");
    const afterPrompt = cacheStats.rankings - before.rankings;
    await routeClaudeTask("fix the failing parser test", temp, "t", "fork");
    expect(cacheStats.discoveries - before.discoveries).toBe(1);
    // Skills, agents, servers and observed tools, each ranked with two term lists at most; the fork stage adds none.
    expect(afterPrompt).toBeLessThanOrEqual(8);
    expect(cacheStats.rankings - before.rankings).toBe(afterPrompt);
  });
});

describe("JEV_PROVIDER=none", () => {
  it("recommends skills and MCP servers without building a classifier", async () => {
    const before = created.routers;
    const skillTurn = await routeClaudeTask("버그 원인 분석해줘 로그인이 안 돼", temp, "t", "prompt");
    expect(created.routers).toBe(before);
    expect(skillTurn.route.source).toBe("fallback");
    expect(skillTurn.recommendation.skill).toEqual({ name: "superpowers:systematic-debugging", forced: true });
    const mapTurn = await routeClaudeTask("구글 지도에서 맛집 경로 찾아줘", temp, "t", "prompt");
    expect(mapTurn.recommendation.mcp.join()).toContain("google-maps");
  });
});

describe("one consolidated recommendation", () => {
  it("names each skill, server and agent once, and a hint is never forced", async () => {
    const hinted = (await routeClaudeTask("Fix the failing parser test", temp, "t", "prompt")).recommendation;
    expect(hinted.skill).toBeUndefined(); // a description-level match is a hint, not a forced skill
    expect(hinted.hints).toContain("superpowers:systematic-debugging");
    const named = (await routeClaudeTask("버그 원인 분석해줘 로그인이 안 돼", temp, "t", "prompt")).recommendation;
    expect(named.hints).not.toContain(named.skill!.name);
    for (const rec of [hinted, named]) {
      expect(recommendationLines(rec, { classifierOff: true }).join("\n").match(/systematic-debugging/g)).toHaveLength(1);
    }
  });
  it("prints a soft suggestion for an unforced skill, no agent under Direct, and nothing extra when read-only", () => {
    const rec = { skill: { name: "brainstorming", forced: false }, hints: ["x:y"], mcp: ["maps (mcp__maps__*)"], mcpTools: [], pluginAgent: "p:agent" };
    expect(recommendationLines(rec)[0]).toMatch(/^Suggested skill: brainstorming/);
    expect(recommendationLines(rec, { direct: true }).join()).not.toContain("p:agent");
    expect(recommendationLines(rec).join()).toContain("p:agent");
    expect(recommendationLines(rec, { readOnly: true })).toHaveLength(2);
    expect(recommendationLines({ ...rec, skill: { name: "brainstorming", forced: true } })[0]).toMatch(/^Required:/);
  });
});
