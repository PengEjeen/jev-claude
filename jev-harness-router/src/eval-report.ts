import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { loadJob, type Skipped } from "./eval-harbor.ts";
import {
  bootstrapMean,
  bootstrapSuccess,
  flipRate,
  pairedDifference,
  scored,
  tokensPerSolved,
  type Trial,
} from "./eval-metrics.ts";

/** Per-arm, per-task-type and per-task report of success, wall time and Claude tokens. Codex tokens are not counted. */

export const median = (xs: number[]): number | null => {
  if (xs.length === 0) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? (s[m] as number) : ((s[m - 1] as number) + (s[m] as number)) / 2;
};
const mean = (xs: number[]): number | null => (xs.length === 0 ? null : xs.reduce((a, b) => a + b, 0) / xs.length);

/** Task type is the id prefix letter: s, m, i, r, p. */
export const taskType = (task: string): string => task.charAt(0).toLowerCase();

/** Claude tokens of a trial, subagents included (the runner records modelUsage totals). */
const tokenSum = (t: Trial): number | null =>
  t.tokens ? t.tokens.input + t.tokens.output + t.tokens.cacheWrite + t.tokens.cacheRead : null;
/** New tokens: everything except cache reads, which are billed at a fraction and dominate subagent-heavy runs. */
const newTokenSum = (t: Trial): number | null => (t.tokens ? t.tokens.input + t.tokens.output + t.tokens.cacheWrite : null);
const costs = (ts: Trial[]): number[] => ts.map((t) => t.costUsd).filter((x): x is number => x !== null);
const times = (ts: Trial[]): number[] => ts.map((t) => t.durationS).filter((x): x is number => x !== null);
const toks = (ts: Trial[]): number[] => ts.map(tokenSum).filter((x): x is number => x !== null);
const newToks = (ts: Trial[]): number[] => ts.map(newTokenSum).filter((x): x is number => x !== null);

/** Loads <out>/<arm>/<trial>/result.json for every arm directory of a runner output directory. */
export function loadOut(out: string): { trials: Trial[]; skipped: Skipped[] } {
  const trials: Trial[] = [];
  const skipped: Skipped[] = [];
  const arms = readdirSync(out, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name).sort();
  for (const arm of arms) {
    if (!readdirSync(join(out, arm), { withFileTypes: true }).some((e) => e.isDirectory() && existsSync(join(out, arm, e.name, "result.json")))) continue;
    const job = loadJob(join(out, arm), { arm });
    for (const t of job.trials) trials.push(t);
    for (const s of job.skipped) skipped.push({ ...s, dir: `${arm}/${s.dir}` });
  }
  return { trials, skipped };
}

const f = (v: number | null | undefined, d = 0): string => (v === null || v === undefined || !Number.isFinite(v) ? "n/a" : v.toFixed(d));
const pct = (v: number): string => (Number.isFinite(v) ? `${(100 * v).toFixed(0)}%` : "n/a");

function stats(ts: Trial[]): string {
  const s = scored(ts);
  const ci = bootstrapSuccess(s);
  const solved = s.filter((t) => t.solved).length;
  return (
    `success ${solved}/${s.length} ${pct(ci.value)} [${pct(ci.low)}, ${pct(ci.high)}]  ` +
    `time median/mean ${f(median(times(s)), 1)}/${f(mean(times(s)), 1)}s  ` +
    `new tokens median/mean ${f(median(newToks(s)))}/${f(mean(newToks(s)))}  ` +
    `total tokens median/mean ${f(median(toks(s)))}/${f(mean(toks(s)))}  tokens/solved ${f(tokensPerSolved(s))}  ` +
    `cost mean $${f(mean(costs(s)), 2)}`
  );
}

