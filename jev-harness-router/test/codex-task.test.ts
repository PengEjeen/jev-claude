import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, describe, expect, it } from "vitest";

const script = fileURLToPath(new URL("../bin/codex-task.sh", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-codex-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

// A codex that records its instruction and answers with the reply it is given.
const fake = join(temp, "bin");
mkdirSync(fake);
writeFileSync(join(fake, "codex"), `#!/usr/bin/env bash
out=; while [[ $# -gt 1 ]]; do [[ $1 == --output-last-message ]] && out=$2; shift; done
printf '%s' "$1" > "$FAKE_ARGS"
printf '%s\\n' "$FAKE_REPLY" > "$out"
`);
chmodSync(join(fake, "codex"), 0o755);

function verify(reply: string) {
  const result = spawnSync("bash", [script, "verify"], {
    input: "task", encoding: "utf8", timeout: 20_000,
    env: { ...process.env, JEV_CODEX_DISABLED: "0", PATH: `${fake}:${process.env.PATH}`, CLAUDE_CONFIG_DIR: temp, FAKE_ARGS: join(temp, "args"), FAKE_REPLY: reply },
  });
  return { status: result.status, instruction: readFileSync(join(temp, "args"), "utf8") };
}

describe("codex-task.sh verify", () => {
  it("makes Codex say whether it ran the tests, just before the verdict", () => {
    expect(verify("x\nTESTS: ran\nVERDICT: PASS").instruction).toMatch(/`TESTS: ran` or `TESTS: not run \(<reason>\)`/);
  });

  it("still takes the last non-empty line as the verdict", () => {
    expect(verify("TESTS: ran\nVERDICT: PASS\n\n").status).toBe(0);
    expect(verify("TESTS: not run (read-only)\nVERDICT: FAIL").status).toBe(3);
    expect(verify("VERDICT: PASS\nTESTS: ran").status).toBe(4);
  });
});
