import { chmodSync, mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, it } from "vitest";
import { summarize, type Trial } from "../src/eval-metrics.ts";
import { appendAll, loadArm, loadJob, parseArgs, renderTable, trialFromResult, type Summary } from "../src/eval-harbor.ts";

const root = mkdtempSync(join(tmpdir(), "eval-harbor-"));
afterAll(() => rmSync(root, { recursive: true, force: true }));

let counter = 0;
function job(trials: Record<string, { result?: unknown; raw?: string; trajectory?: unknown }>): string {
  const dir = join(root, `job${counter++}`);
  mkdirSync(dir, { recursive: true });
  for (const [name, t] of Object.entries(trials)) {
    mkdirSync(join(dir, name, "agent"), { recursive: true });
    if (t.raw !== undefined) writeFileSync(join(dir, name, "result.json"), t.raw);
    else if (t.result !== undefined) writeFileSync(join(dir, name, "result.json"), JSON.stringify(t.result));
    if (t.trajectory !== undefined) {
      writeFileSync(join(dir, name, "agent", "trajectory.json"), JSON.stringify(t.trajectory));
    }
  }
  return dir;
}

function result(task: string, rewards: Record<string, number> | null, extra: Record<string, unknown> = {}) {
  return {
    task_name: task,
    trial_name: `${task}__x`,
    agent_result: { n_input_tokens: 1000, n_cache_tokens: 400, n_output_tokens: 50, cost_usd: 0.25 },
    verifier_result: rewards === null ? null : { rewards },
    exception_info: null,
    started_at: "2026-01-01T00:00:00Z",
    finished_at: "2026-01-01T00:02:00Z",
    agent_execution: { started_at: "2026-01-01T00:00:10Z", finished_at: "2026-01-01T00:01:10Z" },
    ...extra,
  };
}

const opts = { arm: "on" };

describe("trialFromResult", () => {
  it("a solved trial maps reward, tokens, cost and duration", () => {
    const t = trialFromResult(result("t1", { reward: 1 }), null, 2, opts);
    expect(t).toEqual({
      task: "t1",
      arm: "on",
      run: 2,
      solved: true,
      costUsd: 0.25,
      tokens: { input: 600, output: 50, cacheWrite: 0, cacheRead: 400 },
      turns: null,
      durationS: 60,
      mergeReady: null,
      trustworthy: null,
    });
  });

  it("falls back to whole-trial timing and clamps input at zero", () => {
    const r = result("t1", { reward: 0 }, { agent_execution: null });
    (r.agent_result as { n_cache_tokens: number }).n_cache_tokens = 2000;
    const t = trialFromResult(r, null, 0, opts);
    expect(t?.durationS).toBe(120);
    expect(t?.tokens?.input).toBe(0);
    expect(t?.solved).toBe(false);
  });

  it("a crashed trial with no verifier result is a failed trial, not skipped", () => {
    const r = result("t1", null, { agent_result: null, exception_info: { exception_type: "Timeout" } });
    const t = trialFromResult(r, null, 0, opts);
    expect(t).not.toBeNull();
    expect(t?.solved).toBe(false);
    expect(t?.tokens).toBeNull();
    expect(t?.costUsd).toBeNull();
  });

  it("solvedKeys require every key at 1", () => {
    const o = { arm: "on", solvedKeys: ["a", "b"] };
    expect(trialFromResult(result("t", { a: 1, b: 1 }), null, 0, o)?.solved).toBe(true);
    expect(trialFromResult(result("t", { a: 1, b: 0.5 }), null, 0, o)?.solved).toBe(false);
    expect(trialFromResult(result("t", { a: 1 }), null, 0, o)?.solved).toBe(false);
  });

  it("mergeReady is null without keys, false when a key is missing, true when solved and all keys are 1", () => {
    const mk = (rewards: Record<string, number>, keys?: string[]) =>
      trialFromResult(result("t", rewards), null, 0, { arm: "on", mergeReadyKeys: keys })?.mergeReady;
    expect(mk({ reward: 1, m: 1 })).toBeNull();
    expect(mk({ reward: 1 }, ["m"])).toBe(false);
    expect(mk({ reward: 0, m: 1 }, ["m"])).toBe(false);
    expect(mk({ reward: 1, m: 1 }, ["m"])).toBe(true);
  });

  it("trustworthy does not require solved", () => {
    const o = { arm: "on", trustworthyKeys: ["tw"] };
    expect(trialFromResult(result("t", { reward: 0, tw: 1 }), null, 0, o)?.trustworthy).toBe(true);
    expect(trialFromResult(result("t", { reward: 0 }), null, 0, o)?.trustworthy).toBe(false);
  });

  it("turns come from the trajectory's final_metrics.total_steps", () => {
    const t = trialFromResult(result("t", { reward: 1 }), { final_metrics: { total_steps: 17 } }, 0, opts);
    expect(t?.turns).toBe(17);
  });

  it("returns null without a task name", () => {
    expect(trialFromResult({ nope: 1 }, null, 0, opts)).toBeNull();
  });
});

