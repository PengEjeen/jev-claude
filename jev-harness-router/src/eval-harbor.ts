import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { sep } from "node:path";
import { minAttainableP, tasksNeeded, type summarize, type Trial } from "./eval-metrics.ts";

/**
 * Turns Harbor job directories into normalized trials and renders a two-arm comparison.
 * A job directory holds one sub-directory per trial: <trial>/result.json (TrialResult),
 * <trial>/agent/trajectory.json (ATIF, optional).
 */

export interface LoadOptions {
  arm: string;
  solvedKeys?: string[] | undefined;
  mergeReadyKeys?: string[] | undefined;
  trustworthyKeys?: string[] | undefined;
}

type Json = Record<string, unknown>;
export type Summary = ReturnType<typeof summarize>;
type ArmSummary = Summary["arms"][string];
export interface Skipped {
  dir: string;
  reason: string;
}

const isObj = (v: unknown): v is Json => typeof v === "object" && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

function seconds(timing: unknown): number | null {
  if (!isObj(timing) || typeof timing.started_at !== "string" || typeof timing.finished_at !== "string") return null;
  const ms = Date.parse(timing.finished_at) - Date.parse(timing.started_at);
  return Number.isFinite(ms) ? ms / 1000 : null;
}

/** A cost is kept only when it is a finite number >= 0. */
const cost = (v: unknown): number | null => {
  const c = num(v);
  return c !== null && c >= 0 ? c : null;
};

interface Usage {
  input: number | null;
  cache: number | null;
  output: number | null;
  costUsd: number | null;
}

const add = (sum: number | null, v: number | null): number | null => (v === null ? sum : (sum ?? 0) + v);

/**
 * Token counts and cost of a trial. The top-level agent_result wins when it has any token count;
 * otherwise the agent_result of each step in step_results is summed (multi-step trials). A count
 * that no step reports stays null.
 */
function usage(result: Json): Usage {
  const agent = isObj(result.agent_result) ? result.agent_result : null;
  const top: Usage = {
    input: agent ? num(agent.n_input_tokens) : null,
    cache: agent ? num(agent.n_cache_tokens) : null,
    output: agent ? num(agent.n_output_tokens) : null,
    costUsd: agent ? cost(agent.cost_usd) : null,
  };
  const steps = result.step_results;
  if (top.input !== null || top.cache !== null || top.output !== null) return top;
  if (!Array.isArray(steps) || steps.length === 0) return top;
  const sum: Usage = { input: null, cache: null, output: null, costUsd: null };
  for (const step of steps) {
    const a = isObj(step) && isObj(step.agent_result) ? step.agent_result : null;
    if (!a) continue;
    sum.input = add(sum.input, num(a.n_input_tokens));
    sum.cache = add(sum.cache, num(a.n_cache_tokens));
    sum.output = add(sum.output, num(a.n_output_tokens));
    sum.costUsd = add(sum.costUsd, cost(a.cost_usd));
  }
  // A top-level cost without top-level token counts is still the trial's cost when no step has one.
  return { ...sum, costUsd: cost(sum.costUsd) ?? top.costUsd };
}

function reached(rewards: Json, keys: string[]): boolean {
  return keys.every((k) => (num(rewards[k]) ?? -Infinity) >= 1);
}

