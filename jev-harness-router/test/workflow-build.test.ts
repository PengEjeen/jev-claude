import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";

const repo = fileURLToPath(new URL("..", import.meta.url));
const installer = fileURLToPath(new URL("../../install.sh", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-wfbuild-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

const build = (...args: string[]) => spawnSync(join(repo, "node_modules/.bin/tsx"), [join(repo, "bin/build-workflow.ts"), ...args], { cwd: repo, encoding: "utf8" });
const core = (text: string) => text.slice(text.indexOf("// <jev-core:begin>"), text.indexOf("// <jev-core:end>"));
const built = join(temp, "built.js");
const configWith = (name: string) => {
  const dir = join(temp, name, ".claude");
  mkdirSync(join(dir, "skills", "demo-skill"), { recursive: true });
  writeFileSync(join(dir, "skills", "demo-skill", "SKILL.md"), `---\nname: demo-skill\ndescription: ${"Demo skill for tests. ".repeat(20)}\n---\nbody\n`);
  writeFileSync(join(temp, name, ".claude.json"), JSON.stringify({ mcpServers: { demoserver: {} } }));
  return dir;
};
const manySkills = (dir: string) => {
  for (let i = 0; i < 120; i++) {
    mkdirSync(join(dir, "skills", `z-skill-${i}`), { recursive: true });
    writeFileSync(join(dir, "skills", `z-skill-${i}`, "SKILL.md"), `---\nname: z-skill-${i}\ndescription: Demo skill ${i} for tests of the catalog size\n---\n`);
  }
  return dir;
};

describe("build-workflow", () => {
  it("bundles the core between the markers with no forbidden tokens, meta still first", () => {
    const r = build("--out", built);
    expect(r.stderr).toBe("");
    expect(r.status).toBe(0);
    const text = readFileSync(built, "utf8");
    expect(text).toMatch(/^export const meta = \{/);
    expect(text.indexOf("export const meta")).toBe(text.search(/\S/));
    const body = core(text);
    expect(body).toContain("JEV");
    for (const token of ["node:", "require(", "process.", "import ", "Date.now"]) expect(body, token).not.toContain(token);
    expect(text).toContain("// <jev-catalog:begin>\nconst JEV_CATALOG = {}\n// <jev-catalog:end>");
    // meta is a pure literal: evaluating it alone, with nothing in scope, works
    const literal = text.slice(text.indexOf("{"), text.indexOf("\n}\n") + 2);
    expect(new Function(`return (${literal})`)()).toMatchObject({ name: "jev-fanout" });
  });
  it("--check fails on a stale file and passes after a rebuild", () => {
    const stale = join(temp, "stale.js");
    writeFileSync(stale, readFileSync(built, "utf8").replace("// <jev-core:begin>", "// <jev-core:begin>\n// edited by hand"));
    const bad = build("--check", "--out", stale);
    expect(bad.status).toBe(1);
    expect(bad.stderr).toContain("stale");
    expect(build("--out", stale).status).toBe(0);
    expect(build("--check", "--out", stale).status).toBe(0);
  });
  it("the committed workflow is current", () => {
    expect(build("--check").status).toBe(0);
  });
  it("--catalog embeds every skill and server, apart, into the output only", () => {
    const out = join(temp, "with-catalog.js");
    expect(build("--out", out, "--catalog", manySkills(configWith("c1"))).status).toBe(0);
    const m = /const JEV_CATALOG = (\{.*\})\n/.exec(readFileSync(out, "utf8"));
    const catalog = JSON.parse(m![1]!);
    expect(catalog.skills["demo-skill"].length).toBeLessThanOrEqual(160);
    expect(catalog.skills["demo-skill"]).toContain("Demo skill");
    expect(Object.keys(catalog.skills)).toHaveLength(121); // well over 6000 characters, and z- names survive
    expect(catalog.skills["z-skill-119"]).toContain("Demo skill");
    expect(Object.keys(catalog.servers)).toEqual(["mcp__demoserver"]);
    expect(readFileSync(join(repo, "workflows/jev-fanout.js"), "utf8")).toContain("const JEV_CATALOG = {}\n");
  });
  it("an unreadable config dir gives an empty catalog and exit 0", () => {
    const out = join(temp, "empty-catalog.js");
    expect(build("--out", out, "--catalog", join(temp, "does-not-exist")).status).toBe(0);
    expect(readFileSync(out, "utf8")).toContain("const JEV_CATALOG = {}\n");
  });
  it("install.sh sync-agents writes a built copy carrying the catalog and status stays OK", () => {
    const config = configWith("c2");
    writeFileSync(join(config, "settings.json"), JSON.stringify({ hooks: { PreToolUse: [{ matcher: "SendMessage", hooks: [{ type: "command", command: `cd ${repo} && exec node bin/board-send-policy.mjs` }] }] } }));
    const env = { ...process.env, HOME: join(temp, "c2"), CLAUDE_CONFIG_DIR: config };
    const r = spawnSync("bash", [installer, "sync-agents"], { env, encoding: "utf8" });
    const target = join(config, "workflows", "jev-fanout.js");
    expect(existsSync(target), r.stdout + r.stderr).toBe(true);
    expect(readFileSync(target, "utf8")).toContain("demo-skill");
    const status = spawnSync("bash", [installer, "status"], { env, encoding: "utf8" });
    expect(status.stdout).toContain("workflow jev-fanout: OK");
  }, 60_000);
});