describe("loadJob", () => {
  it("runs are numbered per task in trial-directory order", () => {
    const dir = job({
      "b__2": { result: result("b", { reward: 1 }) },
      "a__2": { result: result("a", { reward: 0 }) },
      "a__1": { result: result("a", { reward: 1 }), trajectory: { final_metrics: { total_steps: 5 } } },
      "a__3": { result: result("a", { reward: 1 }) },
    });
    const { trials, skipped } = loadJob(dir, opts);
    expect(skipped).toEqual([]);
    const runs = trials.map((t) => `${t.task}:${t.run}:${t.solved}`).sort();
    expect(runs).toEqual(["a:0:true", "a:1:false", "a:2:true", "b:0:true"]);
    expect(trials.find((t) => t.task === "a" && t.run === 0)?.turns).toBe(5);
  });

  it("a directory without result.json or with broken JSON is skipped with a reason", () => {
    const dir = job({
      ok__1: { result: result("ok", { reward: 1 }) },
      empty__1: {},
      broken__1: { raw: "{not json" },
      noname__1: { result: { foo: 1 } },
    });
    writeFileSync(join(dir, "stray.txt"), "x");
    const { trials, skipped } = loadJob(dir, opts);
    expect(trials).toHaveLength(1);
    expect(skipped.map((s) => s.dir).sort()).toEqual(["broken__1", "empty__1", "noname__1"]);
    expect(skipped.every((s) => s.reason.length > 0)).toBe(true);
  });

  it("a missing job directory throws", () => {
    const missing = join(root, "does-not-exist");
    expect(() => loadJob(missing, opts)).toThrow(missing);
  });
});

describe("cli helpers", () => {
  it("parseArgs needs exactly two arms", () => {
    expect(() => parseArgs(["--arm", "a=/x"])).toThrow(/two/i);
    expect(() => parseArgs(["--arm", "a=/x", "--arm", "b=/y", "--arm", "c=/z"])).toThrow(/two/i);
    expect(() => parseArgs(["--arm", "nodir"])).toThrow();
    const p = parseArgs([
      "--arm", "a=/x,/y", "--arm", "b=/z", "--solved-keys", "r,s", "--merge-ready-keys", "m",
      "--trustworthy-keys", "t", "--k", "5", "--json",
    ]);
    expect(p.arms).toEqual([
      { name: "a", dirs: ["/x", "/y"] },
      { name: "b", dirs: ["/z"] },
    ]);
    expect(p.solvedKeys).toEqual(["r", "s"]);
    expect(p.mergeReadyKeys).toEqual(["m"]);
    expect(p.trustworthyKeys).toEqual(["t"]);
    expect(p.k).toBe(5);
    expect(p.json).toBe(true);
  });

  it("run numbers continue across two job directories of one arm", () => {
    const d1 = job({ a__1: { result: result("a", { reward: 1 }) }, a__2: { result: result("a", { reward: 1 }) } });
    const d2 = job({ a__1: { result: result("a", { reward: 0 }) }, b__1: { result: result("b", { reward: 0 }) } });
    const { trials } = loadArm([d1, d2], opts);
    const a = trials.filter((t) => t.task === "a").map((t) => t.run).sort();
    expect(a).toEqual([0, 1, 2]);
    expect(trials.find((t) => t.task === "b")?.run).toBe(0);
  });

  it("renderTable prints n/a for null and NaN", () => {
    const trials: Trial[] = ["on", "off"].map((arm) => ({
      task: "t", arm, run: 0, solved: true, costUsd: null, tokens: null, turns: null, durationS: null,
    }));
    const text = renderTable(summarize(trials, "on", "off", { k: 3 }), "on", "off", 2);
    expect(text).toContain("n/a");
    expect(text).not.toMatch(/NaN|null|undefined/);
    expect(text).toContain("on");
    expect(text).toContain("off");
    expect(text).toMatch(/skipped.*2/i);
  });
});

