import { createHash } from "node:crypto";
import { join } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";
import { hardBan, userText } from "./claude-intent.ts";
import { linesBackwards } from "./lines-backwards.ts";
import { readTurn, validId } from "./claude-turn.ts";

const MAX_SCAN_BYTES = 16 * 1024 * 1024;

/**
 * Names a user message in the event log without storing its text. The prompt hook records its
 * classifier's ban answer under this name, so a later subagent call can find it.
 */
export function banKey(sessionId: string, message: string): string {
  return createHash("sha256").update(sessionId + "\0" + userText(message)).digest("hex").slice(0, 32);
}

/**
 * The ban the classifier answered at the prompt stage for the latest submission of this
 * message. A newer submission it did not answer (`prohibited: null`) supersedes an older answer.
 */
export function recordedBan(sessionId: string, message: string): boolean | undefined {
  if (!validId(sessionId)) return undefined;
  const key = banKey(sessionId, message);
  const turn = readTurn(sessionId);
  if (turn?.banKey === key) return typeof turn.prohibited === "boolean" ? turn.prohibited : undefined;
  try {
    for (const line of linesBackwards(join(claudeConfigDir(), "jev-router", "events.jsonl"), MAX_SCAN_BYTES)) {
      if (!line.includes(key)) continue;
      let row: unknown;
      try { row = JSON.parse(line); } catch { continue; }
      if (!row || typeof row !== "object") continue;
      const { event, stage, banKey: rowKey, prohibited } = row as Record<string, unknown>;
      if (event === "route" && stage === "prompt" && rowKey === key) return typeof prohibited === "boolean" ? prohibited : undefined;
    }
  } catch {
    // No log, or an unreadable one: the classifier's answer is simply unknown.
  }
  return undefined;
}

/**
 * Whether the user's message forbids all changes: the classifier's answer when it gave one,
 * else the regex.
 */
export function userBan(sessionId: string, message: string | undefined): boolean {
  if (!message || !userText(message)) return false;
  return recordedBan(sessionId, message) ?? hardBan(message);
}