export function trialFromResult(
  result: unknown,
  trajectory: unknown | null,
  run: number,
  opts: LoadOptions,
): Trial | null {
  if (!isObj(result) || typeof result.task_name !== "string" || result.task_name === "") return null;

  const verifier = isObj(result.verifier_result) ? result.verifier_result : null;
  const rewards: Json = verifier && isObj(verifier.rewards) ? verifier.rewards : {};
  // An empty key list names nothing to check, so it counts as not given: `every` over it would
  // call a trial without any reward solved.
  const given = (keys: string[] | undefined): string[] | null => (keys && keys.length > 0 ? keys : null);
  const solvedKeys = given(opts.solvedKeys);
  const mergeReadyKeys = given(opts.mergeReadyKeys);
  const trustworthyKeys = given(opts.trustworthyKeys);
  const solved = solvedKeys ? reached(rewards, solvedKeys) : (num(rewards.reward) ?? -Infinity) >= 1;

  // An exception with no reward object means the verifier never scored the trial (infrastructure
  // error); an exception with rewards (e.g. an agent timeout) is still a scored trial.
  const hasRewards = verifier !== null && isObj(verifier.rewards);
  const errored = isObj(result.exception_info) && !hasRewards;

  const { input, cache, output, costUsd } = usage(result);
  // Harbor's n_input_tokens includes cache tokens.
  const tokens =
    input === null && cache === null && output === null
      ? null
      : {
          input: Math.max(0, (input ?? 0) - (cache ?? 0)),
          output: output ?? 0,
          cacheWrite: 0,
          cacheRead: cache ?? 0,
        };

  const metrics = isObj(trajectory) && isObj(trajectory.final_metrics) ? trajectory.final_metrics : null;

  return {
    task: result.task_name,
    arm: opts.arm,
    run,
    solved,
    costUsd,
    tokens,
    turns: metrics ? num(metrics.total_steps) : null,
    durationS: seconds(result.agent_execution) ?? seconds(result),
    mergeReady: mergeReadyKeys ? solved && reached(rewards, mergeReadyKeys) : null,
    trustworthy: trustworthyKeys ? reached(rewards, trustworthyKeys) : null,
    ...(errored ? { errored: true } : {}),
  };
}

function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, "utf8"));
}

export function loadJob(jobDir: string, opts: LoadOptions): { trials: Trial[]; skipped: Skipped[] } {
  if (!existsSync(jobDir) || !statSync(jobDir).isDirectory()) {
    throw new Error(`Harbor job directory not found: ${jobDir}`);
  }
  const trials: Trial[] = [];
  const skipped: Skipped[] = [];
  const nextRun = new Map<string, number>();
  let entries;
  try {
    entries = readdirSync(jobDir, { withFileTypes: true });
  } catch (error) {
    throw new Error(`Harbor job directory cannot be read: ${jobDir} (${(error as NodeJS.ErrnoException).code ?? "error"})`);
  }
  const names = entries
    .filter((e) => e.isDirectory())
    .map((e) => e.name)
    .sort();

  // Children are named by plain concatenation, not path.join: join resolves ".." lexically, which
  // names a different directory than the one just listed when a symlink precedes the "..".
  const child = (...parts: string[]): string => [jobDir, ...parts].join(sep);
  for (const name of names) {
    const resultPath = child(name, "result.json");
    if (!existsSync(resultPath)) {
      skipped.push({ dir: name, reason: "no result.json" });
      continue;
    }
    let result: unknown;
    try {
      result = readJson(resultPath);
    } catch (e) {
      skipped.push({ dir: name, reason: `unparseable result.json: ${(e as Error).message}` });
      continue;
    }
    if (!isObj(result) || typeof result.task_name !== "string" || result.task_name === "") {
      skipped.push({ dir: name, reason: "result.json has no task_name" });
      continue;
    }
    let trajectory: unknown = null;
    const trajPath = child(name, "agent", "trajectory.json");
    if (existsSync(trajPath)) {
      try {
        trajectory = readJson(trajPath);
      } catch {
        trajectory = null;
      }
    }
    const run = nextRun.get(result.task_name) ?? 0;
    const trial = trialFromResult(result, trajectory, run, opts);
    if (!trial) {
      skipped.push({ dir: name, reason: "result.json has no task_name" });
      continue;
    }
    nextRun.set(result.task_name, run + 1);
    trials.push(trial);
  }
  return { trials, skipped };
}

/** Appends `items` to `target` one by one: `push(...items)` overflows the stack for large arrays. */
export function appendAll<T>(target: T[], items: readonly T[]): void {
  for (const item of items) target.push(item);
}

