import { execFileSync, spawnSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

const installer = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "install.sh");
let temp: string, base: string, router: string;

beforeEach(() => {
  temp = mkdtempSync(join(tmpdir(), "jev-skip-"));
  base = join(temp, "checkout");
  router = join(base, "jev-harness-router");
  mkdirSync(join(router, "node_modules"), { recursive: true });
  mkdirSync(join(temp, "stubs"));
  writeFileSync(join(base, "install.sh"), readFileSync(installer));
  writeFileSync(join(router, "package.json"), "{}\n");
  writeFileSync(join(router, ".gitignore"), ".env\nnode_modules\n");
  writeFileSync(join(router, ".env"), "INFERENCE_API_KEY=test\n");
  const stub = (name: string, body: string) => writeFileSync(join(temp, "stubs", name), `#!/bin/sh\n${body}\n`, { mode: 0o755 });
  stub("node", "exit 0");
  stub("npm", `echo "$*" >> "${temp}/npm-calls"\n[ "$1" != test ] || [ ! -f "${temp}/fail" ]`);
  execFileSync("git", ["init", "-q", base]);
});
afterEach(() => rmSync(temp, { recursive: true, force: true }));

/** Runs `install.sh install` (it stops later, in the stubbed-out rest) and says whether the suite ran. */
function install(env: Record<string, string> = {}) {
  const log = join(temp, "npm-calls");
  rmSync(log, { force: true });
  const { JEV_FORCE_TESTS: _, XDG_CACHE_HOME: __, ...inherited } = process.env;
  const result = spawnSync("bash", [join(base, "install.sh"), "install"], {
    env: { ...inherited, HOME: temp, CLAUDE_CONFIG_DIR: join(temp, "config"), PATH: `${join(temp, "stubs")}:/usr/bin:/bin`, JEV_SUPERPOWERS: "0", JEV_PONYTAIL: "0", ...env },
    encoding: "utf8",
    timeout: 20_000,
  });
  const ran = existsSync(log) && /^test$/m.test(readFileSync(log, "utf8"));
  return { ran, output: result.stdout };
}

describe("install.sh test run", () => {
  it("skips the suite only for content that already passed it", () => {
    expect(install().ran).toBe(true);
    const second = install();
    expect(second.ran).toBe(false);
    expect(second.output).toContain("Tests skipped");
    appendFileSync(join(router, ".env"), "X=1\n"); // ignored
    expect(install().ran).toBe(false);
    expect(install({ JEV_FORCE_TESTS: "1" }).ran).toBe(true);
    writeFileSync(join(router, "new.ts"), "x\n"); // untracked
    expect(install().ran).toBe(true);
    expect(install().ran).toBe(false);
    appendFileSync(join(router, "new.ts"), "y\n");
    expect(install().ran).toBe(true);
  }, 30_000);
  it("records nothing for a failed run", () => {
    expect(install().ran).toBe(true);
    writeFileSync(join(temp, "fail"), "");
    expect(install({ JEV_FORCE_TESTS: "1" }).ran).toBe(true);
    expect(install().ran).toBe(true);
  }, 30_000);
  it("runs the suite every time without git", () => {
    rmSync(join(base, ".git"), { recursive: true, force: true });
    expect(install().ran).toBe(true);
    expect(install().ran).toBe(true);
  }, 30_000);
});
