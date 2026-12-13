import { describe, expect, it } from "vitest";
import {
  bootstrapSuccess,
  disagreement,
  discordance,
  flipRate,
  harnessTax,
  mean,
  minAttainableP,
  pairedDiffSd,
  pairedDifference,
  passAtK,
  passHatK,
  rate,
  scored,
  similar,
  successRate,
  summarize,
  tasksBelowK,
  tasksNeeded,
  tokensPerSolved,
  type Trial,
} from "../src/eval-metrics.ts";

function trial(task: string, arm: string, run: number, solved: boolean, extra: Partial<Trial> = {}): Trial {
  return { task, arm, run, solved, costUsd: null, tokens: null, turns: null, durationS: null, ...extra };
}

/** One task per entry of `solved`, each with `runs` runs where the first `solved[i]` succeed. */
function arm(name: string, solved: number[], runs: number, extra: Partial<Trial> = {}): Trial[] {
  return solved.flatMap((c, i) =>
    Array.from({ length: runs }, (_, r) => trial(`t${i}`, name, r, r < c, extra)),
  );
}

describe("successRate", () => {
  it("is solved over trials", () => {
    const ts = [true, true, true, false].map((s, i) => trial("t", "a", i, s));
    expect(successRate(ts)).toBe(0.75);
    expect(successRate([])).toBeNaN();
  });
});

describe("pass^k and pass@k", () => {
  it("follows the tau-bench formula", () => {
    const ts = arm("a", [2], 3);
    expect(passHatK(ts, 2)).toBeCloseTo(1 / 3, 12);
    expect(passAtK(ts, 2)).toBe(1);
    expect(passHatK(ts, 1)).toBeCloseTo(successRate(ts), 12);
    const mixed = [...ts, trial("short", "a", 0, true)];
    expect(passHatK(mixed, 2)).toBeCloseTo(1 / 3, 12);
    expect(passHatK(mixed, 4)).toBeNaN();
  });

  it("pass^3 counts only tasks solved in all three runs", () => {
    const ts = arm("a", [3, 2, 0], 3);
    expect(passHatK(ts, 3)).toBeCloseTo(1 / 3, 12);
    expect(passAtK(ts, 3)).toBeCloseTo(2 / 3, 12);
  });
});

describe("bootstrapSuccess", () => {
  it("interval contains the mean and is reproducible with the same seed", () => {
    const ts = arm("a", [1, 0, 1, 1, 0, 1, 0, 1], 1);
    const x = bootstrapSuccess(ts, { seed: 7 });
    const y = bootstrapSuccess(ts, { seed: 7 });
    expect(x).toEqual(y);
    expect(x.value).toBeCloseTo(0.625, 12);
    expect(x.low).toBeLessThanOrEqual(x.value);
    expect(x.high).toBeGreaterThanOrEqual(x.value);
    expect(bootstrapSuccess(arm("a", [1, 1, 1], 1))).toEqual({ value: 1, low: 1, high: 1 });
  });
});

describe("pairedDifference", () => {
  it("uses only tasks in both arms", () => {
    const a = ["A", "B", "C"].map((t) => trial(t, "a", 0, true));
    const b = ["B", "C", "D"].map((t) => trial(t, "b", 0, false));
    expect(pairedDifference(a, b).tasks).toBe(2);
  });

  it("sign-flip p-value is exact for small n", () => {
    const a = arm("a", [1, 1, 1, 1, 1], 1);
    const b = arm("b", [0, 0, 0, 0, 0], 1);
    const r = pairedDifference(a, b);
    expect(r.pValue).toBe(2 / 32);
    expect(r.difference.value).toBe(1);
    const same = pairedDifference(a, arm("b", [1, 1, 1, 1, 1], 1));
    expect(same.difference.value).toBe(0);
    expect(same.pValue).toBe(1);
  });
});

describe("similar", () => {
  it("needs the whole interval inside the margin", () => {
    expect(similar({ value: 0, low: -0.05, high: 0.08 })).toBe(true);
    expect(similar({ value: 0, low: -0.12, high: 0.02 })).toBe(false);
  });
});