describe("Codex QA findings, round 1", () => {
  const two = ["--arm", "a=x", "--arm", "b=y"];

  it("an empty solvedKeys list falls back to the reward key", () => {
    const crashed = trialFromResult(result("t", null), null, 0, { arm: "on", solvedKeys: [] });
    expect(crashed?.solved).toBe(false);
    expect(trialFromResult(result("t", { reward: 1 }), null, 0, { arm: "on", solvedKeys: [] })?.solved).toBe(true);
  });

  it("a key list needs a value that is not another option", () => {
    expect(() => parseArgs([...two, "--solved-keys", "--json"])).toThrow(/--solved-keys/);
    expect(() => parseArgs([...two, "--merge-ready-keys", ""])).toThrow(/--merge-ready-keys/);
    expect(() => parseArgs([...two, "--trustworthy-keys", " , "])).toThrow(/--trustworthy-keys/);
  });

  it("job paths are taken as written", () => {
    expect(parseArgs(["--arm", "a=./job ,/x y", "--arm", "b=y"]).arms[0]?.dirs).toEqual(["./job ", "/x y"]);
  });

  it("similar success without cost data is not reported as not similar", () => {
    const t = (arm: string): Trial => ({ task: "T", arm, run: 0, solved: true, costUsd: null, tokens: null, turns: null, durationS: null });
    const summary = summarize([t("a"), t("b")], "a", "b", { resamples: 50 });
    expect(summary.tax).toEqual({ similar: true, conclusive: true, tax: null, dearer: null });
    const text = renderTable(summary, "a", "b");
    expect(text).toContain("similar success: no cost data, so no tax");
    expect(text).not.toContain("not similar");
  });

  it.skipIf(process.getuid?.() === 0)("an unreadable job directory throws an error naming the path", () => {
    const dir = job({});
    chmodSync(dir, 0o000);
    try {
      expect(() => loadJob(dir, opts)).toThrow(new RegExp(`cannot be read: ${dir}`));
    } finally {
      chmodSync(dir, 0o700);
    }
  });
});

describe("Codex QA findings, round 2", () => {
  it("a job path through a symlink and then .. opens trials in the directory that was listed", () => {
    const base = join(root, `symlink${counter++}`);
    mkdirSync(join(base, "real", "job", "t__1", "agent"), { recursive: true });
    writeFileSync(join(base, "real", "job", "t__1", "result.json"), JSON.stringify(result("t", { reward: 1 })));
    writeFileSync(
      join(base, "real", "job", "t__1", "agent", "trajectory.json"),
      JSON.stringify({ final_metrics: { total_steps: 4 } }),
    );
    symlinkSync(join(base, "real", "job", "t__1"), join(base, "link"));
    // Followed, <link>/.. is real/job; resolved lexically it would be <base>, which has no trial.
    const jobPath = `${base}/link/..`;
    const { trials, skipped } = loadJob(jobPath, opts);
    expect(skipped).toEqual([]);
    expect(trials.map((t) => `${t.task}:${t.run}:${t.solved}:${t.turns}`)).toEqual(["t:0:true:4"]);
  });

  it("an empty job path in a list is an error, not dropped", () => {
    for (const value of ["a=src,", "a=,src", "a=src,,bin", "a=,"]) {
      expect(() => parseArgs(["--arm", value, "--arm", "b=bin"]), value).toThrow(/--arm/);
    }
    expect(parseArgs(["--arm", "a=src, ", "--arm", "b=bin"]).arms[0]?.dirs).toEqual(["src", " "]);
  });

  it("similar success where the cheaper arm costs 0 says there is no ratio, not no cost data", () => {
    const t = (arm: string, costUsd: number | null): Trial => ({
      task: "T", arm, run: 0, solved: true, costUsd, tokens: null, turns: null, durationS: null,
    });
    const free = renderTable(summarize([t("a", 0), t("b", 0.25)], "a", "b", { resamples: 50 }), "a", "b");
    expect(free).toContain("similar success: the cheaper arm costs 0, so no ratio");
    expect(free).not.toContain("no cost data");
    const bothFree = renderTable(summarize([t("a", 0), t("b", 0)], "a", "b", { resamples: 50 }), "a", "b");
    expect(bothFree).toContain("similar success: the cheaper arm costs 0, so no ratio");
    const oneMissing = renderTable(summarize([t("a", null), t("b", 0.25)], "a", "b", { resamples: 50 }), "a", "b");
    expect(oneMissing).toContain("similar success: no cost data, so no tax");
    const taxed = renderTable(summarize([t("a", 0.1), t("b", 0.25)], "a", "b", { resamples: 50 }), "a", "b");
    expect(taxed).toContain("harness tax: b costs 2.50x for similar success");
  });
});