/** Geometric mean of per-task ratios of a/b medians with a task-bootstrap interval; null without paired data. */
function ratio(a: Trial[], b: Trial[], pick: (ts: Trial[]) => number[]): { value: number; low: number; high: number; sure: boolean } | null {
  const logs: number[] = [];
  const tasks = new Set(a.map((t) => t.task));
  for (const task of tasks) {
    const x = median(pick(a.filter((t) => t.task === task)));
    const y = median(pick(b.filter((t) => t.task === task)));
    if (x && y) logs.push(Math.log(x / y));
  }
  if (logs.length === 0) return null;
  const ci = bootstrapMean(logs, 2000, 1);
  return { value: Math.exp(ci.value), low: Math.exp(ci.low), high: Math.exp(ci.high), sure: ci.low > 0 || ci.high < 0 };
}

function pairLine(all: Trial[], armA: string, armB: string): string {
  const a = scored(all.filter((t) => t.arm === armA));
  const b = scored(all.filter((t) => t.arm === armB));
  const p = pairedDifference(a, b);
  const d = p.difference;
  // Noise rule: a success difference is real only if the exact sign-flip p < 0.05 and it exceeds the arms' own rerun flip rate.
  const noise = Math.max(flipRate(a, 0, 1) || 0, flipRate(b, 0, 1) || 0);
  const okSuccess = p.pValue < 0.05 && Math.abs(d.value) > noise;
  const rt = ratio(a, b, times);
  const tag = (sure: boolean | undefined): string => (sure ? "" : " (inconclusive)");
  const rn = ratio(a, b, newToks);
  const rk = ratio(a, b, toks);
  const rc = (r: ReturnType<typeof ratio>): string => (r ? `${f(r.value, 2)} [${f(r.low, 2)}, ${f(r.high, 2)}]${tag(r.sure)}` : "n/a");
  return (
    `${armA} vs ${armB} (${p.tasks} paired tasks): ` +
    `success diff ${d.value >= 0 ? "+" : ""}${pct(d.value)} [${pct(d.low)}, ${pct(d.high)}]${tag(okSuccess)}, ` +
    `time ratio ${rc(rt)}, new tokens ratio ${rc(rn)}, total tokens ratio ${rc(rk)} (geometric mean of per-task ratios)`
  );
}

export function renderReport(trials: Trial[]): string {
  const arms = [...new Set(trials.map((t) => t.arm))].sort();
  const types = [...new Set(trials.map((t) => taskType(t.task)))].sort();
  const tasks = [...new Set(trials.map((t) => t.task))].sort();
  const out: string[] = [];
  for (const arm of arms) {
    const mine = trials.filter((t) => t.arm === arm);
    out.push(`arm: ${arm}  (${mine.length} trials, ${mine.filter((t) => t.errored).length} errored)`, `  all     ${stats(mine)}`);
    for (const ty of types) {
      const sub = mine.filter((t) => taskType(t.task) === ty);
      if (sub.length > 0) out.push(`  type ${ty}  ${stats(sub)}`);
    }
    out.push("");
  }
  out.push("task x arm: solved/trials, median time (s), median new tokens (total tokens)");
  const w = Math.max(4, ...tasks.map((t) => t.length));
  out.push(["task".padEnd(w), ...arms].join("  "));
  for (const task of tasks) {
    const cells = arms.map((arm) => {
      const s = scored(trials.filter((t) => t.arm === arm && t.task === task));
      return s.length === 0 ? "n/a" : `${s.filter((t) => t.solved).length}/${s.length} ${f(median(times(s)), 0)}s ${f(median(newToks(s)))} (${f(median(toks(s)))})`;
    });
    out.push([task.padEnd(w), ...cells].join("  "));
  }
  out.push("");
  const pairs: [string, string][] = [];
  if (arms.includes("jev-off")) for (const arm of arms) if (arm !== "jev-off") pairs.push([arm, "jev-off"]);
  if (arms.includes("jev-on") && arms.includes("jev-on-noboard")) pairs.push(["jev-on", "jev-on-noboard"]);
  for (const [x, y] of pairs) out.push(pairLine(trials, x, y));
  return out.join("\n");
}