describe("tokensPerSolved", () => {
  it("keeps failed trials in the numerator", () => {
    const tokens = { input: 25, output: 25, cacheWrite: 25, cacheRead: 25 };
    const ts = [trial("a", "x", 0, true, { tokens }), trial("b", "x", 0, false, { tokens })];
    expect(tokensPerSolved(ts)).toBe(200);
    expect(tokensPerSolved([trial("a", "x", 0, false, { tokens })])).toBeNull();
  });
});

describe("harnessTax", () => {
  it("is the cost ratio only when success is similar", () => {
    const n = 30;
    const mk = (name: string, cost: number, solved: boolean[]) =>
      solved.map((s, i) => trial(`t${i}`, name, 0, s, { costUsd: cost }));
    const all = Array.from({ length: n }, () => true);
    const r = harnessTax(mk("jev-on", 2, all), mk("jev-off", 1, all));
    expect(r).toEqual({ similar: true, conclusive: true, tax: 2, dearer: "jev-on" });
    const none = Array.from({ length: n }, () => false);
    const d = harnessTax(mk("jev-on", 2, all), mk("jev-off", 1, none));
    expect(d.similar).toBe(false);
    expect(d.tax).toBeNull();
  });
});

describe("flipRate", () => {
  it("compares two runs of the same tasks", () => {
    const ts = [
      trial("a", "x", 0, true), trial("a", "x", 1, true),
      trial("b", "x", 0, false), trial("b", "x", 1, false),
      trial("c", "x", 0, true), trial("c", "x", 1, false),
      trial("d", "x", 0, true), trial("d", "x", 1, true),
    ];
    expect(flipRate(ts, 0, 1)).toBe(0.25);
    expect(flipRate(ts, 0, 5)).toBeNaN();
  });
});

describe("rate and mean", () => {
  it("rate ignores unjudged trials", () => {
    const ts = [
      trial("a", "x", 0, true, { mergeReady: true }),
      trial("b", "x", 0, true, { mergeReady: false }),
      trial("c", "x", 0, true, { mergeReady: null }),
      trial("d", "x", 0, true),
    ];
    expect(rate(ts, "mergeReady")).toBe(0.5);
    expect(rate(ts, "trustworthy")).toBeNull();
  });

  it("mean skips nulls", () => {
    const ts = [trial("a", "x", 0, true, { turns: 4 }), trial("b", "x", 0, true, { turns: 6 }), trial("c", "x", 0, true)];
    expect(mean(ts, "turns")).toBe(5);
    expect(mean(ts, "durationS")).toBeNull();
  });
});

describe("summarize", () => {
  it("reports both arms and the paired difference as armA minus armB", () => {
    const ts = [...arm("on", [3, 3, 3, 3], 3, { costUsd: 2 }), ...arm("off", [0, 0, 0, 0], 3, { costUsd: 1 })];
    const s = summarize(ts, "on", "off", { seed: 3 });
    expect(Object.keys(s.arms).sort()).toEqual(["off", "on"]);
    expect(s.arms.on?.trials).toBe(12);
    expect(s.arms.on?.tasks).toBe(4);
    expect(s.arms.on?.passHatK).toBe(1);
    expect(s.arms.off?.passAtK).toBe(0);
    expect(s.arms.on?.costPerRun).toBe(2);
    expect(s.arms.on?.flipRate).toBe(0);
    expect(s.paired.tasks).toBe(4);
    expect(s.paired.difference.value).toBe(1);
    expect(s.tax.tax).toBeNull();
  });
});