describe("S2: errored trials", () => {
  it("an exception without a verifier result is an errored trial", () => {
    const r = result("t", null, { exception_info: { exception_type: "DockerError" } });
    const t = trialFromResult(r, null, 0, opts);
    expect(t?.errored).toBe(true);
    expect(t?.solved).toBe(false);
    const noRewards = result("t", null, {
      exception_info: { exception_type: "DockerError" },
      verifier_result: { rewards: null },
    });
    expect(trialFromResult(noRewards, null, 0, opts)?.errored).toBe(true);
  });

  it("an exception with rewards stays a scored trial, solved from the rewards", () => {
    const r = result("t", { reward: 1 }, { exception_info: { exception_type: "AgentTimeoutError" } });
    const t = trialFromResult(r, null, 0, opts);
    expect(t).not.toHaveProperty("errored");
    expect(t?.solved).toBe(true);
  });

  it("no exception and no verifier is a failed trial, not errored", () => {
    const t = trialFromResult(result("t", null), null, 0, opts);
    expect(t).not.toHaveProperty("errored");
    expect(t?.solved).toBe(false);
  });
});

describe("S3: multi-step usage", () => {
  const step = (input: number | null, cache: number | null, output: number | null, cost: number | null) => ({
    agent_result: { n_input_tokens: input, n_cache_tokens: cache, n_output_tokens: output, cost_usd: cost },
  });

  it("sums the steps when there is no top-level usage", () => {
    const r = result("t", { reward: 1 }, {
      agent_result: null,
      step_results: [step(1000, 400, 50, 0.25), {}, step(500, null, 20, 0.5)],
    });
    const t = trialFromResult(r, null, 0, opts);
    expect(t?.tokens).toEqual({ input: 1100, output: 70, cacheWrite: 0, cacheRead: 400 });
    expect(t?.costUsd).toBeCloseTo(0.75, 12);
    const nullCounts = result("t", { reward: 1 }, {
      agent_result: { n_input_tokens: null, n_cache_tokens: null, n_output_tokens: null, cost_usd: null },
      step_results: [step(10, 0, 5, null), step(20, 0, 5, null)],
    });
    const u = trialFromResult(nullCounts, null, 0, opts);
    expect(u?.tokens).toEqual({ input: 30, output: 10, cacheWrite: 0, cacheRead: 0 });
    expect(u?.costUsd).toBeNull();
  });

  it("top-level usage wins over the steps", () => {
    const r = result("t", { reward: 1 }, { step_results: [step(9, 9, 9, 9), step(9, 9, 9, 9)] });
    const t = trialFromResult(r, null, 0, opts);
    expect(t?.tokens).toEqual({ input: 600, output: 50, cacheWrite: 0, cacheRead: 400 });
    expect(t?.costUsd).toBe(0.25);
  });

  it("steps without usage give null tokens and cost", () => {
    const r = result("t", { reward: 1 }, {
      agent_result: null,
      step_results: [{}, { agent_result: null }, step(null, null, null, null)],
    });
    const t = trialFromResult(r, null, 0, opts);
    expect(t?.tokens).toBeNull();
    expect(t?.costUsd).toBeNull();
  });
});

