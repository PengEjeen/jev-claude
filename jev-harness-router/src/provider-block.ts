import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import { join } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";
import type { ProviderGate } from "./jev.ts";

const HOLD_MS = 10 * 60 * 1000;
const directory = () => join(claudeConfigDir(), "jev-router");
type Holds = Record<string, { status?: number; until?: number; uptime?: number } | undefined>;

function read(): Holds {
  try { return JSON.parse(readFileSync(join(directory(), "provider-blocks.json"), "utf8")) as Holds; }
  catch { return {}; }
}

/** Providers that refused our credentials stay on hold for ten minutes, in the JEV log directory. */
export const providerGate: ProviderGate = {
  blocked: (provider) => {
    const hold = read()[provider];
    // System uptime is monotonic across processes, so a clock set back cannot stretch the hold; a reboot ends it.
    const elapsed = typeof hold?.uptime === "number" ? (os.uptime() - hold.uptime) * 1000 : 0;
    return typeof hold?.status === "number" && typeof hold.until === "number" && hold.until > Date.now() && hold.until - Date.now() <= HOLD_MS
      && elapsed >= 0 && elapsed < HOLD_MS ? hold.status : undefined;
  },
  block: (provider, status) => {
    try {
      mkdirSync(directory(), { recursive: true, mode: 0o700 });
      writeFileSync(join(directory(), "provider-blocks.json"),
        JSON.stringify({ ...read(), [provider]: { status, until: Date.now() + HOLD_MS, uptime: os.uptime() } }), { mode: 0o600 });
    } catch {
      // Without the file the provider is simply asked again next turn.
    }
  },
};
