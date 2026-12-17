import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { banKey, recordedBan, userBan } from "../src/claude-ban.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-ban-key-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
let runs = 0;
let config = "";

beforeEach(() => {
  config = join(temp, `config-${++runs}`);
  mkdirSync(join(config, "jev-router"), { recursive: true });
  vi.stubEnv("CLAUDE_CONFIG_DIR", config);
});
afterEach(() => vi.unstubAllEnvs());

const message = "Do not modify any files. Review the parser.";
const row = (prohibited: boolean | null) =>
  JSON.stringify({ event: "route", stage: "prompt", banKey: banKey("s", message), prohibited });
const log = (...rows: string[]) => writeFileSync(join(config, "jev-router", "events.jsonl"), rows.join("\n") + "\n");

describe("the recorded ban answer", () => {
  it("is the classifier's latest answer", () => {
    log(row(true), row(false));
    expect(recordedBan("s", message)).toBe(false);
  });

  it("is unknown when the latest submission of the same text went unanswered", () => {
    log(row(false), row(null));
    expect(recordedBan("s", message)).toBeUndefined();
    // So the regex decides, not the older clearance.
    expect(userBan("s", message)).toBe(true);
  });

  it("still finds an answer given after an unanswered submission", () => {
    log(row(null), row(false));
    expect(userBan("s", message)).toBe(false);
  });
});