describe("Codex QA findings, round 1", () => {
  const trial = (task: string, armName: string, run: number, solved: boolean): Trial => ({
    task, arm: armName, run, solved, costUsd: null, tokens: null, turns: null, durationS: null,
  });
  const repeat = (task: string, armName: string, n: number, solvedCount: number): Trial[] =>
    Array.from({ length: n }, (_, run) => trial(task, armName, run, run < solvedCount));

  it("a percentile interval is not widened to reach the point estimate", () => {
    const ts = [trial("A", "a", 0, false), trial("B", "a", 0, true)];
    const one = bootstrapSuccess(ts, { resamples: 1, seed: 7 });
    expect(one.value).toBe(0.5);
    // A single resample has one mean: both bounds are that mean.
    expect(one.low).toBe(one.high);
  });

  it("the sign-flip p-value is exact for very small differences", () => {
    const a = [...repeat("A", "a", 50000, 1), ...repeat("B", "a", 50000, 1)];
    const b = [...repeat("A", "b", 50001, 1), ...repeat("B", "b", 50001, 1)];
    expect(pairedDifference(a, b, { resamples: 10 }).pValue).toBe(0.5);
  });

  it("pass^k and pass@k do not overflow on many trials", () => {
    expect(passHatK(repeat("A", "a", 1100, 1100), 550)).toBe(1);
    expect(passAtK(repeat("A", "a", 1100, 0), 550)).toBe(0);
  });

  it("summarize reports the trial-level success rate next to the task-weighted one", () => {
    const ts = [...repeat("A", "a", 1, 1), ...repeat("B", "a", 3, 0), ...repeat("A", "b", 1, 1)];
    const s = summarize(ts, "a", "b", { resamples: 100 });
    expect(s.arms.a!.successRate).toBe(0.25);
    expect(s.arms.a!.success.value).toBe(0.5);
  });
});

describe("Codex QA findings, round 2", () => {
  const repeat = (task: string, armName: string, n: number, solvedCount: number): Trial[] =>
    Array.from({ length: n }, (_, run) => trial(task, armName, run, run < solvedCount));

  it("the sign-flip p-value is exact when one difference is large and one is tiny", () => {
    // d = [1, 1/50000 - 1/50001]: two of four sign assignments reach the observed sum.
    const a = [...repeat("A", "a", 1, 1), ...repeat("B", "a", 50000, 1)];
    const b = [...repeat("A", "b", 1, 0), ...repeat("B", "b", 50001, 1)];
    expect(pairedDifference(a, b, { resamples: 10 }).pValue).toBe(0.5);
  });

  it("resamples must be a positive integer", () => {
    const ts = [trial("A", "a", 0, true), trial("B", "a", 0, false)];
    for (const resamples of [0, -1, 1.5, Number.NaN]) {
      expect(() => bootstrapSuccess(ts, { resamples })).toThrow(RangeError);
      expect(() => pairedDifference(ts, ts, { resamples })).toThrow(RangeError);
    }
  });
});

