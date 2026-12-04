import {
  appendFileSync,
  mkdirSync,
} from "node:fs";

import { join } from "node:path";
import { homedir } from "node:os";

export const LOG_DIR = join(
  homedir(),
  ".claude",
  "jev-router"
);

export function record(
  event: string,
  fields: Record<string, unknown>
) {
  try {
    mkdirSync(LOG_DIR, {
      recursive: true,
      mode: 0o700,
    });

    appendFileSync(
      join(LOG_DIR, "events.jsonl"),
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
