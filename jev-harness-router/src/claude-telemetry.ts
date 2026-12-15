import { execFileSync } from "node:child_process";
import {
  appendFileSync,
  closeSync,
  fstatSync,
  mkdirSync,
  openSync,
  readSync,
  realpathSync,
} from "node:fs";

import { join, resolve } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";

const CHUNK_BYTES = 64 * 1024;
// Bounds the hooks' work if the log holds a burst of events or rows without a timestamp.
const MAX_SCAN_BYTES = 16 * 1024 * 1024;
// One verify can take 900 s, so three rounds can outlive a shorter window.
const STREAK_WINDOW = 2 * 60 * 60 * 1000;

export function logDir(): string {
  return join(claudeConfigDir(), "jev-router");
}

export function record(
  event: string,
  fields: Record<string, unknown>
) {
  try {
    const directory = logDir();

    mkdirSync(directory, {
      recursive: true,
      mode: 0o700,
    });

    appendFileSync(
      join(directory, "events.jsonl"),
      JSON.stringify({
        timestamp: new Date().toISOString(),
        event,
        ...fields,
      }) + "\n",
      { mode: 0o600 }
    );
  } catch {
    // Telemetry must never interrupt Claude Code.
  }
}

/** The name `bin/codex-task.sh` logs a directory under: its git toplevel, else itself. */
export function checkoutOf(cwd: string): string {
  try {
    return execFileSync("git", ["rev-parse", "--show-toplevel"], {
      cwd, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 1000,
    }).replace(/\n$/, "");
  } catch {
    try { return realpathSync(cwd); }
    catch { return resolve(cwd); }
  }
}

/** The log's lines, newest first, read backwards a chunk at a time and never more than `limit` bytes. */
function* linesBackwards(path: string, limit: number): Generator<string> {
  const fd = openSync(path, "r");
  try {
    let position = fstatSync(fd).size;
    const floor = Math.max(0, position - limit);
    let carry = Buffer.alloc(0);
    while (position > floor) {
      const length = Math.min(CHUNK_BYTES, position - floor);
      position -= length;
      const chunk = Buffer.alloc(length);
      const count = readSync(fd, chunk, 0, length, position);
      // Split on bytes, so that a multibyte character cut by a chunk boundary stays whole.
      const joined = Buffer.concat([chunk.subarray(0, count), carry]);
      let end = joined.length;
      for (let index = end - 1; index >= 0; index--) {
        if (joined[index] !== 0x0a) continue;
        yield joined.toString("utf8", index + 1, end);
        end = index;
      }
      carry = joined.subarray(0, end);
    }
    // At the cap this is a line cut in half; it does not parse and is skipped like any bad line.
    yield carry.toString("utf8");
  } finally { closeSync(fd); }
}

/**
 * How many Codex QA runs have failed in `checkout` in the last 2 hours, counting only
 * those after its latest pass. A run without a verdict neither adds to this nor resets it.
 * Rows are appended in time order, so the scan stops at the first row older than the window.
 * Never throws: a broken log counts as no failures.
 */
export function qaFailStreak(checkout: string, now: number): number {
  let streak = 0;
  try {
    for (const line of linesBackwards(join(logDir(), "events.jsonl"), MAX_SCAN_BYTES)) {
      let row: unknown;
      try { row = JSON.parse(line); } catch { continue; }
      if (!row || typeof row !== "object" || Array.isArray(row)) continue;
      const { event, checkout: rowCheckout, verdict, timestamp } = row as Record<string, unknown>;
      const time = typeof timestamp === "string" ? Date.parse(timestamp) : Number.NaN;
      // A row that cannot be placed in time is corrupt: it neither ends the scan nor counts.
      if (Number.isNaN(time)) continue;
      if (now - time > STREAK_WINDOW) break;
      if (event !== "qa_verdict" || rowCheckout !== checkout) continue;
      if (verdict === "PASS") break;
      if (verdict === "FAIL") streak++;
    }
  } catch {
    // An unreadable log, like a missing one, must not stop the hooks.
  }
  return streak;
}