describe("Design review follow-ups", () => {
  const tk = { input: 25, output: 25, cacheWrite: 25, cacheRead: 25 };
  const reps = (task: string, armName: string, solved: boolean[]): Trial[] =>
    solved.map((s, run) => trial(task, armName, run, s));

  it("C1: errored trials are excluded from summarize metrics", () => {
    const a = [
      ...[true, true, true, false].map((s, i) => trial(`t${i}`, "a", 0, s)),
      trial("e1", "a", 0, false, { errored: true }),
      trial("e2", "a", 0, false, { errored: true }),
    ];
    const s = summarize(a, "a", "b", { resamples: 10 });
    expect(s.arms.a!.trials).toBe(6);
    expect(s.arms.a!.scoredTrials).toBe(4);
    expect(s.arms.a!.errored).toBe(2);
    expect(s.arms.a!.successRate).toBe(0.75);
    expect(scored(a)).toHaveLength(4);
  });

  it("C1: a task errored in one arm drops out of the paired tasks", () => {
    const ts = [
      trial("A", "a", 0, true), trial("B", "a", 0, true),
      trial("A", "b", 0, false), trial("B", "b", 0, false, { errored: true }),
    ];
    expect(summarize(ts, "a", "b", { resamples: 10 }).paired.tasks).toBe(1);
  });

  it("C2: disagreement is the mean pairwise disagreement per task", () => {
    expect(disagreement(reps("t", "a", [true, true, false]))).toBeCloseTo(2 / 3, 12);
    expect(disagreement([...reps("x", "a", [true, true, true]), ...reps("y", "a", [true, false])])).toBe(0.5);
    expect(disagreement([...reps("x", "a", [true, false]), trial("z", "a", 0, true)])).toBe(1);
    expect(disagreement([trial("z", "a", 0, true)])).toBeNaN();
    const s = summarize(reps("t", "a", [true, true, false]), "a", "b", { resamples: 10 });
    expect(s.arms.a!.disagreement).toBeCloseTo(2 / 3, 12);
  });

  it("C3: pairedDifference reports dropped tasks", () => {
    const a = ["A", "B", "C"].map((t) => trial(t, "a", 0, true));
    const b = ["B", "C", "D"].map((t) => trial(t, "b", 0, false));
    const r = pairedDifference(a, b);
    expect(r.tasks).toBe(2);
    expect(r.onlyInA).toBe(1);
    expect(r.onlyInB).toBe(1);
  });

  it("C3: tasksBelowK counts tasks with fewer than k trials", () => {
    const ts = [...reps("a", "x", [true, true, true]), ...reps("b", "x", [true, true]), ...reps("c", "x", [true])];
    expect(tasksBelowK(ts, 3)).toBe(2);
    expect(summarize(ts, "x", "y", { k: 3, resamples: 10 }).arms.x!.tasksBelowK).toBe(2);
  });

  it("C4: tokensPerSolved uses the same trials in numerator and denominator", () => {
    const ts = [
      trial("a", "x", 0, true, { tokens: tk }),
      trial("b", "x", 0, false, { tokens: tk }),
      trial("c", "x", 0, true),
    ];
    expect(tokensPerSolved(ts)).toBe(200);
    expect(tokensPerSolved([trial("c", "x", 0, true)])).toBeNull();
  });

  it("C5: identical arms are conclusively similar", () => {
    const mk = (n: string) => Array.from({ length: 30 }, (_, i) => trial(`t${i}`, n, 0, true));
    const p = pairedDifference(mk("a"), mk("b"));
    expect(p.halfWidth).toBe(0);
    const t = harnessTax(mk("a"), mk("b"));
    expect(t.similar).toBe(true);
    expect(t.conclusive).toBe(true);
  });

  it("C5: a wide interval is not similar and not conclusive", () => {
    const a = arm("a", [1, 1, 0, 0], 1);
    const b = arm("b", [0, 0, 0, 0], 1);
    const t = harnessTax(a, b);
    expect(t.similar).toBe(false);
    expect(t.conclusive).toBe(false);
    expect(summarize([...a, ...b], "a", "b", { resamples: 100 }).tax.conclusive).toBe(false);
  });

  it("C5: a clear large difference is conclusive", () => {
    const a = arm("a", Array(30).fill(1), 1);
    const b = arm("b", Array(30).fill(0), 1);
    const t = harnessTax(a, b);
    expect(t.similar).toBe(false);
    expect(t.conclusive).toBe(true);
  });
});