const tr = (arm: string, task: string, run: number, solved: boolean, extra: Partial<Trial> = {}): Trial => ({
  task, arm, run, solved, costUsd: null, tokens: null, turns: null, durationS: null, ...extra,
});
const rowOf = (text: string, label: string): string[] =>
  (text.split("\n").find((l) => l.startsWith(label)) ?? "").slice(label.length).trim().split(/\s{2,}/);

describe("S4: table rows and footers", () => {
  it("shows trials (scored/errored), disagreement and tasks below k per arm", () => {
    const a = [
      tr("a", "t1", 0, true), tr("a", "t1", 1, false), tr("a", "t1", 2, true, { errored: true }),
      tr("a", "t2", 0, true),
    ];
    const b = [tr("b", "t1", 0, true), tr("b", "t1", 1, true), tr("b", "t2", 0, true), tr("b", "t2", 1, true)];
    const text = renderTable(summarize([...a, ...b], "a", "b", { resamples: 50, k: 2 }), "a", "b");
    expect(rowOf(text, "trials (scored/errored)")).toEqual(["4 (3/1)", "4 (4/0)"]);
    // a: t1 has 1 of 1 pairs disagreeing, t2 has one trial -> 1.000; b: 0.000
    expect(rowOf(text, "disagreement")).toEqual(["1.000", "0.000"]);
    expect(rowOf(text, "tasks below k")).toEqual(["1", "0"]);
  });

  it("disagreement with no task of two trials is n/a", () => {
    const text = renderTable(summarize([tr("a", "t", 0, true), tr("b", "t", 0, true)], "a", "b", { resamples: 50 }), "a", "b");
    expect(rowOf(text, "disagreement")).toEqual(["n/a", "n/a"]);
  });

  it("prints unpaired tasks after the paired difference only when there are some", () => {
    const ts = [tr("a", "t1", 0, true), tr("a", "t2", 0, true), tr("a", "t3", 0, true), tr("b", "t1", 0, true), tr("b", "t4", 0, true)];
    const lines = renderTable(summarize(ts, "a", "b", { resamples: 50 }), "a", "b").split("\n");
    const i = lines.findIndex((l) => l.startsWith("paired difference"));
    expect(lines[i + 1]).toBe("unpaired tasks: 2 only in a, 1 only in b");
    const paired = renderTable(summarize([tr("a", "t", 0, true), tr("b", "t", 0, true)], "a", "b", { resamples: 50 }), "a", "b");
    expect(paired).not.toContain("unpaired");
  });

  it("says cannot tell when not similar and the interval is wider than the margin", () => {
    const base = summarize([tr("a", "t", 0, true), tr("b", "t", 0, true)], "a", "b", { resamples: 50 });
    const wide: Summary = { ...base, tax: { similar: false, conclusive: false, tax: null, dearer: null } };
    const text = renderTable(wide, "a", "b");
    expect(text).toContain("cannot tell: interval wider than the margin");
    expect(text).not.toContain("not similar");
    const clear: Summary = { ...base, tax: { similar: false, conclusive: true, tax: null, dearer: null } };
    expect(renderTable(clear, "a", "b")).toContain("not similar: no tax");
  });
});

describe("S5: large arrays", () => {
  it("appendAll appends 200,000 items without overflowing the stack", () => {
    const target = [1];
    const items = Array.from({ length: 200_000 }, (_, i) => i);
    expect(() => appendAll(target, items)).not.toThrow();
    expect(target).toHaveLength(200_001);
    expect(target[0]).toBe(1);
    expect(target[1]).toBe(0);
    expect(target[200_000]).toBe(199_999);
  });
});

