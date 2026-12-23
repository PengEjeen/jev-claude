import { spawnSync } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, beforeEach, describe, expect, it } from "vitest";

/** install.sh installs, reports and removes the jev-gate mod (a plugin in mod/ served by a local marketplace). */

const installer = fileURLToPath(new URL("../../install.sh", import.meta.url));
const repo = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const temp = mkdtempSync(join(tmpdir(), "jev-mod-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

// A fake `claude` that records plugin state in files, so the logic needs no real CLI.
const shim = `#!/usr/bin/env bash
S="$FAKE_STATE"; mkdir -p "$S"; echo "$*" >> "$S/log"
case "$*" in
  "plugin marketplace add "*) [[ -z "$FAKE_FAIL" ]] || exit 1; echo "$4" > "$S/market" ;;
  "plugin marketplace list"*) if [[ -f "$S/market" ]]; then echo "[{\\"name\\":\\"jev-local\\",\\"path\\":\\"$(cat "$S/market")\\"}]"; else echo "[]"; fi ;;
  "plugin install "*) touch "$S/plugin" ;;
  "plugin list"*) if [[ -f "$S/plugin" ]]; then echo "[{\\"id\\":\\"jev-gate@jev-local\\",\\"enabled\\":$([[ -f "$S/off" ]] && echo false || echo true)}]"; else echo "[]"; fi ;;
  "plugin uninstall "*) rm -f "$S/plugin" ;;
  "plugin marketplace remove "*) rm -f "$S/market" ;;
esac
`;

let runs = 0;
let config: string;
let state: string;
let bin: string;

beforeEach(() => {
  runs += 1;
  config = join(temp, `config-${runs}`);
  state = join(temp, `state-${runs}`);
  bin = join(temp, `bin-${runs}`);
  mkdirSync(config, { recursive: true });
  mkdirSync(bin, { recursive: true });
  writeFileSync(join(bin, "claude"), shim);
  chmodSync(join(bin, "claude"), 0o755);
});

function run(action: string, extra: Record<string, string> = {}, path = `${bin}:${process.env.PATH}`) {
  const result = spawnSync("bash", [installer, action], {
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config, FAKE_STATE: state, PATH: path, ...extra },
    encoding: "utf8",
    timeout: 60_000,
  });
  return { status: result.status, output: result.stdout + result.stderr };
}
const log = () => (existsSync(join(state, "log")) ? readFileSync(join(state, "log"), "utf8") : "");
const rootFile = () => join(config, "jev-router", "repo-root");

describe("install.sh mod", () => {
  it("adds the marketplace and plugin and writes repo-root", () => {
    const { status, output } = run("mod");
    expect(status).toBe(0);
    expect(output).toContain("Added marketplace: jev-local");
    expect(output).toContain("Installed mod: jev-gate@jev-local");
    expect(readFileSync(rootFile(), "utf8")).toBe(`${repo}\n`);
    expect(statSync(rootFile()).mode & 0o777).toBe(0o644);
    expect(log()).toContain(`plugin marketplace add ${repo}/mod --scope user`);
    expect(log()).toContain("plugin install jev-gate@jev-local --scope user");
  });

  it("a second install changes nothing and says so", () => {
    run("mod");
    const before = log().split("\n").filter((l) => /add|install /.test(l)).length;
    const { output } = run("mod");
    expect(output).toContain("Current mod: jev-gate@jev-local");
    expect(log().split("\n").filter((l) => /add|install /.test(l)).length).toBe(before);
  });

  it("JEV_INSTALL_MOD=0 skips everything", () => {
    const { status, output } = run("mod", { JEV_INSTALL_MOD: "0" });
    expect(status).toBe(0);
    expect(output).toContain("skipped");
    expect(log()).toBe("");
    expect(existsSync(rootFile())).toBe(false);
  });

  it("a missing CLI or a failing command only warns", () => {
    const noClaude = run("mod", {}, "/usr/bin:/bin");
    expect(noClaude.status).toBe(0);
    expect(noClaude.output).toContain("warning: Claude CLI not found");
    const failing = run("mod", { FAKE_FAIL: "1" });
    expect(failing.status).toBe(0);
    expect(failing.output).toContain("warning: could not add marketplace");
    expect(existsSync(rootFile())).toBe(false);
  });

  it("status reports installed, disabled and missing, with the repo-root path", () => {
    expect(run("status").output).toContain("jev-gate mod: MISSING");
    run("mod");
    const ok = run("status").output;
    expect(ok).toContain("jev-gate mod: OK");
    expect(ok).toContain(`jev-gate repo-root: ${repo}`);
    writeFileSync(join(state, "off"), "");
    expect(run("status").output).toContain("jev-gate mod: DISABLED");
  });

  it("uninstall removes the plugin, marketplace and repo-root, and leaves another marketplace alone", () => {
    run("mod");
    const { status, output } = run("uninstall");
    expect(status).toBe(0);
    expect(output).toContain("Removed mod: jev-gate@jev-local");
    expect(output).toContain("Removed marketplace: jev-local");
    expect(existsSync(rootFile())).toBe(false);
    expect(existsSync(join(state, "plugin")) || existsSync(join(state, "market"))).toBe(false);

    // A marketplace of that name that points elsewhere is not ours: untouched.
    mkdirSync(state, { recursive: true });
    writeFileSync(join(state, "market"), "/somewhere/else\n");
    writeFileSync(join(state, "plugin"), "");
    run("uninstall");
    expect(existsSync(join(state, "market"))).toBe(true);
    expect(existsSync(join(state, "plugin"))).toBe(true);
  });
});

const realClaude = spawnSync("bash", ["-c", "command -v claude"], { encoding: "utf8" }).stdout.trim();
describe.skipIf(!realClaude)("install.sh mod with the real claude CLI", () => {
  it("installs jev-gate enabled, then removes it", () => {
    const env = { PATH: process.env.PATH! };
    expect(run("mod", env).output).toContain("Installed mod: jev-gate@jev-local");
    const list = spawnSync("claude", ["plugin", "list", "--json"], { env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: config }, encoding: "utf8", timeout: 30_000 });
    const gate = JSON.parse(list.stdout).find((p: { id: string }) => p.id === "jev-gate@jev-local");
    expect(gate?.enabled).toBe(true);
    const settings = JSON.parse(readFileSync(join(config, "settings.json"), "utf8"));
    expect(settings.enabledPlugins["jev-gate@jev-local"]).toBe(true);
    expect(settings.extraKnownMarketplaces["jev-local"].source.path).toBe(`${repo}/mod`);
    expect(run("uninstall", env).output).toContain("Removed mod: jev-gate@jev-local");
  }, 60_000);
});