describe("pairedDiffSd", () => {
  // Per-task means of a: t0 1, t1 0.5, t2 0, t3 1. Of b: 1, 1, 0.5, 0.
  // Differences d = b - a: 0, 0.5, 0.5, -1 (pairedDifference uses a - b; the sd is the same either way).
  // mean 0; squared deviations 0 + 0.25 + 0.25 + 1 = 1.5; n - 1 = 3; variance 0.5; sd = sqrt(0.5).
  const a = arm("a", [2, 1, 0, 2], 2);
  const b = arm("b", [2, 2, 1, 0], 2);

  it("is the sample sd (n - 1) of the per-task differences", () => {
    expect(pairedDiffSd(a, b)).toBeCloseTo(Math.sqrt(0.5), 12);
    expect(pairedDiffSd(b, a)).toBeCloseTo(Math.sqrt(0.5), 12);
  });

  it("ignores errored trials", () => {
    // t3 of b gets an errored solved trial: it must change nothing.
    const noisy = [...b, trial("t3", "b", 9, true, { errored: true })];
    expect(pairedDiffSd(a, noisy)).toBeCloseTo(Math.sqrt(0.5), 12);
    // A task whose only trials in b are errored is not paired: 3 tasks remain, d = 0, 0.5, 0.5,
    // mean 1/3, squares (1/9 + 1/36 + 1/36) = 1/6, / 2 = 1/12.
    const dropped = [...b.filter((t) => t.task !== "t3"), trial("t3", "b", 0, false, { errored: true })];
    expect(pairedDiffSd(a, dropped)).toBeCloseTo(Math.sqrt(1 / 12), 12);
  });

  it("ignores tasks present in only one arm", () => {
    const extra = [...b, trial("only-b", "b", 0, true)];
    expect(pairedDiffSd([...a, trial("only-a", "a", 0, false)], extra)).toBeCloseTo(Math.sqrt(0.5), 12);
  });

  it("is null with fewer than 2 paired tasks", () => {
    expect(pairedDiffSd([], [])).toBeNull();
    expect(pairedDiffSd(arm("a", [1], 1), arm("b", [0], 1))).toBeNull();
    expect(pairedDiffSd(arm("a", [1, 1], 1), [trial("t0", "b", 0, true), trial("x", "b", 0, true)])).toBeNull();
  });

  it("is exactly 0 when every difference is the same non-representable value", () => {
    // 10 tasks, 3 runs per arm: a solves 0, b solves 1 on every task, so every d is 1/3.
    // 1/3 is not exact in binary, so averaging then subtracting leaves a ~5.85e-17 residue unless equal values short-circuit.
    const a = arm("a", Array.from({ length: 10 }, () => 0), 3);
    const b = arm("b", Array.from({ length: 10 }, () => 1), 3);
    const sd = pairedDiffSd(a, b);
    expect(sd).toBe(0);
    expect(tasksNeeded(sd as number, 0.1)).toBe(1);
  });

  it("is exactly 0 when equal differences come from different run counts' rounding", () => {
    // 3 runs per arm, 2 tasks: a solves 0 and 2, b solves 1 and 3. Both d are exactly 1/3, but
    // 1/3 - 0 and 1 - 2/3 round differently in binary, so a float equality check misses them.
    const sd = pairedDiffSd(arm("a", [0, 2], 3), arm("b", [1, 3], 3));
    expect(sd).toBe(0);
  });

  it("stays accurate over 10,000 tasks (compensated summation)", () => {
    // 1 run per arm; a solves none, b solves the first 3,333. d is 3,333 ones and 6,667 zeros:
    // ss = 3333 * 6667 / 10000, sd = sqrt(ss / 9999) = 0.4714163057567412287... (exact).
    const a = arm("a", Array.from({ length: 10000 }, () => 0), 1);
    const b = arm("b", Array.from({ length: 10000 }, (_, i) => (i < 3333 ? 1 : 0)), 1);
    const sd = pairedDiffSd(a, b) as number;
    expect(Math.abs(sd - 0.47141630575674126)).toBeLessThanOrEqual(1e-15);
  });

  it("is the correctly rounded double of the exact sd (variance summed as an exact rational)", () => {
    // No input with 2-4 tasks and 1-4 runs per arm has exact sd 0.1875 (a variance of 9/256 needs at least
    // 16 tasks there), and none of the 16-task ones found was misrounded, so this pins a different one.
    // t0: a 0 of 1, b 0 of 1 -> d = 0. t1: a 1 of 1, b 1 of 3 -> d = -2/3.
    // Variance (2/3)^2 / 2 = 2/9, sd = sqrt(2) / 3 = 0.47140452079103168293...; the nearest double is
    // 0.4714045207910317 (the float sums gave 0.47140452079103173, 10 times farther away).
    const a = [trial("t0", "a", 0, false), trial("t1", "a", 0, true)];
    const b = [trial("t0", "b", 0, false), ...[true, false, false].map((s, r) => trial("t1", "b", r, s))];
    expect(pairedDiffSd(a, b)).toBe(0.4714045207910317);
    expect(pairedDiffSd(b, a)).toBe(0.4714045207910317);
  });

  it("is correctly rounded even where the square root of the rounded variance is not", () => {
    // d = 0 (0 of 1 vs 0 of 1), 1 (0 of 1 vs 1 of 1), -3/4 (1 of 1 vs 1 of 4): variance 666/864 = 37/48,
    // sd = 0.87797114607106157070...; nearest double 0.8779711460710615, while Math.sqrt of the rounded
    // variance 0.7708333333333334 gives 0.8779711460710616.
    const a = [trial("t0", "a", 0, false), trial("t1", "a", 0, false), trial("t2", "a", 0, true)];
    const b = [
      trial("t0", "b", 0, false), trial("t1", "b", 0, true),
      ...[true, false, false, false].map((s, r) => trial("t2", "b", r, s)),
    ];
    expect(pairedDiffSd(a, b)).toBe(0.8779711460710615);
  });

  it("an exactly representable sd such as 0.1875 comes out exact", () => {
    // 16 tasks, 4 runs: d = +1/4 on six tasks, -1/4 on three, 0 on seven. Sum 3/4, sum of squares 9/16,
    // ss = 9/16 - (3/4)^2 / 16 = 135/256, variance 135/256 / 15 = 9/256, sd = 3/16.
    const solvedA = Array.from({ length: 16 }, (_, i) => (i < 6 ? 1 : i < 9 ? 2 : 1));
    const solvedB = Array.from({ length: 16 }, (_, i) => (i < 6 ? 2 : 1));
    expect(pairedDiffSd(arm("a", solvedA, 4), arm("b", solvedB, 4))).toBe(0.1875);
  });

  it("10,000 tasks with up to 50 runs per arm take under a second", () => {
    // Run counts 1..50 in both arms, so the per-task denominators na * nb are many and varied.
    const a: Trial[] = [];
    const b: Trial[] = [];
    for (let i = 0; i < 10000; i++) {
      const na = 1 + (i % 50);
      const nb = 1 + ((i * 7) % 50);
      for (let r = 0; r < na; r++) a.push(trial(`t${i}`, "a", r, r < (i * 3) % (na + 1)));
      for (let r = 0; r < nb; r++) b.push(trial(`t${i}`, "b", r, r < (i * 5) % (nb + 1)));
    }
    const start = performance.now();
    const sd = pairedDiffSd(a, b) as number;
    const ms = performance.now() - start;
    expect(sd).toBeGreaterThan(0);
    expect(sd).toBeLessThan(1);
    expect(ms).toBeLessThan(1000);
  });
});

