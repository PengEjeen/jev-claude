import { spawnSync } from "node:child_process";
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { connectServers } from "../src/claude-agent-tools.ts";

/** install.sh writes into the Claude config directory only, never through a symlink out of it. */

const installer = fileURLToPath(new URL("../../install.sh", import.meta.url));
const repo = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-install-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

let runs = 0;
let config: string;
let outside: string;

beforeEach(() => {
  config = join(temp, `config-${++runs}`);
  outside = join(temp, `outside-${runs}`);
  mkdirSync(config, { recursive: true });
  mkdirSync(outside, { recursive: true });
  seedSendPolicy(config);
});

/** The SendMessage policy hook sync-agents requires, as the full install registers it. */
function seedSendPolicy(configDir: string) {
  mkdirSync(configDir, { recursive: true });
  const path = join(configDir, "settings.json");
  if (existsSync(path)) return;
  writeFileSync(path, JSON.stringify({ hooks: { PreToolUse: [{ matcher: "SendMessage", hooks: [{ type: "command", command: `cd ${repo} && exec node bin/board-send-policy.mjs` }] }] } }));
}

/** sync-agents and uninstall run only the embedded Python, against `configDir`. */
function install(action: "sync-agents" | "uninstall", configDir = config) {
  seedSendPolicy(configDir);
  const result = spawnSync("bash", [installer, action], {
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: configDir },
    encoding: "utf8",
    timeout: 20_000,
  });
  return { status: result.status, output: result.stdout + result.stderr };
}

/** Every entry under `directory`, so that "no changes" can be compared exactly. */
function snapshot(directory: string): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (dir: string, prefix: string) => {
    for (const name of readdirSync(dir).sort()) {
      const path = join(dir, name);
      const stat = lstatSync(path);
      if (stat.isSymbolicLink()) out[prefix + name] = "symlink";
      else if (stat.isDirectory()) { out[prefix + name] = "dir"; walk(path, `${prefix}${name}/`); }
      else out[prefix + name] = readFileSync(path, "utf8");
    }
  };
  walk(directory, "");
  return out;
}

