import { createHash } from "node:crypto";
import { mkdirSync, readdirSync, statSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";

export const ROUTING_MARKER = "[JEV SUBTASK ROUTING]";
const CLAIM_TTL = 10 * 60 * 1000;

export function claimFork(sessionId: string, toolUseId: unknown): boolean {
  if (typeof toolUseId !== "string" || !toolUseId) return true;
  const directory = join(claudeConfigDir(), "jev-router", "fork-claims");
  const name = createHash("sha256").update(sessionId + "\0" + toolUseId).digest("hex");
  try {
    mkdirSync(directory, { recursive: true, mode: 0o700 });
    for (const file of readdirSync(directory).filter(file => /^[a-f0-9]{64}$/.test(file)).slice(0, 128)) {
      try {
        const path = join(directory, file);
        if (Date.now() - statSync(path).mtimeMs > CLAIM_TTL) unlinkSync(path);
      } catch { /* A concurrent hook may have pruned this claim. */ }
    }
    writeFileSync(join(directory, name), "", { flag: "wx", mode: 0o600 });
    return true;
  } catch (error) {
    return (error as NodeJS.ErrnoException).code !== "EEXIST";
  }
}