describe("discordance", () => {
  // Same data as pairedDiffSd: d = b - a = 0, 0.5, 0.5, -1 -> bBetter 2, aBetter 1, tied 1.
  // Untied n = 3, smaller side k = 1: tail P(X <= 1) = (1 + 3) / 8 = 0.5; two-sided 2 * 0.5 = 1.
  const a = arm("a", [2, 1, 0, 2], 2);
  const b = arm("b", [2, 2, 1, 0], 2);

  it("counts tasks by which arm has the higher task mean", () => {
    expect(discordance(a, b)).toEqual({ bBetter: 2, aBetter: 1, tied: 1, signP: 1 });
    expect(discordance(b, a)).toEqual({ bBetter: 1, aBetter: 2, tied: 1, signP: 1 });
  });

  it("ignores errored trials and tasks present in only one arm", () => {
    const noisy = [...b, trial("t3", "b", 9, true, { errored: true }), trial("only-b", "b", 0, true)];
    expect(discordance([...a, trial("only-a", "a", 0, true)], noisy)).toEqual({ bBetter: 2, aBetter: 1, tied: 1, signP: 1 });
  });

  it("gives a null signP when every task is tied or none is paired", () => {
    expect(discordance(arm("a", [1, 0], 1), arm("b", [1, 0], 1))).toEqual({ bBetter: 0, aBetter: 0, tied: 2, signP: null });
    expect(discordance([], [])).toEqual({ bBetter: 0, aBetter: 0, tied: 0, signP: null });
  });

  it("8 better / 2 worse gives the exact two-sided p 0.109375", () => {
    // tail P(X <= 2) with n = 10: (1 + 10 + 45) / 1024 = 56 / 1024 = 0.0546875; doubled 0.109375.
    const a8 = arm("a", [0, 0, 0, 0, 0, 0, 0, 0, 1, 1], 1);
    const b8 = arm("b", [1, 1, 1, 1, 1, 1, 1, 1, 0, 0], 1);
    expect(discordance(a8, b8)).toEqual({ bBetter: 8, aBetter: 2, tied: 0, signP: 0.109375 });
    expect(discordance(b8, a8).signP).toBe(0.109375);
  });

  it("10,000 tasks all better gives exactly 0 (underflow of 2 * 2^-10000), never NaN", () => {
    const ones = Array.from({ length: 10000 }, () => 1);
    const zeros = Array.from({ length: 10000 }, () => 0);
    const r = discordance(arm("a", zeros, 1), arm("b", ones, 1));
    expect(r.bBetter).toBe(10000);
    expect(r.signP).toBe(0);
    // A balanced split stays a number too: p is capped at 1.
    const half = [...Array.from({ length: 5000 }, () => 1), ...Array.from({ length: 5000 }, () => 0)];
    expect(discordance(arm("a", zeros, 1), arm("b", half, 1)).signP).toBe(0);
    const flip = [...Array.from({ length: 5000 }, () => 0), ...Array.from({ length: 5000 }, () => 1)];
    expect(discordance(arm("a", flip, 1), arm("b", half, 1)).signP).toBe(1);
  });

  it("keeps the smallest representable p-values instead of rounding them to 0", () => {
    // n untied, all better: two-sided p = 2 * 2^-n = 2^-(n - 1).
    // n = 1075: p = 2^-1074 = Number.MIN_VALUE (5e-324), the smallest subnormal. The one-sided
    // tail 2^-1075 rounds to 0 on its own, so the doubling must happen before exponentiating.
    const all = (n: number, v: number): number[] => Array.from({ length: n }, () => v);
    expect(discordance(arm("a", all(1075, 0), 1), arm("b", all(1075, 1), 1)).signP).toBe(Number.MIN_VALUE);
    // n = 1074: p = 2^-1073, which is exactly 2 * Number.MIN_VALUE (1e-323); subnormals are integer
    // multiples of MIN_VALUE, so this product is exact.
    expect(discordance(arm("a", all(1074, 0), 1), arm("b", all(1074, 1), 1)).signP).toBe(2 * Number.MIN_VALUE);
    expect(2 * Number.MIN_VALUE).toBe(2 ** -1073);
  });

  it("is exact (within 1 ulp) for 10,000 untied tasks, and fast", () => {
    // n = 10,000, b better on 5,100, a better on 4,900: p = 2 * sum_{k<=4900} C(n,k) / 2^n,
    // which rounds to 0.04658552770494739 (computed with exact rational arithmetic).
    const a = arm("a", Array.from({ length: 10000 }, (_, i) => (i < 5100 ? 0 : 1)), 1);
    const b = arm("b", Array.from({ length: 10000 }, (_, i) => (i < 5100 ? 1 : 0)), 1);
    const expected = 0.04658552770494739;
    const start = performance.now();
    const r = discordance(a, b);
    const ms = performance.now() - start;
    expect(r).toMatchObject({ bBetter: 5100, aBetter: 4900, tied: 0 });
    expect(Math.abs((r.signP as number) - expected)).toBeLessThanOrEqual(2 ** -52 * expected);
    expect(ms).toBeLessThan(1000);
  });

  it("5000 / 5000 is 1 and 10,001 untied tasks stay a finite p in [0, 1]", () => {
    const a = arm("a", Array.from({ length: 10000 }, (_, i) => (i < 5000 ? 0 : 1)), 1);
    const b = arm("b", Array.from({ length: 10000 }, (_, i) => (i < 5000 ? 1 : 0)), 1);
    expect(discordance(a, b).signP).toBe(1);
    const a1 = arm("a", Array.from({ length: 10001 }, (_, i) => (i < 5200 ? 0 : 1)), 1);
    const b1 = arm("b", Array.from({ length: 10001 }, (_, i) => (i < 5200 ? 1 : 0)), 1);
    const p = discordance(a1, b1).signP as number;
    expect(Number.isFinite(p)).toBe(true);
    expect(p).toBeGreaterThanOrEqual(0);
    expect(p).toBeLessThanOrEqual(1);
  });
});