describe("install.sh superpowers rule", () => {
  it("refuses to sync SendMessage agents without the policy hook, copying nothing", () => {
    rmSync(join(config, "settings.json"));
    const result = spawnSync("bash", [installer, "sync-agents"], {
      env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config }, encoding: "utf8", timeout: 20_000,
    });
    expect(result.status).not.toBe(0);
    expect(result.stdout + result.stderr).toContain("policy hook is not installed");
    expect(readdirSync(config)).toEqual([]);
  }, 30_000);

  it("installs the rule into a plain config directory", () => {
    const { status } = install("sync-agents");
    expect(status).toBe(0);
    expect(readFileSync(join(config, "rules/superpowers.md"), "utf8")).toContain("Superpowers");
  }, 30_000);

  it("uninstall removes the generated MCP builder definitions and keeps one the user wrote", () => {
    expect(install("sync-agents").status).toBe(0);
    process.env.CLAUDE_CONFIG_DIR = config;
    try { expect(connectServers(outside, ["mcp__pg"])).toEqual(["mcp__pg"]); }
    finally { delete process.env.CLAUDE_CONFIG_DIR; }
    const own = join(config, "agents/jev-builder-mcp__own.md");
    writeFileSync(own, "---\nname: jev-builder-mcp__own\n---\n");
    expect(install("uninstall").status).toBe(0);
    expect(existsSync(join(config, "agents/jev-builder-mcp__pg.md"))).toBe(false);
    expect(existsSync(own)).toBe(true);
  }, 30_000);

  it("refuses a rules directory that is a symlink, and changes nothing", () => {
    symlinkSync(outside, join(config, "rules"));
    const before = snapshot(config);
    const { status, output } = install("sync-agents");
    expect(status).not.toBe(0);
    expect(output).toContain("Rule conflict");
    expect(output).toContain("No changes made");
    expect(readdirSync(outside)).toEqual([]);
    expect(snapshot(config)).toEqual(before);
  }, 30_000);

  it("refuses a symlinked rules directory even when the rule there is current", () => {
    install("sync-agents", join(temp, `stock-${runs}`));
    writeFileSync(join(outside, "superpowers.md"), readFileSync(join(temp, `stock-${runs}`, "rules/superpowers.md")));
    symlinkSync(outside, join(config, "rules"));
    const before = snapshot(config);
    const { status, output } = install("sync-agents");
    expect(status).not.toBe(0);
    expect(output).toContain("Rule conflict");
    expect(snapshot(config)).toEqual(before);
  }, 30_000);

  it("refuses a rule file that is a symlink", () => {
    mkdirSync(join(config, "rules"));
    symlinkSync(join(outside, "superpowers.md"), join(config, "rules/superpowers.md"));
    const { status, output } = install("sync-agents");
    expect(status).not.toBe(0);
    expect(output).toContain("Rule conflict");
    expect(existsSync(join(outside, "superpowers.md"))).toBe(false);
  }, 30_000);

  it("accepts a config directory that is itself a symlink", () => {
    const link = join(temp, `link-${runs}`);
    symlinkSync(config, link);
    expect(install("sync-agents", link).status).toBe(0);
    expect(existsSync(join(config, "rules/superpowers.md"))).toBe(true);
  }, 30_000);

  it("does not delete through a rules directory that became a symlink, and changes nothing", () => {
    expect(install("sync-agents").status).toBe(0);
    const rule = readFileSync(join(config, "rules/superpowers.md"));
    rmSync(join(config, "rules"), { recursive: true });
    writeFileSync(join(outside, "superpowers.md"), rule);
    symlinkSync(outside, join(config, "rules"));
    const before = snapshot(config);
    const { status, output } = install("uninstall");
    expect(status).not.toBe(0);
    expect(output).toContain("No changes made");
    expect(readFileSync(join(outside, "superpowers.md"))).toEqual(rule);
    expect(snapshot(config)).toEqual(before);
  }, 30_000);

  it("removes its own rule on uninstall", () => {
    expect(install("sync-agents").status).toBe(0);
    expect(install("uninstall").status).toBe(0);
    expect(existsSync(join(config, "rules/superpowers.md"))).toBe(false);
  }, 30_000);
});

/**
 * Runs the Python embedded in install.sh, swapping `<config>/rules` for a symlink to `outside`
 * on its first file copy: after its checks, before it touches the rule.
 */
function installWithSwap(action: "sync-agents" | "uninstall") {
  seedSendPolicy(config);
  const source = readFileSync(installer, "utf8");
  const embedded = source.slice(source.indexOf("<<'PY'\n") + "<<'PY'\n".length, source.lastIndexOf("\nPY\n"));
  const script = join(temp, `embedded-${runs}.py`);
  const wrapper = join(temp, `swap-${runs}.py`);
  writeFileSync(script, embedded);
  writeFileSync(wrapper, `import os, runpy, shutil, sys
script, root, action, config, outside = sys.argv[1:6]
real = shutil.copy2
def swap(*args, **kwargs):
    rules = os.path.join(config, "rules")
    if not os.path.islink(rules):
        if os.path.isdir(rules):
            os.rename(rules, rules + ".old")
        os.symlink(outside, rules)
    return real(*args, **kwargs)
shutil.copy2 = swap
sys.argv = [script, root, action]
runpy.run_path(script, run_name="__main__")
`);
  const result = spawnSync("python3", [wrapper, script, repo, action, config, outside], {
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config },
    encoding: "utf8",
    timeout: 20_000,
  });
  return { status: result.status, output: result.stdout + result.stderr };
}