describe("mod register finds the checkout", () => {
  const gate = async (files: Record<string, string>) => {
    // @ts-expect-error plain JavaScript module without types
    const { register } = await import("../mod/hooks/register.js");
    let handler!: (a: unknown, e: unknown, n: (e: unknown) => unknown) => Promise<unknown>;
    register((_: string, h: typeof handler) => { handler = h; });
    const calls: string[][] = [];
    const api = {
      env: { get: async (k: string) => (k === "CLAUDE_CONFIG_DIR" ? "/cfg" : undefined) },
      fs: { exists: async (p: string) => p in files, read: async (p: string) => files[p] },
      process: { run: async (argv: string[]) => { calls.push(argv); return { exitCode: 0, stdout: '{"action":"pass"}' }; } },
    };
    await handler(api, { text: "build it" }, (e) => e);
    return calls;
  };

  it("uses the path in <config>/jev-router/repo-root, not the module location", async () => {
    const calls = await gate({ "/cfg/jev-router/repo-root": "/some/checkout\n", "/some/checkout/node_modules/.bin/tsx": "", "/some/checkout/bin/claude-gate.ts": "" });
    expect(calls[0]?.slice(0, 4)).toEqual(["timeout", "5", "/some/checkout/node_modules/.bin/tsx", "/some/checkout/bin/claude-gate.ts"]);
  });

  it("passes through when the recorded checkout has no tsx", async () => {
    expect(await gate({ "/cfg/jev-router/repo-root": "/gone\n" })).toEqual([]);
  });

  it("falls back to the module location without the file", async () => {
    expect((await gate({ [`${repo}/node_modules/.bin/tsx`]: "", [`${repo}/bin/claude-gate.ts`]: "" }))[0]?.[2]).toBe(`${repo}/node_modules/.bin/tsx`);
  });
});