/** Loads several job directories of one arm; run numbers continue across them per task. */
export function loadArm(jobDirs: string[], opts: LoadOptions): { trials: Trial[]; skipped: Skipped[] } {
  const trials: Trial[] = [];
  const skipped: Skipped[] = [];
  const seen = new Map<string, number>();
  for (const dir of jobDirs) {
    const job = loadJob(dir, opts);
    const offsets = new Map(seen);
    for (const t of job.trials) {
      trials.push({ ...t, run: t.run + (offsets.get(t.task) ?? 0) });
      seen.set(t.task, t.run + 1 + (offsets.get(t.task) ?? 0));
    }
    appendAll(skipped, job.skipped.map((s) => ({ ...s, dir: `${dir}/${s.dir}` })));
  }
  return { trials, skipped };
}

export interface CliArgs {
  arms: { name: string; dirs: string[] }[];
  solvedKeys?: string[] | undefined;
  mergeReadyKeys?: string[] | undefined;
  trustworthyKeys?: string[] | undefined;
  k: number;
  json: boolean;
}

export const USAGE =
  "usage: eval-agent --arm <name>=<jobDir>[,<jobDir>...] --arm <name>=<jobDir>[,...] " +
  "[--solved-keys a,b] [--merge-ready-keys a,b] [--trustworthy-keys a,b] [--k 3] [--json]";

/** Reward keys: surrounding spaces are not part of a key. */
const list = (s: string): string[] => s.split(",").map((x) => x.trim()).filter(Boolean);
/** Job directories: taken exactly as written, since a path may begin or end with a space. */
const paths = (s: string): string[] => s.split(",");

function keyList(flag: string, value: string): string[] {
  const keys = value.startsWith("--") ? [] : list(value);
  if (keys.length === 0) throw new Error(`${flag} needs a comma-separated list of reward keys, got "${value}"`);
  return keys;
}

export function parseArgs(argv: string[]): CliArgs {
  const args: CliArgs = { arms: [], k: 3, json: false };
  for (let i = 0; i < argv.length; i++) {
    const flag = argv[i] as string;
    if (flag === "--json") {
      args.json = true;
      continue;
    }
    const value = argv[++i];
    if (value === undefined) throw new Error(`${flag} needs a value`);
    if (flag === "--arm") {
      const eq = value.indexOf("=");
      const name = eq > 0 ? value.slice(0, eq) : "";
      const dirs = eq > 0 ? paths(value.slice(eq + 1)) : [];
      if (!name || dirs.length === 0 || dirs.includes("")) throw new Error(`--arm needs <name>=<jobDir>[,<jobDir>...], got "${value}"`);
      args.arms.push({ name, dirs });
    } else if (flag === "--solved-keys") args.solvedKeys = keyList(flag, value);
    else if (flag === "--merge-ready-keys") args.mergeReadyKeys = keyList(flag, value);
    else if (flag === "--trustworthy-keys") args.trustworthyKeys = keyList(flag, value);
    else if (flag === "--k") {
      const k = Number(value);
      if (!Number.isInteger(k) || k < 1) throw new Error(`--k must be a positive integer, got "${value}"`);
      args.k = k;
    } else throw new Error(`unknown option ${flag}`);
  }
  if (args.arms.length !== 2) throw new Error(`exactly two --arm options are required, got ${args.arms.length}`);
  if (args.arms[0]?.name === args.arms[1]?.name) throw new Error("the two arms need different names");
  return args;
}

const fmt = (v: number | null | undefined, digits = 3): string =>
  v === null || v === undefined || !Number.isFinite(v) ? "n/a" : v.toFixed(digits);
const interval = (i: { value: number; low: number; high: number }): string =>
  Number.isFinite(i.value) ? `${fmt(i.value)} [${fmt(i.low)}, ${fmt(i.high)}]` : "n/a";