describe("install.sh superpowers rule, when the rules directory is swapped after the checks", () => {
  it("does not write through a rules directory created as a symlink", () => {
    installWithSwap("sync-agents");
    expect(readdirSync(outside)).toEqual([]);
  }, 30_000);

  it("does not write through an existing rules directory replaced by a symlink", () => {
    mkdirSync(join(config, "rules"));
    installWithSwap("sync-agents");
    expect(readdirSync(outside)).toEqual([]);
  }, 30_000);

  it("fails when the rule written is not the file at the intended path", () => {
    mkdirSync(join(config, "rules"));
    const { status, output } = installWithSwap("sync-agents");
    expect(status).not.toBe(0);
    expect(output).toContain("Rule conflict");
    expect(existsSync(join(config, "jev-router/install.json"))).toBe(false);
  }, 30_000);

  /** A finished install with one agent removed, so that the next run copies it (and swaps). */
  function installedWithCurrentRule() {
    expect(install("sync-agents").status).toBe(0);
    rmSync(join(config, "agents/jev-explorer.md"));
    return readFileSync(join(config, "rules/superpowers.md"));
  }

  it("fails when an already-current rule is no longer at the intended path", () => {
    installedWithCurrentRule();
    const { status, output } = installWithSwap("sync-agents");
    expect(status).not.toBe(0);
    expect(output).toContain("Rule conflict");
    expect(output).not.toContain("Current rule: superpowers");
    expect(readdirSync(outside)).toEqual([]);
  }, 30_000);

  it("fails when an already-current rule was swapped for an identical copy elsewhere", () => {
    writeFileSync(join(outside, "superpowers.md"), installedWithCurrentRule());
    const { status, output } = installWithSwap("sync-agents");
    expect(status).not.toBe(0);
    expect(output).toContain("Rule conflict");
    expect(output).not.toContain("Current rule: superpowers");
  }, 30_000);

  it("still reports an already-current rule when nothing was swapped", () => {
    installedWithCurrentRule();
    const { status, output } = install("sync-agents");
    expect(status).toBe(0);
    expect(output).toContain("Current rule: superpowers");
  }, 30_000);

  it("does not delete through a rules directory replaced by a symlink", () => {
    expect(install("sync-agents").status).toBe(0);
    const rule = readFileSync(join(config, "rules/superpowers.md"));
    writeFileSync(join(outside, "superpowers.md"), rule);
    // Uninstall backs up the settings first, which is the copy that swaps the directory.
    writeFileSync(join(config, "settings.json"), "{}\n");
    installWithSwap("uninstall");
    expect(readFileSync(join(outside, "superpowers.md"))).toEqual(rule);
  }, 30_000);
});

/**
 * A copy of install.sh in a throwaway checkout, run as `install` with stub `node`, `npm` and,
 * optionally, `claude` on PATH, so that neither the real checkout nor the real CLI is touched.
 */
function fakeInstall(claude: "missing" | "ok" | "fail", env: Record<string, string> = {}) {
  const base = join(temp, `checkout-${runs}`);
  const fake = join(base, "jev-harness-router");
  const stubs = join(temp, `stubs-${runs}`);
  const calls = join(temp, `claude-calls-${runs}`);
  for (const dir of ["bin", ".claude/agents", "rules", "node_modules"]) mkdirSync(join(fake, dir), { recursive: true });
  mkdirSync(stubs);
  writeFileSync(join(base, "install.sh"), readFileSync(installer));
  mkdirSync(join(base, "skills/creative-web-development"), { recursive: true });
  writeFileSync(join(base, "skills/creative-web-development/SKILL.md"), "skill\n");
  writeFileSync(join(fake, "package.json"), "{}\n");
  writeFileSync(join(fake, ".env"), "INFERENCE_API_KEY=test\n");
  for (const script of ["claude-hook.ts", "claude-fork.ts", "claude-result.ts", "claude-handoff.ts", "board-post-tool.mjs", "board-send-policy.mjs", "claude-checkpoint.ts", "test-guard.mjs"]) writeFileSync(join(fake, "bin", script), "");
  for (const name of ["jev-explorer", "jev-builder", "jev-architect", "jev-researcher", "jev-reviewer"]) {
    writeFileSync(join(fake, ".claude/agents", `${name}.md`), readFileSync(join(repo, ".claude/agents", `${name}.md`)));
  }
  writeFileSync(join(fake, "rules/superpowers.md"), readFileSync(join(repo, "rules/superpowers.md")));
  const stub = (name: string, body: string) => writeFileSync(join(stubs, name), `#!/bin/sh\n${body}\n`, { mode: 0o755 });
  stub("node", "exit 0");
  stub("npm", "exit 0");
  if (claude !== "missing") {
    stub("claude", `echo "$*" >> ${JSON.stringify(calls)}
case "$*" in
  "plugin list --json") echo "[]" ;;
  *) exit ${claude === "fail" ? 1 : 0} ;;
esac`);
  }
  const result = spawnSync("bash", [join(base, "install.sh"), "install"], {
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config, PATH: `${stubs}:/usr/bin:/bin`, JEV_SUPERPOWERS: "1", JEV_PONYTAIL: "0", ...env },
    encoding: "utf8",
    timeout: 20_000,
  });
  return {
    status: result.status,
    output: result.stdout + result.stderr,
    claudeCalls: existsSync(calls) ? readFileSync(calls, "utf8") : "",
  };
}

