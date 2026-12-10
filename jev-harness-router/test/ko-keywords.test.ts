import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createClaudeCandidates } from "../src/claude-catalog.ts";
import { shortlist, strongMatch, type CapabilityCard } from "../src/claude-plugins.ts";
import { koScores } from "../src/ko-keywords.ts";

const PROMPT = "레디스로 요청 횟수 제한 걸어줘";
const SKILL = "ecc:redis-patterns";
const nothing = { description: "Nothing" };

describe("koScores", () => {
  it("scores the matching skill highest for a Korean prompt", () => {
    const [top] = [...koScores(PROMPT)].sort((a, b) => b[1] - a[1]);
    expect(top?.[0]).toBe(SKILL);
  });

  it("is empty for a message without Hangul", () => {
    expect(koScores("rate limit requests with redis").size).toBe(0);
  });
});

describe("shortlist with Korean keywords", () => {
  it("ranks the skill first although its English card shares no word with the prompt", () => {
    const cards = new Map([["ecc:aaa", nothing], [SKILL, nothing]]);
    expect(shortlist(cards, PROMPT, 1)[0]?.[0]).toBe(SKILL);
  });

  it("prefers a skill over a command on a tie", () => {
    // Both carry this keyword and nothing else in the message matches either.
    const scores = koScores("씨쁠쁠");
    expect(scores.get("ecc:cpp-build")).toBe(scores.get("ecc:cpp-review"));
    const cards = new Map<string, CapabilityCard>([
      ["ecc:cpp-build", { ...nothing, command: true }], ["ecc:cpp-review", nothing],
    ]);
    expect(shortlist(cards, "씨쁠쁠", 2).map(([id]) => id)).toEqual(["ecc:cpp-review", "ecc:cpp-build"]);
  });

  it("never applies a skill without the router", () => {
    expect(strongMatch(new Map([[SKILL, nothing]]), PROMPT)).toBeNull();
  });
});

describe("catalog suggestions", () => {
  let root: string;

  function write(path: string, data: string) {
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, data);
  }

  beforeEach(() => {
    root = mkdtempSync(join(tmpdir(), "jev-ko-"));
    const ecc = join(root, "config/plugins/cache/ecc");
    for (const name of ["redis-patterns", "zz-unrelated"]) {
      write(join(ecc, "skills", name, "SKILL.md"), "---\ndescription: Nothing\n---\n");
    }
    write(join(ecc, ".claude-plugin/plugin.json"), JSON.stringify({ name: "ecc" }));
    write(join(root, "config/plugins/installed_plugins.json"),
      JSON.stringify({ plugins: { "ecc@ecc": [{ scope: "user", installPath: ecc }] } }));
    vi.stubEnv("CLAUDE_CONFIG_DIR", join(root, "config"));
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    rmSync(root, { recursive: true, force: true });
  });

  it("counts a Korean keyword hit as matched", () => {
    const { catalog, matched, strongSkill } = createClaudeCandidates(root, false, PROMPT);
    expect(catalog.skillIds[0]).toBe(SKILL);
    expect(matched.has(SKILL)).toBe(true);
    expect(matched.has("ecc:zz-unrelated")).toBe(false);
    expect(strongSkill).toBeNull();
  });
});
