import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { afterAll, describe, expect, it } from "vitest";

const root = fileURLToPath(new URL("..", import.meta.url));
const temp = mkdtempSync(join(tmpdir(), "jev-402-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));

// The inference provider answers 402 and every call is counted on disk.
const calls = join(temp, "calls.log");
const payment = join(temp, "payment.mjs");
writeFileSync(payment, `import { appendFileSync } from "node:fs";
globalThis.fetch = async () => { appendFileSync(${JSON.stringify(calls)}, "x"); return Response.json({ detail: "insufficient balance" }, { status: 402 }); };
`);

function hook(prompt: string): string {
  const output = execFileSync(join(root, "node_modules/.bin/tsx"), ["--import", pathToFileURL(payment).href, "bin/claude-hook.ts"], {
    cwd: root,
    input: JSON.stringify({ prompt, cwd: temp, session_id: "test" }),
    env: { ...process.env, HOME: temp, CLAUDE_CONFIG_DIR: temp, JEV_PROVIDER: "inference", INFERENCE_API_KEY: "test-key", JEV_CODEX_DISABLED: "0" },
    stdio: ["pipe", "pipe", "ignore"],
  }).toString();
  return JSON.parse(output).hookSpecificOutput.additionalContext;
}

describe("a provider that answers HTTP 402", () => {
  it("names the reason, then is skipped without a network call", () => {
    const first = hook("Implement a retry in the HTTP client");
    expect(first).toContain("(inference api HTTP 402)");
    expect(readFileSync(calls, "utf8")).toBe("x");

    const second = hook("Implement a retry in the HTTP client");
    expect(second).toContain("(inference api HTTP 402)");
    expect(readFileSync(calls, "utf8")).toBe("x");
  });

  it("tries again once ten minutes have passed", () => {
    const file = join(temp, "jev-router", "provider-blocks.json");
    expect(existsSync(file)).toBe(true);
    const blocks = JSON.parse(readFileSync(file, "utf8"));
    blocks.inference.until = Date.now() - 1;
    writeFileSync(file, JSON.stringify(blocks));
    hook("Implement a retry in the HTTP client");
    expect(readFileSync(calls, "utf8")).toBe("xx");
  });

  it("names the reason in the short policy of a question", () => {
    const policy = hook("What does the retry option do?");
    expect(policy).toContain("This turn is read-only");
    expect(policy).toContain("(inference api HTTP 402)");
    expect(policy).not.toContain("QA GATE");
    expect(policy).not.toContain("SELF-ROUTING");
  });
});
