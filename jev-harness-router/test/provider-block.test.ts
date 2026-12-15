import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os, { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { providerGate } from "../src/provider-block.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-block-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
beforeEach(() => vi.stubEnv("CLAUDE_CONFIG_DIR", temp));
afterEach(() => vi.unstubAllEnvs());

describe("provider hold", () => {
  it("holds a fresh block but never past ten minutes", () => {
    mkdirSync(join(temp, "jev-router"), { recursive: true });
    const set = (until: number) => writeFileSync(join(temp, "jev-router", "provider-blocks.json"), JSON.stringify({ inference: { status: 402, until } }));
    set(Date.now() + 60_000);
    expect(providerGate.blocked("inference")).toBe(402);
    set(Date.now() + 3_600_000);
    expect(providerGate.blocked("inference")).toBeUndefined();
  });

  it("ends after ten minutes of uptime even when the wall clock was set back", () => {
    let uptime = 1000;
    const spy = vi.spyOn(os, "uptime").mockImplementation(() => uptime);
    const start = Date.now();
    vi.useFakeTimers({ now: start, toFake: ["Date"] });
    try {
      providerGate.block("inference", 402);
      expect(providerGate.blocked("inference")).toBe(402);
      // Clock set back 4 minutes, then 11 real minutes pass: the wall clock reads T+7.
      uptime += 11 * 60;
      vi.setSystemTime(start + 7 * 60_000);
      expect(providerGate.blocked("inference")).toBeUndefined();
      // A reboot resets uptime below the stored value.
      providerGate.block("inference", 402);
      uptime = 5;
      expect(providerGate.blocked("inference")).toBeUndefined();
    } finally {
      vi.useRealTimers();
      spy.mockRestore();
    }
  });
});