describe("install.sh install", () => {
  it("checks for a rule conflict before installing the plugin, and changes nothing", () => {
    symlinkSync(outside, join(config, "rules"));
    const before = snapshot(config);
    const { status, output, claudeCalls } = fakeInstall("ok");
    expect(status).not.toBe(0);
    expect(output).toContain("Rule conflict");
    expect(output).toContain("No changes made");
    expect(claudeCalls).toBe("");
    expect(snapshot(config)).toEqual(before);
  }, 30_000);

  it("reports a missing Claude CLI in the final summary", () => {
    const { status, output } = fakeInstall("missing");
    expect(status).toBe(0);
    const summary = output.slice(output.indexOf("=== JEV Global Installation Complete ==="));
    expect(summary).toMatch(/Superpowers plugin: not installed/);
  }, 30_000);

  it("reports a failed plugin install in the final summary", () => {
    const { status, output } = fakeInstall("fail");
    expect(status).toBe(0);
    const summary = output.slice(output.indexOf("=== JEV Global Installation Complete ==="));
    expect(summary).toMatch(/Superpowers plugin: not installed/);
  }, 30_000);

  it("says nothing about the plugin when JEV_SUPERPOWERS=0", () => {
    const { status, output, claudeCalls } = fakeInstall("ok", { JEV_SUPERPOWERS: "0" });
    expect(status).toBe(0);
    expect(output).not.toMatch(/superpowers@|Superpowers plugin/);
    expect(claudeCalls).toBe("");
  }, 30_000);

  it("registers the Skill result hook, and uninstall removes it", () => {
    expect(fakeInstall("ok").status).toBe(0);
    const skillGroups = () => {
      const settings = JSON.parse(readFileSync(join(config, "settings.json"), "utf8"));
      return (settings.hooks?.PostToolUse ?? []).filter(
        (group: { matcher?: string; hooks: { command: string }[] }) =>
          group.matcher === "Skill" && group.hooks.some((hook) => hook.command.includes("bin/claude-result.ts")),
      );
    };
    expect(skillGroups()).toHaveLength(1);
    const result = spawnSync("bash", [join(temp, `checkout-${runs}`, "install.sh"), "uninstall"], {
      env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config },
      encoding: "utf8",
      timeout: 20_000,
    });
    expect(result.status).toBe(0);
    expect(skillGroups()).toHaveLength(0);
  }, 30_000);

  it("registers the board hooks, upgrades the old jev-.* group in place, and uninstall removes them", () => {
    const settingsPath = join(config, "settings.json");
    const old = { hooks: { SubagentStart: [{ matcher: "jev-.*", hooks: [{ type: "command", command: `cd ${join(temp, `checkout-${runs}`, "jev-harness-router")} && exec ./node_modules/.bin/tsx bin/claude-handoff.ts` }] }] } };
    writeFileSync(settingsPath, JSON.stringify(old));
    expect(fakeInstall("ok").status).toBe(0);
    const hooks = () => JSON.parse(readFileSync(settingsPath, "utf8")).hooks ?? {};
    const find = (event: string, file: string) => (hooks()[event] ?? []).filter(
      (group: { hooks: { command: string }[] }) => group.hooks.some(hook => hook.command.includes(`bin/${file}`)));
    const start = find("SubagentStart", "claude-handoff.ts");
    expect(start).toHaveLength(1);
    expect(start[0].matcher).toBeUndefined();
    const post = find("PostToolUse", "board-post-tool.mjs");
    expect(post).toHaveLength(1);
    expect(post[0].matcher).toBeUndefined();
    expect(post[0].hooks[0].command).toContain("exec node bin/board-post-tool.mjs");
    const send = find("PreToolUse", "board-send-policy.mjs");
    expect(send).toHaveLength(1);
    expect(send[0].matcher).toBe("SendMessage");
    expect(send[0].hooks[0].command).toContain("exec node bin/board-send-policy.mjs");
    const result = spawnSync("bash", [join(temp, `checkout-${runs}`, "install.sh"), "uninstall"], {
      env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config }, encoding: "utf8", timeout: 20_000,
    });
    expect(result.status).toBe(0);
    expect(find("SubagentStart", "claude-handoff.ts")).toHaveLength(0);
    expect(find("PostToolUse", "board-post-tool.mjs")).toHaveLength(0);
    expect(find("PreToolUse", "board-send-policy.mjs")).toHaveLength(0);
  }, 30_000);

  it("registers the first-edit checkpoint with a short timeout and the result hook for Workflow, uninstall removes them", () => {
    expect(fakeInstall("ok").status).toBe(0);
    const groups = (event: string, file: string): { matcher?: string; hooks: { command: string; timeout: number }[] }[] =>
      (JSON.parse(readFileSync(join(config, "settings.json"), "utf8")).hooks?.[event] ?? [])
        .filter((g: { hooks: { command: string }[] }) => g.hooks.some(h => h.command.includes(`bin/${file}`)));
    const check = groups("PreToolUse", "claude-checkpoint.ts");
    expect(check).toHaveLength(1);
    expect(check[0]?.matcher).toBe("Edit|Write|NotebookEdit");
    expect(check[0]?.hooks[0]?.timeout).toBe(5);
    expect(groups("PostToolUse", "claude-result.ts").map(g => g.matcher)).toContain("Agent|Task|Workflow");
    const result = spawnSync("bash", [join(temp, `checkout-${runs}`, "install.sh"), "uninstall"], {
      env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config }, encoding: "utf8", timeout: 20_000,
    });
    expect(result.status).toBe(0);
    expect(groups("PreToolUse", "claude-checkpoint.ts")).toHaveLength(0);
  }, 30_000);
});