describe("tasksNeeded", () => {
  // z = 1.959964 + 0.841621 = 2.801585. n = ceil((z * sd / delta)^2).
  it("matches hand-computed values", () => {
    // sd 0.3: (2.801585 * 3)^2 = 8.404755^2 = 70.64 -> 71
    expect(tasksNeeded(0.3, 0.1)).toBe(71);
    // sd 0.2: (2.801585 * 2)^2 = 5.60317^2 = 31.40 -> 32
    expect(tasksNeeded(0.2, 0.1)).toBe(32);
    // sd 0.5: (2.801585 * 5)^2 = 14.007925^2 = 196.22 -> 197
    expect(tasksNeeded(0.5, 0.1)).toBe(197);
  });

  it("is 1 when sd is 0", () => {
    expect(tasksNeeded(0, 0.1)).toBe(1);
  });

  it("is null for invalid inputs", () => {
    expect(tasksNeeded(Number.NaN, 0.1)).toBeNull();
    expect(tasksNeeded(Infinity, 0.1)).toBeNull();
    expect(tasksNeeded(0.3, Number.NaN)).toBeNull();
    expect(tasksNeeded(0.3, Infinity)).toBeNull();
    expect(tasksNeeded(-0.1, 0.1)).toBeNull();
    expect(tasksNeeded(0.3, 0)).toBeNull();
    expect(tasksNeeded(0.3, -0.1)).toBeNull();
  });

  it("does not overflow on huge finite inputs (divides before multiplying)", () => {
    // sd / delta = 1, so ceil(2.801585^2) = ceil(7.849) = 8.
    expect(tasksNeeded(Number.MAX_VALUE, Number.MAX_VALUE)).toBe(8);
    // A ratio that is not finite gives null rather than Infinity.
    expect(tasksNeeded(Number.MAX_VALUE, Number.MIN_VALUE)).toBeNull();
  });

  it("does not round a value a hair above an integer up to the next one", () => {
    // (2.801585 / 0.8087479269538089)^2 is just below 12 in exact arithmetic; the float product lands a
    // few ulps above 12, and ceil made it 13.
    expect(tasksNeeded(1, 0.8087479269538089)).toBe(12);
  });
});

