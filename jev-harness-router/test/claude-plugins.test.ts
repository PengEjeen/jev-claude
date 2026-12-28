import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createClaudeCatalog } from "../src/claude-catalog.ts";
import { catalogSnapshot, clearCapabilityCache, discoverClaudeCapabilities } from "../src/claude-plugins.ts";
import { routeClaudeTask } from "../src/claude-routing.ts";

vi.mock("../src/claude-telemetry.ts", () => ({ record: vi.fn() }));

let root: string;
let project: string;
let config: string;

function write(path: string, data: string) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, data);
}

function json(path: string, data: object) {
  write(path, JSON.stringify(data));
}

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "jev-claude-plugins-"));
  project = join(root, "project");
  config = join(root, "config");
  const ecc = join(config, "plugins/cache/ecc/2.0.0");
  const unrelated = join(config, "plugins/cache/other");
  json(join(config, "plugins/installed_plugins.json"), { plugins: {
    "ecc@ecc": [{ scope: "user", installPath: ecc }],
    "other@example": [{ scope: "project", projectPath: join(root, "other-project"), installPath: unrelated }],
  } });
  json(join(config, "settings.json"), { enabledPlugins: { "ecc@ecc": true, "other@example": true } });
  json(join(ecc, ".claude-plugin/plugin.json"), { name: "ecc", skills: ["./extra"], commands: ["./custom/"] });
  json(join(ecc, ".mcp.json"), { mcpServers: { "chrome-devtools": { command: "not-executed" } } });
  write(join(ecc, "skills/review/SKILL.md"), "---\nname: review\ndescription: >-\n  Review TypeScript changes\n  and identify regressions.\n---\nSkill body\n");
  write(join(ecc, "skills/manual/SKILL.md"), "---\ndescription: Manual tool\ndisable-model-invocation: true\n---\n");
  write(join(ecc, "extra/extra-skill/SKILL.md"), "---\ndescription: Extra skill\n---\n");
  write(join(ecc, "custom/check.md"), "---\ndescription: Run a code review checklist\n---\n");
  write(join(ecc, "commands/ignored.md"), "---\ndescription: Replaced default command\n---\n");
  write(join(ecc, "agents/typescript-reviewer.md"), "---\nname: typescript-reviewer\ndescription: Review TypeScript changes\n---\n");
  write(join(unrelated, "skills/unavailable/SKILL.md"), "---\ndescription: Other project only\n---\n");
  write(join(project, ".claude/skills/local-check/SKILL.md"), "---\ndescription: Local check\n---\n");
  vi.stubEnv("CLAUDE_CONFIG_DIR", config);
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  rmSync(root, { recursive: true, force: true });
});

