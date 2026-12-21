import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { chmodSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

// install.sh runs from a throwaway copy of the repository, so the skill tree can be anything.
const real = fileURLToPath(new URL("../..", import.meta.url));

let temp: string;
let source: string;
let config: string;
let installed: string;

const put = (base: string, path: string, text: string) => {
  mkdirSync(dirname(join(base, path)), { recursive: true });
  writeFileSync(join(base, path), text);
};
const read = (path: string) => readFileSync(join(installed, path), "utf8");
const has = (path: string) => existsSync(join(installed, path));

/** sync-agents refuses without the SendMessage policy hook the full install registers. */
function seedSendPolicy() {
  const path = join(config, "settings.json");
  if (existsSync(path)) return;
  mkdirSync(config, { recursive: true });
  writeFileSync(path, JSON.stringify({ hooks: { PreToolUse: [{ matcher: "SendMessage", hooks: [{ type: "command", command: `cd ${join(temp, "repo/jev-harness-router")} && exec node bin/board-send-policy.mjs` }] }] } }));
}

function run(action: string, ok = true) {
  if (action === "sync-agents") seedSendPolicy();
  const result = spawnSync("bash", [join(temp, "repo/install.sh"), action], {
    encoding: "utf8",
    env: {
      ...process.env,
      PATH: `${join(temp, "stubs")}:${process.env.PATH}`,
      CLAUDE_CONFIG_DIR: config,
      JEV_SUPERPOWERS: "0",
      JEV_PONYTAIL: "0",
    },
  });
  const output = result.stdout + result.stderr;
  if (ok) expect(result.status, output).toBe(0);
  else expect(result.status, output).not.toBe(0);
  return output;
}

beforeEach(() => {
  temp = mkdtempSync(join(tmpdir(), "jev-skill-"));
  config = join(temp, "config");
  source = join(temp, "repo/skills/creative-web-development");
  installed = join(config, "skills/creative-web-development");
  const router = join(temp, "repo/jev-harness-router");
  cpSync(join(real, "install.sh"), join(temp, "repo/install.sh"));
  for (const path of [".claude/agents", "rules", "bin"]) {
    cpSync(join(real, "jev-harness-router", path), join(router, path), { recursive: true });
  }
  put(router, "package.json", "{}");
  put(router, ".env", "INFERENCE_API_KEY=test\n");
  mkdirSync(join(router, "node_modules"));
  // `install` checks and tests the project first; none of that is under test here.
  for (const name of ["node", "npm"]) {
    put(temp, `stubs/${name}`, "#!/bin/sh\nexit 0\n");
    chmodSync(join(temp, "stubs", name), 0o755);
  }
  put(source, "SKILL.md", "v1");
  put(source, "kit/src/a.js", "a");
});

afterEach(() => rmSync(temp, { recursive: true, force: true }));

describe("sync-agents policy guard", () => {
  it("refuses a registration whose policy script is missing from the checkout", () => {
    rmSync(join(temp, "repo/jev-harness-router/bin/board-send-policy.mjs"));
    expect(run("sync-agents", false)).toContain("policy hook is not installed");
  });
});

describe.each(["install", "sync-agents"])("%s of the skill", action => {
  it("copies the tree without node_modules, dist or shots, and records hashes", () => {
    for (const path of ["kit/node_modules/x/i.js", "kit/dist/i.js", "shots/1.png"]) put(source, path, "x");
    run(action);
    expect(read("SKILL.md")).toBe("v1");
    expect(read("kit/src/a.js")).toBe("a");
    for (const path of ["kit/node_modules", "kit/dist", "shots"]) expect(has(path)).toBe(false);
    const manifest = JSON.parse(readFileSync(join(config, "jev-router/install.json"), "utf8"));
    expect(Object.keys(manifest.skill).sort()).toEqual(["SKILL.md", "kit/src/a.js"]);
  });

  it("updates and removes files in an unchanged install, keeping the user's extra files", () => {
    run(action);
    put(installed, "kit/node_modules/x/i.js", "mine");
    put(source, "SKILL.md", "v2");
    rmSync(join(source, "kit/src"), { recursive: true });
    put(source, "references/r.md", "r");
    run(action);
    expect(read("SKILL.md")).toBe("v2");
    expect(read("references/r.md")).toBe("r");
    expect(has("kit/src")).toBe(false);
    expect(read("kit/node_modules/x/i.js")).toBe("mine");
  });
});

describe("skill conflicts", () => {
  const conflicts = () => {
    const output = run("sync-agents", false);
    expect(output).toContain("Skill conflict:");
    expect(output).toContain("No changes made");
  };

  it.each([
    ["foreign file", () => put(installed, "SKILL.md", "theirs")],
    ["foreign directory", () => put(installed, "notes.md", "theirs")],
    ["symlinked skill directory", () => {
      mkdirSync(join(temp, "elsewhere"));
      mkdirSync(dirname(installed), { recursive: true });
      symlinkSync(join(temp, "elsewhere"), installed);
    }],
    ["symlinked subdirectory", () => {
      mkdirSync(join(temp, "elsewhere"));
      mkdirSync(installed, { recursive: true });
      symlinkSync(join(temp, "elsewhere"), join(installed, "kit"));
    }],
  ])("leaves a %s alone and writes nothing", (_, arrange) => {
    arrange();
    conflicts();
    expect(existsSync(join(config, "agents"))).toBe(false);
    expect(existsSync(join(temp, "elsewhere/src"))).toBe(false);
    expect(existsSync(join(temp, "elsewhere/SKILL.md"))).toBe(false);
  });

  it.each(["SKILL.md", "kit/src/a.js"])("preserves a user-modified %s, even once it left the source", path => {
    run("sync-agents");
    put(installed, path, "mine");
    conflicts();
    rmSync(join(source, "kit"), { recursive: true });
    conflicts();
    expect(read(path)).toBe("mine");
  });

  it("follows a file that became a directory", () => {
    run("sync-agents");
    rmSync(join(source, "kit/src/a.js"));
    put(source, "kit/src/a.js/index.js", "i");
    run("sync-agents");
    expect(read("kit/src/a.js/index.js")).toBe("i");
  });
});

describe("skill status and uninstall", () => {
  it("reports missing, ok and customized", () => {
    expect(run("status")).toContain("creative-web-development skill: MISSING");
    run("sync-agents");
    expect(run("status")).toContain("creative-web-development skill: OK");
    put(installed, "SKILL.md", "mine");
    expect(run("status")).toContain("creative-web-development skill: OUTDATED OR CUSTOMIZED");
  });

  it("removes only unchanged managed files", () => {
    run("sync-agents");
    put(installed, "SKILL.md", "mine");
    put(installed, "kit/dist/i.js", "built");
    run("uninstall");
    expect(read("SKILL.md")).toBe("mine");
    expect(read("kit/dist/i.js")).toBe("built");
    expect(has("kit/src")).toBe(false);
  });

  it("removes the whole directory when nothing was changed", () => {
    run("sync-agents");
    run("uninstall");
    expect(has("")).toBe(false);
  });
});

describe("renamed agents", () => {
  const renamed = [["jev-haiku", "jev-explorer"], ["jev-sonnet", "jev-builder"], ["jev-opus", "jev-architect"]];
  const sha = (text: string) => createHash("sha256").update(text).digest("hex");
  const agent = (name: string) => join(config, "agents", `${name}.md`);
  const manifestPath = () => join(config, "jev-router/install.json");
  const manifest = () => JSON.parse(readFileSync(manifestPath(), "utf8"));
  // What an install from before the rename left behind.
  const oldInstall = () => {
    for (const [old] of renamed) put(config, `agents/${old}.md`, `stock ${old}`);
    put(config, "jev-router/install.json", JSON.stringify({
      agents: Object.fromEntries(renamed.map(([old]) => [old, sha(`stock ${old}`)])),
    }));
  };

  it.each(["install", "update", "sync-agents"])("%s replaces unchanged old definitions", action => {
    oldInstall();
    run(action);
    for (const [old, name] of renamed) {
      expect(existsSync(agent(old!))).toBe(false);
      expect(existsSync(agent(name!))).toBe(true);
    }
    expect(Object.keys(manifest().agents).sort()).toEqual(
      ["jev-architect", "jev-builder", "jev-explorer", "jev-researcher", "jev-reviewer"]);
  });

  it("keeps and reports a modified one, and uninstall keeps it too", () => {
    oldInstall();
    put(config, "agents/jev-sonnet.md", "mine");
    expect(run("sync-agents")).toContain("Preserved modified agent: jev-sonnet");
    expect(readFileSync(agent("jev-sonnet"), "utf8")).toBe("mine");
    expect(existsSync(agent("jev-haiku"))).toBe(false);
    expect(run("uninstall")).toContain("Preserved modified agent: jev-sonnet");
    expect(readFileSync(agent("jev-sonnet"), "utf8")).toBe("mine");
    expect(existsSync(agent("jev-builder"))).toBe(false);
  });

  it("removes an unrecorded stock definition by its legacy hash", () => {
    // Byte-identical to jev-sonnet.md at 6a0e0c8; its hash is what install.sh recognises.
    const stock = readFileSync(new URL("legacy-jev-sonnet.md", import.meta.url), "utf8");
    put(config, "agents/jev-sonnet.md", stock);
    run("sync-agents");
    expect(existsSync(agent("jev-sonnet"))).toBe(false);
  });

  it("uninstall removes unchanged old definitions", () => {
    oldInstall();
    run("uninstall");
    for (const [old] of renamed) expect(existsSync(agent(old!))).toBe(false);
  });

  it("removes nothing when the upgrade hits a conflict", () => {
    oldInstall();
    put(config, "agents/jev-builder.md", "theirs");
    expect(run("sync-agents", false)).toContain("Agent conflict:");
    for (const [old] of renamed) expect(existsSync(agent(old!))).toBe(true);
  });
});