describe("install.sh test guard", () => {
  it("registers it before Bash and after Bash and edits, reports it, and uninstall removes it", () => {
    expect(fakeInstall("ok").status).toBe(0);
    const groups = (): { event: string; matcher?: string; command: string; timeout: number }[] =>
      Object.entries(JSON.parse(readFileSync(join(config, "settings.json"), "utf8")).hooks ?? {}).flatMap(([event, list]) =>
        (list as { matcher?: string; hooks: { command: string; timeout: number }[] }[]).flatMap(g => g.hooks
          .filter(h => h.command.includes("bin/test-guard.mjs")).map(h => ({ event, matcher: g.matcher!, command: h.command, timeout: h.timeout }))));
    expect(groups()).toMatchObject([
      { event: "PreToolUse", matcher: "Bash", timeout: 5 },
      { event: "PostToolUse", matcher: "Bash|Edit|Write|NotebookEdit", timeout: 5 },
    ]);
    expect(groups()[0]!.command).toContain("exec node bin/test-guard.mjs");
    const run = (action: string) => spawnSync("bash", [join(temp, `checkout-${runs}`, "install.sh"), action], {
      env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config }, encoding: "utf8", timeout: 20_000,
    });
    const status = run("status").stdout;
    expect(status).toContain("PreToolUse (Bash): OK");
    expect(status).toContain("PostToolUse (Bash|Edit|Write|NotebookEdit): OK");
    expect(run("uninstall").status).toBe(0);
    expect(groups()).toEqual([]);
  }, 30_000);
});