describe("S6: unusual costs", () => {
  it("a negative or non-finite Harbor cost is dropped at load", () => {
    const cost = (c: unknown) =>
      trialFromResult(result("t", { reward: 1 }, {
        agent_result: { n_input_tokens: 10, n_cache_tokens: 0, n_output_tokens: 1, cost_usd: c },
      }), null, 0, opts)?.costUsd;
    expect(cost(-0.1)).toBeNull();
    expect(cost("0.5")).toBeNull();
    expect(cost(0)).toBe(0);
    expect(cost(0.5)).toBe(0.5);
  });

  it("a non-finite ratio is not printed as a tax", () => {
    const t = (arm: string, costUsd: number): Trial => tr(arm, "T", 0, true, { costUsd });
    const tiny = renderTable(summarize([t("a", Number.MIN_VALUE), t("b", 1)], "a", "b", { resamples: 50 }), "a", "b");
    expect(tiny).not.toContain("harness tax");
    expect(tiny).not.toContain("n/ax");
    expect(tiny).toContain("similar success: no cost data, so no tax");
    const base = summarize([t("a", 1), t("b", 1)], "a", "b", { resamples: 50 });
    const inf: Summary = { ...base, tax: { similar: true, conclusive: true, tax: Infinity, dearer: "b" } };
    expect(renderTable(inf, "a", "b")).toContain("similar success: no cost data, so no tax");
    const nan: Summary = { ...base, tax: { similar: true, conclusive: true, tax: NaN, dearer: "b" } };
    expect(renderTable(nan, "a", "b")).toContain("similar success: no cost data, so no tax");
  });

  it("a negative cost in a summary does not claim the cheaper arm costs 0", () => {
    const t = (arm: string, costUsd: number): Trial => tr(arm, "T", 0, true, { costUsd });
    const text = renderTable(summarize([t("a", -0.1), t("b", 0.25)], "a", "b", { resamples: 50 }), "a", "b");
    expect(text).not.toContain("costs 0");
    expect(text).toContain("similar success: no cost data, so no tax");
  });
});

describe("renderTable paired detail line", () => {
  const detail = (text: string): string | undefined => text.split("\n").find((l) => l.startsWith("paired tasks:"));

  it("prints counts, sign test p, sd and tasks needed after the tax line", () => {
    // a solves only t3, b solves all: d = b - a = 1, 1, 0 -> better/worse/tied 2/0/1.
    // Sign test: n = 2 untied, 2 * P(X <= 0) = 2 * 1/4 = 0.5. sd: mean 2/3, squares 6/9, / 2 = 1/3, sqrt = 0.577.
    // Tasks needed: 2.801585^2 * (1/3) / 0.1^2 = 261.63 -> 262.
    const ts = [
      tr("a", "t1", 0, false), tr("a", "t2", 0, false), tr("a", "t3", 0, true),
      tr("b", "t1", 0, true), tr("b", "t2", 0, true), tr("b", "t3", 0, true),
    ];
    const text = renderTable(summarize(ts, "a", "b", { resamples: 50 }), "a", "b", 3);
    expect(detail(text)).toBe(
      "paired tasks: 3, better/worse/tied: 2/0/1, sign test p=0.500, sd of task differences: 0.577, tasks needed for 10 points: 262",
    );
    const lines = text.split("\n");
    expect(lines[lines.length - 3]).toBe(detail(text));
    expect(lines[lines.length - 2]).toBe(
      "power: underpowered, 2 untied tasks cannot reach p<0.05 (smallest possible p=0.500)",
    );
    expect(lines[lines.length - 1]).toBe("skipped directories: 3");
    expect(lines[lines.length - 4]).toMatch(/^similar success|^not similar|^cannot tell|^harness tax/);
  });

  it("prints n/a where values are null and leaves the other lines unchanged", () => {
    const text = renderTable(summarize([tr("a", "t", 0, true), tr("b", "t", 0, true)], "a", "b", { resamples: 50 }), "a", "b");
    expect(detail(text)).toBe(
      "paired tasks: 1, better/worse/tied: 0/0/1, sign test p=n/a, sd of task differences: n/a, tasks needed for 10 points: n/a",
    );
    // Every line of the output pinned as literals, so a change to any of them fails here.
    expect(text.split("\n")).toEqual([
      "metric                                      a                     b",
      "-----------------------  --------------------  --------------------",
      "trials                                      1                     1",
      "trials (scored/errored)               1 (1/0)               1 (1/0)",
      "tasks                                       1                     1",
      "tasks below k                               1                     1",
      "success rate                            1.000                 1.000",
      "task-weighted success    1.000 [1.000, 1.000]  1.000 [1.000, 1.000]",
      "pass^k                                    n/a                   n/a",
      "pass@k                                    n/a                   n/a",
      "cost per run (USD)                        n/a                   n/a",
      "tokens per solved                         n/a                   n/a",
      "merge-ready                               n/a                   n/a",
      "trustworthy                               n/a                   n/a",
      "turns                                     n/a                   n/a",
      "duration (s)                              n/a                   n/a",
      "flip rate                                 n/a                   n/a",
      "disagreement                              n/a                   n/a",
      "",
      "paired difference (a - b) over 1 tasks: 0.000 [0.000, 0.000], p = 1.000",
      "similar success: no cost data, so no tax",
      "paired tasks: 1, better/worse/tied: 0/0/1, sign test p=n/a, sd of task differences: n/a, tasks needed for 10 points: n/a",
      "power: underpowered, 0 untied tasks cannot reach p<0.05 (smallest possible p=1.000)",
      "skipped directories: 0",
    ]);
    expect(text).not.toMatch(/NaN|null|undefined/);
  });
});