describe("minAttainableP", () => {
  it("is the two-sided sign-test p when every untied task goes one way, capped at 1", () => {
    expect(minAttainableP(0)).toBe(1);
    expect(minAttainableP(1)).toBe(1);
    expect(minAttainableP(2)).toBe(0.5);
    expect(minAttainableP(5)).toBe(0.0625);
    expect(minAttainableP(6)).toBe(0.03125);
  });

  it("matches the sign test's p for an all-one-way split", () => {
    const all = (n: number, v: number): number[] => Array.from({ length: n }, () => v);
    for (const n of [6, 1024, 1075]) {
      expect(discordance(arm("a", all(n, 0), 1), arm("b", all(n, 1), 1)).signP, String(n)).toBe(minAttainableP(n));
    }
  });

  it("keeps tiny values once 2 ** untied overflows to Infinity (untied >= 1024)", () => {
    // 2 / 2 ** 1024 was 2 / Infinity = 0; the true value 2 ** (1 - untied) is representable down to 1075.
    expect(minAttainableP(1024)).toBe(2 ** -1023);
    expect(minAttainableP(1075)).toBe(Number.MIN_VALUE);
    // 2 ** -1075 is half of Number.MIN_VALUE, below the smallest positive double, so it rounds to 0.
    expect(minAttainableP(1076)).toBe(0);
  });

  it("is 0 (not NaN) for huge integer inputs", () => {
    // 1e308 is an integer-valued double; 2 ** (1 - n) underflows to 0 for both.
    for (const n of [Number.MAX_SAFE_INTEGER, 1e308]) expect(minAttainableP(n), String(n)).toBe(0);
  });

  it("is null when untied is not a non-negative integer", () => {
    for (const n of [-1, -0.5, 1.5, Number.NaN, Infinity, -Infinity]) expect(minAttainableP(n), String(n)).toBeNull();
  });
});
