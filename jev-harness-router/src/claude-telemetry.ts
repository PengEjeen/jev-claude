import { execFileSync } from "node:child_process";
import {
  appendFileSync,
  mkdirSync,
  realpathSync,
} from "node:fs";

import { join, resolve } from "node:path";
import { claudeConfigDir } from "./claude-plugins.ts";
import { linesBackwards } from "./lines-backwards.ts";
import { classifyFailure } from "./claude-model-route.ts";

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

// The unit names `bin/codex-task.sh verify --unit` accepts. Anything else counts as no unit.
const UNIT_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

/**
 * The worst current Codex QA failure streak in `checkout` over the last 2 hours. Each unit
 * (`--unit NAME`, or "" for runs without one) has its own streak: its failures after its own
 * latest pass. A pass in one unit does not clear another's, and a run without a verdict neither
 * adds nor resets. On a tie the unit that failed most recently wins. Rows are appended in time
 * order, so the scan stops at the first row older than the window.
 * Not counted: anything while Codex QA is off (JEV_CODEX_DISABLED=1); rows of another session
 * (when both name one); rows whose text says env, spec, implementation or unknown trouble. A row
 * without text (what codex-task.sh writes today) counts as a FAIL of its unit.
 * shortcut: codex-task.sh logs neither session nor text, so by default a record is only scoped to its
 * checkout and unit; scope by session once it logs one.
 * Never throws: a broken log counts as no failures.
 */
export function worstQaFail(checkout: string, now: number, sessionId?: string): { streak: number; unit: string } {
  if (process.env.JEV_CODEX_DISABLED === "1") return { streak: 0, unit: "" };
  // Per unit, in order of each unit's latest verdict; `done` once its latest pass is reached.
  const units = new Map<string, { streak: number; done: boolean }>();
  try {
    for (const line of linesBackwards(join(logDir(), "events.jsonl"), MAX_SCAN_BYTES)) {
      let row: unknown;
      try { row = JSON.parse(line); } catch { continue; }
      if (!row || typeof row !== "object" || Array.isArray(row)) continue;
      const { event, checkout: rowCheckout, unit: rowUnit, verdict, timestamp, sessionId: rowSession, text } = row as Record<string, unknown>;
      const time = typeof timestamp === "string" ? Date.parse(timestamp) : Number.NaN;
      // A row that cannot be placed in time is corrupt: it neither ends the scan nor counts.
      if (Number.isNaN(time)) continue;
      if (now - time > STREAK_WINDOW) break;
      if (event !== "qa_verdict" || rowCheckout !== checkout) continue;
      if (verdict !== "PASS" && verdict !== "FAIL") continue;
      if (sessionId && typeof rowSession === "string" && rowSession !== sessionId) continue;
      if (verdict === "FAIL" && typeof text === "string" && text.trim() && classifyFailure(text) !== "capability") continue;
      const name = typeof rowUnit === "string" && UNIT_NAME.test(rowUnit) ? rowUnit : "";
      let state = units.get(name);
      if (!state) units.set(name, state = { streak: 0, done: false });
      if (state.done) continue;
      if (verdict === "PASS") state.done = true;
      else state.streak++;
    }
  } catch {
    // An unreadable log, like a missing one, must not stop the hooks.
  }
  let worst = { streak: 0, unit: "" };
  for (const [unit, { streak }] of units) {
    if (streak > worst.streak) worst = { streak, unit };
  }
  return worst;
}

/** The streak of {@link worstQaFail}, for callers that do not name the unit. */
export function qaFailStreak(checkout: string, now: number): number {
  return worstQaFail(checkout, now).streak;
}