describe("installed Claude plugin capabilities", () => {
  it("offers namespaced skills, commands, subagents and MCP servers without starting the plugin", () => {
    const discovered = discoverClaudeCapabilities(join(project, "src"));
    expect(discovered.plugins).toEqual(["ecc"]);
    expect([...discovered.skills.keys()]).toEqual(expect.arrayContaining(["local-check", "ecc:review", "ecc:check", "ecc:extra-skill"]));
    expect(discovered.skills.get("ecc:review")?.description).toBe("Review TypeScript changes and identify regressions.");
    expect(discovered.skills.has("ecc:manual")).toBe(false);
    expect(discovered.skills.has("ecc:ignored")).toBe(false);
    const catalog = createClaudeCatalog(project, true, "TypeScript 코드 리뷰, 브라우저 검증");
    expect(catalog.skillIds).toContain("ecc:review");
    expect(catalog.toolIds).toEqual(expect.arrayContaining(["Agent:ecc:typescript-reviewer", "MCP:ecc:chrome-devtools", "CodexVerify"]));
  });

  it("excludes a plugin disabled in local project settings", () => {
    json(join(project, ".claude/settings.local.json"), { enabledPlugins: { "ecc@ecc": false } });
    const catalog = createClaudeCatalog(project);
    expect(catalog.skillIds).toEqual(["local-check"]);
    expect(catalog.toolIds).not.toContain("MCP:ecc:chrome-devtools");
  });

  it("honors a QA opt-out from the latest user message during a fork", async () => {
    const ecc = join(config, "plugins/cache/ecc/2.0.0");
    write(join(ecc, "skills/qa/SKILL.md"), "---\ndescription: Run QA for the project\n---\n");
    write(join(ecc, "agents/qa-reviewer.md"), "---\ndescription: Run project QA checks\n---\n");
    const transcript = join(config, "projects", "demo", "active.jsonl");
    write(transcript, [
      { type: "user", sessionId: "test", message: { content: "이전 QA 테스트" } },
      { type: "user", sessionId: "test", message: { content: "QA 꺼줘" } },
      { type: "user", sessionId: "test", message: { content: [{ type: "tool_result", content: "QA 시작" }] } },
    ].map(row => JSON.stringify(row)).join("\n"));
    const result = await routeClaudeTask("Run the QA workflow", project, "test", "fork", transcript);
    expect(result.disableQa).toBe(true);
    expect(result.route.skill).toBeNull();
    expect(result.pluginAgent).toBeUndefined();
    expect(createClaudeCatalog(project, false, "QA", transcript, true).skillIds).not.toContain("ecc:qa");
  });

  it("prefers the installed Django reviewer in a Django checkout", async () => {
    write(join(project, "backend/manage.py"), "");
    write(join(config, "plugins/cache/ecc/2.0.0/skills/django-reviewer/SKILL.md"), "---\ndescription: Review Django code\n---\n");
    vi.stubEnv("JEV_PROVIDER", "inference");
    vi.stubEnv("INFERENCE_API_KEY", "test-key");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("backend unreachable")));
    const result = await routeClaudeTask("변경 코드 리뷰해줘", project, "test", "prompt");
    expect(result.route.skill).toBe("ecc:django-reviewer");
    expect(result.agent).toBe("jev-architect");
    expect(result.codexMode).toBeNull();
  });

  it("offers MCP tools actually observed in the same project, using only names from enabled servers", () => {
    const transcript = join(config, "projects", "demo", "active.jsonl");
    const tool = "mcp__plugin_ecc_chrome-devtools__list_pages";
    const absent = "mcp__plugin_unknown_server__inspect";
    const event = (name: string) => JSON.stringify({ type: "assistant", message: { content: [
      { type: "tool_use", name, input: { value: "private-input" } },
    ] } });
    write(transcript, `${event(tool)}\n${event(absent)}\n`);
    write(join(config, "projects", "unrelated", "other.jsonl"), `${event("mcp__plugin_ecc_chrome-devtools__another_operation")}\n`);
    const catalog = createClaudeCatalog(project, true, "List the browser tabs", transcript);
    expect(catalog.toolIds).toContain(tool);
    expect(catalog.toolIds).not.toContain(absent);
    expect(catalog.toolIds).not.toContain("mcp__plugin_ecc_chrome-devtools__another_operation");
    expect(catalog.toolCard(tool).description).not.toContain("private-input");
    json(join(project, ".claude/settings.local.json"), { enabledPlugins: { "ecc@ecc": false } });
    clearCapabilityCache(); // discovery is memoized per process; the config changed in place
    expect(createClaudeCatalog(project, true, "List the browser tabs", transcript).toolIds).not.toContain(tool);
  });

  it("passes selected plugin capabilities back to the Claude hook", async () => {
    vi.stubEnv("JEV_PROVIDER", "inference");
    vi.stubEnv("INFERENCE_API_KEY", "test-key");
    vi.stubEnv("JEV_CODEX_DISABLED", "0");
    const transcript = join(config, "projects", "demo", "active.jsonl");
    const runtimeTool = "mcp__plugin_ecc_chrome-devtools__list_pages";
    write(transcript, `${JSON.stringify({ type: "assistant", message: { content: [{ type: "tool_use", name: runtimeTool }] } })}\n`);
    vi.stubGlobal("fetch", async (_url: string, request: RequestInit) => {
      const { input } = JSON.parse(String(request.body)) as {
        input: { choices: { id: string; options: { name: string }[] }[]; scores: { id: string }[]; nouls: { id: string }[] };
      };
      const selected = new Set(["tool::Agent:ecc:typescript-reviewer", "tool::MCP:ecc:chrome-devtools", "tool::CodexVerify", `tool::${runtimeTool}`]);
      return Response.json({ data: { status: 10, output: {
        choices: Object.fromEntries(input.choices.map(({ id, options }) => {
          const choice = id === "skill::which" ? "ecc:review" : id === "turn::mutability" ? "LOCAL_WRITE" : options[0]!.name;
          return [id, { choice, confidence: 1, probabilities: { [choice]: 1 } }];
        })),
        scores: Object.fromEntries(input.scores.map(({ id }) => [id, { score: 2, confidence: 1, probabilities: { 2: 1 } }])),
        nouls: Object.fromEntries(input.nouls.map(({ id }) => [
          id, { noul: selected.has(id) || (id.startsWith("gate::") && id !== "gate::prose_suffices") ? 0.99 : 0 },
        ])),
      } } });
    });
    const result = await routeClaudeTask("Review TypeScript code in the browser", project, "plugin-route", "prompt", transcript);
    expect(result.route.source).toBe("jev");
    expect(result.route.skill).toBe("ecc:review");
    expect(result.route.tools).toContain("Skill");
    expect(result.pluginAgent).toBe("ecc:typescript-reviewer");
    expect(result.mcpServers).toEqual(["ecc:chrome-devtools"]);
    expect(result.codexMode).toBeNull();
    expect(result.route.tools).not.toContain("MCP:ecc:chrome-devtools");
    expect(result.route.tools).toContain(runtimeTool);
  });

  it("keeps installed plugin candidates visible when JEV is unavailable", async () => {
    vi.stubEnv("JEV_PROVIDER", "inference");
    vi.stubEnv("INFERENCE_API_KEY", "test-key");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("backend unreachable")));
    const result = await routeClaudeTask("Review TypeScript code in the browser", project, "plugin-fallback", "prompt");
    expect(result.route.source).toBe("fallback");
    expect(result.fallbackPlugins).toEqual({
      skills: expect.arrayContaining(["ecc:review"]),
      agents: ["ecc:typescript-reviewer"],
      mcpServers: ["ecc:chrome-devtools (mcp__plugin_ecc_chrome-devtools__*)"],
      tools: [],
    });
  });
});