describe("renderTable power line", () => {
  const power = (text: string): string[] => text.split("\n").filter((l) => l.startsWith("power:"));
  /** n tasks; arm a solves the first `aSolves`, arm b the first `bSolves` (1 run each). */
  const pair = (n: number, aSolves: (i: number) => boolean, bSolves: (i: number) => boolean): Trial[] =>
    Array.from({ length: n }, (_, i) => [tr("a", `t${i}`, 0, aSolves(i)), tr("b", `t${i}`, 0, bSolves(i))]).flat();

  it("5 untied tasks are underpowered: the smallest possible p is 0.0625", () => {
    const text = renderTable(summarize(pair(5, () => false, () => true), "a", "b", { resamples: 50 }), "a", "b");
    expect(power(text)).toEqual(["power: underpowered, 5 untied tasks cannot reach p<0.05 (smallest possible p=0.063)"]);
    const lines = text.split("\n");
    expect(lines[lines.findIndex((l) => l.startsWith("paired tasks:")) + 1]).toBe(power(text)[0]);
  });

  it("6 untied tasks can reach p<0.05, whichever way they split; tied tasks do not count", () => {
    // 4 better, 2 worse, 3 tied: untied = 6, smallest possible p = 2 / 64 = 0.03125.
    const ts = pair(9, (i) => i >= 4, (i) => i < 4 || i >= 6);
    const text = renderTable(summarize(ts, "a", "b", { resamples: 50 }), "a", "b");
    expect(text).toContain("better/worse/tied: 4/2/3");
    expect(power(text)).toEqual(["power: 6 untied tasks, smallest possible p=0.031"]);
  });
});

describe("renderTable errored-trials warning", () => {
  const warnings = (text: string): string[] => text.split("\n").filter((l) => l.startsWith("warning:"));
  /** 100 trials of one arm over 100 tasks, the first `errored` of them errored. */
  const armTrials = (arm: string, errored: number): Trial[] =>
    Array.from({ length: 100 }, (_, i) => tr(arm, `t${i}`, 0, true, i < errored ? { errored: true } : {}));
  const render = (aErrored: number, bErrored: number): string =>
    renderTable(summarize([...armTrials("a", aErrored), ...armTrials("b", bErrored)], "a", "b", { resamples: 50 }), "a", "b", 4);

  it("is printed for an arm above 20% errored, between the power line and the skipped line", () => {
    const text = render(21, 0);
    expect(warnings(text)).toEqual([
      "warning: a has 21 of 100 trials errored (21.0%), above the 20% limit; treat this comparison as void",
    ]);
    const lines = text.split("\n");
    expect(lines[lines.length - 3]).toMatch(/^power: /);
    expect(lines[lines.length - 2]).toBe(warnings(text)[0]);
    expect(lines[lines.length - 1]).toBe("skipped directories: 4");
  });

  it("is not printed at exactly 20%", () => {
    expect(warnings(render(20, 20))).toEqual([]);
  });

  it("is decided for each arm on its own", () => {
    expect(warnings(render(20, 21))).toEqual([
      "warning: b has 21 of 100 trials errored (21.0%), above the 20% limit; treat this comparison as void",
    ]);
    const both = render(21, 50);
    expect(warnings(both)).toEqual([
      "warning: a has 21 of 100 trials errored (21.0%), above the 20% limit; treat this comparison as void",
      "warning: b has 50 of 100 trials errored (50.0%), above the 20% limit; treat this comparison as void",
    ]);
    const lines = both.split("\n");
    expect(lines.slice(-3)).toEqual([...warnings(both), "skipped directories: 4"]);
  });
});