export function renderTable(summary: Summary, armA: string, armB: string, skipped = 0): string {
  const a = summary.arms[armA];
  const b = summary.arms[armB];
  if (!a || !b) throw new Error("summary does not contain both arms");
  const rows: [string, (x: ArmSummary) => string][] = [
    ["trials", (x) => String(x.trials)],
    ["trials (scored/errored)", (x) => `${x.trials} (${x.scoredTrials}/${x.errored})`],
    ["tasks", (x) => String(x.tasks)],
    ["tasks below k", (x) => String(x.tasksBelowK)],
    ["success rate", (x) => fmt(x.successRate)],
    ["task-weighted success", (x) => interval(x.success)],
    ["pass^k", (x) => fmt(x.passHatK)],
    ["pass@k", (x) => fmt(x.passAtK)],
    ["cost per run (USD)", (x) => fmt(x.costPerRun, 4)],
    ["tokens per solved", (x) => fmt(x.tokensPerSolved, 0)],
    ["merge-ready", (x) => fmt(x.mergeReady)],
    ["trustworthy", (x) => fmt(x.trustworthy)],
    ["turns", (x) => fmt(x.turns, 1)],
    ["duration (s)", (x) => fmt(x.durationS, 1)],
    ["flip rate", (x) => fmt(x.flipRate)],
    ["disagreement", (x) => fmt(x.disagreement)],
  ];
  const w0 = Math.max(6, ...rows.map(([l]) => l.length));
  const cells = rows.map(([l, f]) => [l, f(a), f(b)] as const);
  const w1 = Math.max(armA.length, ...cells.map((c) => c[1].length));
  const w2 = Math.max(armB.length, ...cells.map((c) => c[2].length));
  const line = (x: string, y: string, z: string) => `${x.padEnd(w0)}  ${y.padStart(w1)}  ${z.padStart(w2)}`;
  const out = [line("metric", armA, armB), line("-".repeat(w0), "-".repeat(w1), "-".repeat(w2))];
  for (const c of cells) out.push(line(c[0], c[1], c[2]));
  const p = summary.paired;
  out.push("");
  out.push(
    `paired difference (${armA} - ${armB}) over ${p.tasks} tasks: ${interval(p.difference)}, p = ${fmt(p.pValue)}`,
  );
  if (p.onlyInA > 0 || p.onlyInB > 0) {
    out.push(`unpaired tasks: ${p.onlyInA} only in ${armA}, ${p.onlyInB} only in ${armB}`);
  }
  const t = summary.tax;
  const cheaperCostsZero =
    a.costPerRun !== null && b.costPerRun !== null && Math.min(a.costPerRun, b.costPerRun) === 0;
  out.push(
    !t.similar
      ? t.conclusive
        ? "not similar: no tax"
        : "cannot tell: interval wider than the margin"
      : t.tax !== null && Number.isFinite(t.tax) && t.dearer
        ? `harness tax: ${t.dearer} costs ${fmt(t.tax, 2)}x for similar success`
        : cheaperCostsZero
          ? "similar success: the cheaper arm costs 0, so no ratio"
          : "similar success: no cost data, so no tax",
  );
  const dc = summary.discordance;
  const needed = summary.pairedSd === null ? null : tasksNeeded(summary.pairedSd, 0.1);
  out.push(
    `paired tasks: ${p.tasks}, better/worse/tied: ${dc.bBetter}/${dc.aBetter}/${dc.tied}, ` +
      `sign test p=${fmt(dc.signP)}, sd of task differences: ${fmt(summary.pairedSd)}, ` +
      `tasks needed for 10 points: ${needed === null ? "n/a" : needed}`,
  );
  const untied = dc.bBetter + dc.aBetter;
  const minP = minAttainableP(untied) ?? 1;
  out.push(
    minP > 0.05
      ? `power: underpowered, ${untied} untied tasks cannot reach p<0.05 (smallest possible p=${fmt(minP)})`
      : `power: ${untied} untied tasks, smallest possible p=${fmt(minP)}`,
  );
  for (const [name, x] of [[armA, a], [armB, b]] as const) {
    // errored / trials > 0.2, compared in integers so exactly 20% is never pushed over by rounding.
    if (x.errored * 5 > x.trials) {
      out.push(
        `warning: ${name} has ${x.errored} of ${x.trials} trials errored (${fmt((100 * x.errored) / x.trials, 1)}%), ` +
          "above the 20% limit; treat this comparison as void",
      );
    }
  }
  out.push(`skipped directories: ${skipped}`);
  return out.join("\n");
}
