import { appendFileSync, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { logDir } from "./claude-telemetry.ts";
import { ROUTING_MARKER } from "./claude-fork-claim.ts";
import { stripEmoji } from "../bin/board-lib.mjs";
import { validId } from "./claude-turn.ts";

/** SubagentStart carries no prompt, so the PreToolUse hook queues each dispatch's task line for it. */
const MAX_AGE = 10 * 60_000;
const file = (sessionId: unknown) => validId(sessionId) ? join(logDir(), "handoffs", sessionId) : undefined;

/** The queue's rows; a line that does not parse is skipped. */
function rows(text: string): Record<string, unknown>[] {
  return text.split("\n").flatMap(line => {
    try { const row = JSON.parse(line); return row && typeof row === "object" ? [row] : []; } catch { return []; }
  });
}
const read = (path: string) => { try { return readFileSync(path, "utf8"); } catch { return ""; } };
/** A queued task row still inside the window; rows missing a field are ignored. */
const live = (r: Record<string, unknown>) => typeof r.id === "string" && typeof r.type === "string" && typeof r.task === "string" && typeof r.t === "number" && Date.now() - r.t < MAX_AGE;
/** Appends one record, first closing a torn last line so it cannot absorb this one. */
const append = (path: string, row: object, text = read(path)) =>
  appendFileSync(path, (text && !text.endsWith("\n") ? "\n" : "") + JSON.stringify(row) + "\n", { mode: 0o600 });

/**
 * Queues a task line under the call's id. A repeated hook delivery of the same id adds nothing.
 * shortcut: two concurrent deliveries of one id may both append (a later claim covers both); lock if that matters.
 */
export function recordDispatch(sessionId: unknown, id: string, type: unknown, prompt: unknown) {
  try {
    const dir = file(sessionId);
    // The routing block starts at a line of its own, as the fork hook recognises it.
    const lines = String(prompt ?? "").split("\n").map(l => l.trim());
    const end = lines.indexOf(ROUTING_MARKER);
    const task = [...(end < 0 ? lines : lines.slice(0, end)).map(stripEmoji).map(l => l.trim()).find(Boolean) ?? ""].slice(0, 120).join("");
    if (!dir || !task) return;
    mkdirSync(dir, { recursive: true, mode: 0o700 });
    const path = join(dir, "dispatch.jsonl");
    const text = read(path);
    if (rows(text).some(r => r.id === id && live(r))) return;
    append(path, { id, t: Date.now(), type: String(type || "general-purpose"), task }, text);
  } catch { /* the call must go ahead */ }
}

/** Marks a queued row taken, for a dispatch that will never start an agent. */
export function claimDispatch(sessionId: unknown, id: string) {
  try {
    const dir = file(sessionId);
    if (dir) append(join(dir, "dispatch.jsonl"), { claim: id });
  } catch { /* best effort */ }
}

/**
 * Gives the task line of this agent type's one pending dispatch, and claims it.
 * SubagentStart carries no tool_use_id, so with two or more pending dispatches of one type
 * (parallel agents) no start can be matched to its own line: all of them are claimed and
 * nothing is returned. Nothing task-specific is better than another agent's task, and this
 * link must never be the basis of any enforcement.
 * shortcut: two starts racing on one pending row may both get it; a start that runs before
 * its sibling's PreToolUse sees one pending row and takes it. Upgrade only with a real id link.
 */
export function takeDispatch(sessionId: unknown, type: string): string | undefined {
  try {
    const dir = file(sessionId);
    if (!dir) return;
    const path = join(dir, "dispatch.jsonl");
    const text = read(path);
    const all = rows(text);
    // A claim covers only the rows before it, so a reused id queued later stays open.
    const pending = all.filter((r, i) => live(r) && r.type === type && !all.slice(i + 1).some(c => c.claim === r.id));
    for (const r of pending) append(path, { claim: r.id }, text);
    return pending.length === 1 ? pending[0]!.task as string : undefined;
  } catch { /* no queue */ }
}