describe("install.sh default settings", () => {
  const path = () => join(config, "settings.json");
  const read = () => JSON.parse(readFileSync(path(), "utf8"));
  const runCopy = (action: string) => spawnSync("bash", [join(temp, `checkout-${runs}`, "install.sh"), action], {
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config }, encoding: "utf8", timeout: 20_000,
  });

  it("turns Codex QA off and lets Workflow run without asking; uninstall takes back only that", () => {
    writeFileSync(path(), JSON.stringify({ model: "m", env: { MINE: "x" }, permissions: { allow: ["Bash(ls:*)"], deny: ["WebFetch"] } }));
    expect(fakeInstall("ok").status).toBe(0);
    expect(read()).toMatchObject({
      model: "m", enableWorkflows: true, env: { MINE: "x", JEV_CODEX_DISABLED: "1" },
      permissions: { allow: ["Bash(ls:*)", "Workflow"], deny: ["WebFetch"] },
    });
    const status = runCopy("status").stdout;
    expect(status).toContain("setting env.JEV_CODEX_DISABLED: OK");
    expect(status).toContain("setting permissions.allow Workflow: OK");
    expect(status).toContain("setting enableWorkflows: OK");
    // sync-agents rewrites the manifest and must not forget what install added.
    expect(runCopy("sync-agents").status).toBe(0);
    expect(runCopy("uninstall").status).toBe(0);
    expect(read()).toEqual({ model: "m", hooks: {}, env: { MINE: "x" }, permissions: { allow: ["Bash(ls:*)"], deny: ["WebFetch"] } });
  }, 30_000);

  it("keeps the user's own choices on install and on uninstall", () => {
    const mine = { enableWorkflows: false, env: { JEV_CODEX_DISABLED: "0" }, permissions: { allow: ["Workflow"] } };
    writeFileSync(path(), JSON.stringify(mine));
    expect(fakeInstall("ok").status).toBe(0);
    expect(read()).toMatchObject(mine);
    expect(runCopy("status").stdout).toContain("setting env.JEV_CODEX_DISABLED: CUSTOMIZED");
    expect(runCopy("uninstall").status).toBe(0);
    expect(read()).toEqual({ ...mine, hooks: {} });
  }, 30_000);

  it("keeps a value the user changed after the install, and leaves no empty blocks behind", () => {
    expect(fakeInstall("ok").status).toBe(0);
    const changed = read();
    changed.env.JEV_CODEX_DISABLED = "0";
    writeFileSync(path(), JSON.stringify(changed));
    expect(runCopy("uninstall").status).toBe(0);
    expect(read().env).toEqual({ JEV_CODEX_DISABLED: "0" });
    expect(read()).not.toHaveProperty("permissions");
    expect(read()).not.toHaveProperty("enableWorkflows");
  }, 30_000);

  it("remembers what it added across a second install", () => {
    expect(fakeInstall("ok").status).toBe(0);
    const stubs = join(temp, `stubs-${runs}`);
    const again = spawnSync("bash", [join(temp, `checkout-${runs}`, "install.sh"), "install"], {
      env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config, PATH: `${stubs}:/usr/bin:/bin`, JEV_PONYTAIL: "0" }, encoding: "utf8", timeout: 20_000,
    });
    expect(again.status).toBe(0);
    expect(read().permissions.allow).toEqual(["Workflow"]);
    expect(runCopy("uninstall").status).toBe(0);
    expect(read()).not.toHaveProperty("env");
    expect(read()).not.toHaveProperty("permissions");
  }, 30_000);
});

describe("saved workflows", () => {
  it("installs with a backup of a differing file, and uninstall removes only the untouched copy", () => {
    const target = join(config, "workflows", "jev-fanout.js");
    mkdirSync(join(config, "workflows"));
    writeFileSync(target, "// mine");
    expect(install("sync-agents").status).toBe(0);
    // The installed copy also carries a catalog snapshot; everything else must equal the repo file.
    const noCatalog = (t: string) => t.replace(/\/\/ <jev-catalog:begin>[\s\S]*?\/\/ <jev-catalog:end>/, "");
    expect(noCatalog(readFileSync(target, "utf8"))).toBe(noCatalog(readFileSync(join(repo, "workflows", "jev-fanout.js"), "utf8")));
    expect(readdirSync(join(config, "workflows")).some(n => n.startsWith("jev-fanout.js.jev-backup-"))).toBe(true);
    expect(install("uninstall").status).toBe(0);
    expect(existsSync(target)).toBe(false);
    writeFileSync(target, "// edited");
    install("uninstall");
    expect(readFileSync(target, "utf8")).toBe("// edited");
  }, 30_000);
});
