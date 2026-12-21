import { closeSync, fstatSync, mkdirSync, openSync, readdirSync, readFileSync, readSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";
import { userText } from "./claude-intent.ts";

/** The user's latest typed message and the ban answer for it, written once by the prompt hook. */
export interface Turn { banKey: string; prohibited: boolean | null; userMessage: string; transcriptSize: number; startedAt: number; writtenAt: string }

const MAX_FORWARD_BYTES = 64 * 1024 * 1024;
const KEEP_MS = 7 * 86_400_000;
/** A real session's id. "unknown" is the fallback hooks use when there is none, so it names no one session. */
export const validId = (id: unknown): id is string => typeof id === "string" && id !== "unknown" && /^[A-Za-z0-9_-]+$/.test(id);
const turnPath = (sessionId: string) => join(claudeConfigDir(), "jev-router", "turn", `${sessionId}.json`);

/** `startedAt` is when the writing hook began (now by default); a turn from a later-started hook is never overwritten. */
export function writeTurn(sessionId: string, turn: Omit<Turn, "writtenAt" | "startedAt"> & { startedAt?: number }): void {
  if (!validId(sessionId)) return;
  try {
    const path = turnPath(sessionId);
    const startedAt = turn.startedAt ?? Date.now();
    // shortcut: read-compare-rename, so two hooks writing at once can still race; lock if that shows up.
    if ((readTurn(sessionId)?.startedAt ?? 0) > startedAt) return;
    mkdirSync(join(path, ".."), { recursive: true });
    const temp = `${path}.${process.pid}.tmp`;
    writeFileSync(temp, JSON.stringify({ ...turn, startedAt, writtenAt: new Date().toISOString() }), { mode: 0o600 });
    renameSync(temp, path);
    prune(join(path, ".."));
  } catch {
    // The turn file is an optimisation: readers fall back to scanning the logs.
  }
}

/** Drops turn files untouched for a week. Best effort. */
function prune(dir: string) {
  try {
    for (const name of readdirSync(dir)) {
      try {
        const file = join(dir, name);
        if (Date.now() - statSync(file).mtimeMs > KEEP_MS) rmSync(file, { force: true });
      } catch { /* one bad entry must not stop the rest */ }
    }
  } catch { /* nothing to prune */ }
}

export function readTurn(sessionId: string): Turn | undefined {
  if (!validId(sessionId)) return;
  try {
    const turn = JSON.parse(readFileSync(turnPath(sessionId), "utf8"));
    return typeof turn?.banKey === "string" && typeof turn.userMessage === "string" && typeof turn.transcriptSize === "number" ? turn : undefined;
  } catch { return; }
}

/**
 * A typed user message that came after the turn was written, found by reading the transcript
 * forward from the size it had then. Tool results (the bulk of what grows) are skipped unparsed.
 * The last typed row that differs from the turn's own message wins. Null when the growth exceeds
 * the cap, so the answer is unknown and the caller must scan back from the end instead.
 */
export function newerUserMessage(transcriptPath: string, turn: Turn, sessionId: string): string | null | undefined {
  if (!transcriptPath.endsWith(".jsonl")) return;
  let fd: number | undefined;
  try {
    fd = openSync(transcriptPath, "r");
    const length = Math.max(0, fstatSync(fd).size - turn.transcriptSize);
    if (length > MAX_FORWARD_BYTES) return null;
    const buffer = Buffer.alloc(length);
    readSync(fd, buffer, 0, length, turn.transcriptSize);
    let found: string | undefined;
    for (const line of buffer.toString("utf8").split("\n")) {
      if (!line.includes('"user"') || line.includes('"tool_use_id"')) continue;
      let row;
      try { row = JSON.parse(line); } catch { continue; }
      if (!row || row.type !== "user" || row.isMeta || row.isCompactSummary || (row.sessionId && row.sessionId !== sessionId)) continue;
      const content = row.message?.content;
      const text = typeof content === "string" ? content : Array.isArray(content) ? content
        .filter((block: { type?: string }) => block?.type === "text").map((block: { text: string }) => block.text).join("\n") : "";
      if (userText(text) && text !== turn.userMessage) found = text;
    }
    return found;
  } catch { return; }
  finally { if (fd !== undefined) closeSync(fd); }
}