describe("the current project's MCP settings", () => {
  const servers = (cwd = project) => [...discoverClaudeCapabilities(cwd).servers.keys()];
  it("adds the servers this project has in local scope, not another project's", () => {
    json(join(config, ".claude.json"), { mcpServers: { everywhere: {} }, projects: { [project]: { mcpServers: { mine: {} } }, [join(root, "other")]: { mcpServers: { theirs: {} } } } });
    expect(servers()).toEqual(expect.arrayContaining(["mcp:everywhere", "mcp:mine"]));
    expect(servers()).not.toContain("mcp:theirs");
  });
  it("finds them from a subfolder of the repository", () => {
    mkdirSync(join(project, ".git"), { recursive: true });
    json(join(config, ".claude.json"), { projects: { [project]: { mcpServers: { mine: {} } } } });
    expect(servers(join(project, "src"))).toContain("mcp:mine");
  });
  it("leaves out servers that are disabled, rejected or denied", () => {
    json(join(project, ".mcp.json"), { mcpServers: { rejected: {}, denied: {}, "denied-all": {}, kept: {} } });
    json(join(project, ".claude/settings.json"), { disabledMcpjsonServers: ["rejected"], permissions: { deny: ["mcp__denied", "mcp__denied-all__*", "mcp__kept__one_tool"] } });
    json(join(config, ".claude.json"), { mcpServers: { off: {} }, projects: { [project]: { disabledMcpServers: ["off", "plugin:ecc:chrome-devtools"] } } });
    expect(servers()).toEqual(["mcp:kept"]);
  });
});

describe("catalogSnapshot", () => {
  it("keeps skills and servers apart, with the project's own, servers under their tool prefix", () => {
    clearCapabilityCache();
    json(join(project, ".mcp.json"), { mcpServers: { tracker: {} } });
    const { skills, servers } = catalogSnapshot(project, config);
    expect(skills).toMatchObject({ "local-check": "Local check", "ecc:review": "Review TypeScript changes and identify regressions." });
    expect(Object.keys(servers).sort()).toEqual(["mcp__plugin_ecc_chrome-devtools", "mcp__tracker"]);
  });
});
