/**
 * Pure metrics for comparing two configurations ("arms") of a coding agent on the same
 * benchmark tasks. No I/O, no clock; randomness comes from an injected seed.
 */

export interface Trial {
  task: string;
  arm: string;
  run: number;
  solved: boolean;
  costUsd: number | null;
  tokens: { input: number; output: number; cacheWrite: number; cacheRead: number } | null;
  turns: number | null;
  durationS: number | null;
  mergeReady?: boolean | null;
  trustworthy?: boolean | null;
  /** Infrastructure error (not a task failure); such trials are left out of summarize's metrics. */
  errored?: boolean;
}
export interface Interval {
  value: number;
  low: number;
  high: number;
}

interface ResampleOpts {
  resamples?: number;
  seed?: number;
}

const DEFAULT_RESAMPLES = 10000;
const EXACT_LIMIT = 20;
// Relative slack for comparing sums of at most EXACT_LIMIT doubles: well above their rounding
// error (about 1e-15), well below any difference two task means can have.
const EPS = 1e-12;

function resampleCount(opts: ResampleOpts): number {
  const n = opts.resamples ?? DEFAULT_RESAMPLES;
  if (!Number.isInteger(n) || n < 1) throw new RangeError(`resamples must be a positive integer, got ${n}`);
  return n;
}

/** mulberry32: small seeded PRNG returning floats in [0, 1). */
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function avg(xs: number[]): number {
  if (xs.length === 0) return NaN;
  let s = 0;
  for (const x of xs) s += x;
  return s / xs.length;
}

/** C(c,k) / C(n,k) for c <= n, as a product of ratios so that large counts do not overflow. */
function chooseRatio(c: number, n: number, k: number): number {
  if (k > c) return 0;
  let r = 1;
  for (let i = 0; i < k; i++) r *= (c - i) / (n - i);
  return r;
}

function byTask(trials: Trial[]): Map<string, Trial[]> {
  const m = new Map<string, Trial[]>();
  for (const t of trials) {
    const list = m.get(t.task);
    if (list) list.push(t);
    else m.set(t.task, [t]);
  }
  return m;
}

/** Trials that did not hit an infrastructure error. */
export function scored(trials: Trial[]): Trial[] {
  return trials.filter((t) => !t.errored);
}

export function successRate(trials: Trial[]): number {
  if (trials.length === 0) return NaN;
  return trials.filter((t) => t.solved).length / trials.length;
}

export function taskMeans(trials: Trial[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const [task, ts] of byTask(trials)) out.set(task, successRate(ts));
  return out;
}

/** 95% percentile interval of the mean of `xs`, resampling entries with replacement. */
export function bootstrapMean(xs: number[], resamples: number, seed: number): Interval {
  const value = avg(xs);
  if (xs.length === 0) return { value, low: NaN, high: NaN };
  const rand = mulberry32(seed);
  const n = xs.length;
  const means: number[] = [];
  for (let r = 0; r < resamples; r++) {
    let s = 0;
    for (let i = 0; i < n; i++) s += xs[Math.floor(rand() * n)] as number;
    means.push(s / n);
  }
  means.sort((x, y) => x - y);
  const low = means[Math.min(resamples - 1, Math.floor(0.025 * resamples))] as number;
  const high = means[Math.max(0, Math.ceil(0.975 * resamples) - 1)] as number;
  return { value, low, high };
}

export function bootstrapSuccess(trials: Trial[], opts: ResampleOpts = {}): Interval {
  return bootstrapMean([...taskMeans(trials).values()], resampleCount(opts), opts.seed ?? 1);
}

/** Two-sided sign-flip p-value of the mean of `d`. */
function signFlipP(d: number[], resamples: number, seed: number): number {
  const n = d.length;
  if (n === 0) return NaN;
  if (d.every((x) => x === 0)) return 1;
  const observed = Math.abs(d.reduce((s, x) => s + x, 0));
  // Relative, so that rounding does not hide a real difference however small the values are.
  const cutoff = observed * (1 - EPS);
  if (n <= EXACT_LIMIT) {
    const total = 2 ** n;
    let hits = 0;
    for (let mask = 0; mask < total; mask++) {
      let s = 0;
      for (let i = 0; i < n; i++) s += mask & (1 << i) ? (d[i] as number) : -(d[i] as number);
      if (Math.abs(s) >= cutoff) hits++;
    }
    return hits / total;
  }
  const rand = mulberry32(seed);
  let hits = 0;
  for (let r = 0; r < resamples; r++) {
    let s = 0;
    for (let i = 0; i < n; i++) s += rand() < 0.5 ? (d[i] as number) : -(d[i] as number);
    if (Math.abs(s) >= cutoff) hits++;
  }
  // Add-one so a Monte Carlo estimate is never exactly zero.
  return (hits + 1) / (resamples + 1);
}

export function pairedDifference(
  a: Trial[],
  b: Trial[],
  opts: ResampleOpts = {},
): {
  tasks: number;
  onlyInA: number;
  onlyInB: number;
  difference: Interval;
  /** Half the width of the difference interval. */
  halfWidth: number;
  pValue: number;
} {
  const ma = taskMeans(a);
  const mb = taskMeans(b);
  const d: number[] = [];
  for (const [task, va] of ma) {
    const vb = mb.get(task);
    if (vb !== undefined) d.push(va - vb);
  }
  const onlyInA = ma.size - d.length;
  const onlyInB = mb.size - d.length;
  const resamples = resampleCount(opts);
  const seed = opts.seed ?? 1;
  const difference = bootstrapMean(d, resamples, seed);
  return {
    tasks: d.length,
    onlyInA,
    onlyInB,
    difference,
    halfWidth: (difference.high - difference.low) / 2,
    pValue: signFlipP(d, resamples, seed),
  };
}

/** Per-task mean-success differences (b minus a) over tasks with a scored trial in both arms. */
function pairedTaskDiffs(a: Trial[], b: Trial[]): number[] {
  const ma = taskMeans(scored(a));
  const mb = taskMeans(scored(b));
  const d: number[] = [];
  for (const [task, va] of ma) {
    const vb = mb.get(task);
    if (vb !== undefined) d.push(vb - va);
  }
  return d;
}

/**
 * Per-task differences (b minus a) as exact rationals num / den from integer success and
 * scored-run counts: (sb * na - sa * nb) / (na * nb).
 */
function pairedTaskDiffsExact(a: Trial[], b: Trial[]): { num: bigint; den: bigint }[] {
  const counts = (ts: Trial[]): Map<string, { s: number; n: number }> => {
    const m = new Map<string, { s: number; n: number }>();
    for (const t of scored(ts)) {
      const c = m.get(t.task) ?? { s: 0, n: 0 };
      c.n++;
      if (t.solved) c.s++;
      m.set(t.task, c);
    }
    return m;
  };
  const ca = counts(a);
  const cb = counts(b);
  const out: { num: bigint; den: bigint }[] = [];
  for (const [task, x] of ca) {
    const y = cb.get(task);
    if (y === undefined) continue;
    out.push({ num: BigInt(y.s) * BigInt(x.n) - BigInt(x.s) * BigInt(y.n), den: BigInt(x.n) * BigInt(y.n) });
  }
  return out;
}

function gcd(x: bigint, y: bigint): bigint {
  while (y !== 0n) [x, y] = [y, x % y];
  return x;
}

/** num / den as the correctly rounded double; num > 0, den > 0. */
function bigRatio(num: bigint, den: bigint): number {
  // Scale so the integer quotient has at least 55 bits, then fold the remainder into a sticky bit:
  // rounding that to 53 bits is the same as rounding the exact quotient.
  const shift = Math.max(0, 55 - (num.toString(2).length - den.toString(2).length));
  const scaled = num << BigInt(shift);
  const q = scaled / den;
  const sticky = scaled - q * den === 0n ? 0n : 1n;
  return bigRatioPow2((q << 1n) | sticky, shift + 1);
}

/** Integer m and exponent e with y = m * 2^e, for a finite y > 0. */
function decompose(y: number): { m: bigint; e: number } {
  const view = new DataView(new ArrayBuffer(8));
  view.setFloat64(0, y);
  const bits = view.getBigUint64(0);
  const biased = Number(bits >> 52n);
  const frac = bits & ((1n << 52n) - 1n);
  return biased === 0 ? { m: frac, e: -1074 } : { m: frac | (1n << 52n), e: biased - 1075 };
}

/** Sign of (m * 2^e)^2 - num / den, exactly. */
function compareSquare(m: bigint, e: number, num: bigint, den: bigint): number {
  let lhs = m * m * den;
  let rhs = num;
  if (e >= 0) lhs <<= BigInt(2 * e);
  else rhs <<= BigInt(-2 * e);
  return lhs < rhs ? -1 : lhs > rhs ? 1 : 0;
}

/** sqrt(num / den) as the correctly rounded double; num > 0, den > 0. */
function bigSqrtRatio(num: bigint, den: bigint): number {
  // Math.sqrt of the correctly rounded ratio is within one ulp of the answer, but rounding twice can
  // land on the wrong neighbour (sqrt(37/48)), so check the midpoints on either side exactly.
  let y = Math.sqrt(bigRatio(num, den));
  for (let i = 0; i < 2; i++) {
    const { m, e } = decompose(y);
    // Midpoint to the next double up: (2m + 1) * 2^(e - 1).
    if (compareSquare(2n * m + 1n, e - 1, num, den) < 0) {
      y = (Number(m) + 1) * 2 ** e;
      continue;
    }
    // Midpoint to the next double down; at a power of two the ulp below is half as large.
    const atPow2 = m === 1n << 52n && e > -1074;
    const below = atPow2 ? compareSquare(4n * m - 1n, e - 2, num, den) : compareSquare(2n * m - 1n, e - 1, num, den);
    if (below > 0) {
      y = atPow2 ? (2 * Number(m) - 1) * 2 ** (e - 1) : (Number(m) - 1) * 2 ** e;
      continue;
    }
    break;
  }
  return y;
}

/**
 * Sample standard deviation (n - 1) of the per-task differences; null with fewer than 2 paired tasks.
 * The variance is summed as an exact rational, so the result is the correctly rounded double of the exact sd.
 */
export function pairedDiffSd(a: Trial[], b: Trial[]): number | null {
  const exact = pairedTaskDiffsExact(a, b);
  if (exact.length < 2) return null;
  // Equal differences have sd 0 exactly. Decide equality on the exact rationals (cross-multiplied):
  // separately rounded rates can make equal differences (e.g. 1/3 - 0 and 1 - 2/3) compare unequal.
  const first = exact[0] as { num: bigint; den: bigint };
  if (exact.every((x) => x.num * first.den === first.num * x.den)) return 0;
  // Sum numerators and squared numerators per denominator (few distinct ones), then bring the sums
  // to the common denominator L once: S = sum d * L, Q = sum (d * L)^2.
  const perDen = new Map<bigint, { s: bigint; q: bigint }>();
  for (const { num, den } of exact) {
    const acc = perDen.get(den) ?? { s: 0n, q: 0n };
    acc.s += num;
    acc.q += num * num;
    perDen.set(den, acc);
  }
  let lcm = 1n;
  for (const den of perDen.keys()) lcm = (lcm / gcd(lcm, den)) * den;
  let s = 0n;
  let q = 0n;
  for (const [den, acc] of perDen) {
    const f = lcm / den;
    s += acc.s * f;
    q += acc.q * f * f;
  }
  // variance = (n Q - S^2) / (n (n - 1) L^2)
  const n = BigInt(exact.length);
  return bigSqrtRatio(n * q - s * s, n * (n - 1n) * lcm * lcm);
}

/** Upper bound of untied tasks for which the sign test is summed exactly with BigInt. */
const SIGN_EXACT_LIMIT = 10000;

/** num / 2^shift as the correctly rounded double (round half to even, subnormals included); num > 0. */
function bigRatioPow2(num: bigint, shift: number): number {
  const bits = num.toString(2).length;
  const e = bits - 1 - shift; // floor(log2(value))
  const q = Math.max(e - 52, -1074); // exponent of the target ulp
  const drop = q + shift; // low bits of num below the target ulp
  let m: bigint;
  if (drop <= 0) m = num << BigInt(-drop);
  else {
    const d = BigInt(drop);
    m = num >> d;
    const rem = num - (m << d);
    const half = 1n << (d - 1n);
    if (rem > half || (rem === half && (m & 1n) === 1n)) m += 1n;
  }
  // m <= 2^53, so Number(m) is exact; 2^(q + 60) is a normal double, and the final product is
  // representable by construction, so both multiplications are exact.
  return Number(m) * 2 ** (q + 60) * 2 ** -60;
}

/** Two-sided exact sign-test p-value: 2 * P(X <= k) for X ~ Binomial(n, 0.5), summed exactly for n up to SIGN_EXACT_LIMIT, in log space above (no overflow). */
function signTestP(n: number, k: number): number {
  if (n <= SIGN_EXACT_LIMIT) {
    // C(n, i + 1) = C(n, i) * (n - i) / (i + 1) is an exact integer division.
    const bn = BigInt(n);
    let c = 1n;
    let sum = 1n;
    for (let i = 0n; i < BigInt(k); i++) {
      c = (c * (bn - i)) / (i + 1n);
      sum += c;
    }
    // p = 2 * sum / 2^n = sum / 2^(n - 1); cap at 1.
    if (2n * sum >= 1n << bn) return 1;
    return bigRatioPow2(sum, n - 1);
  }
  let logTerm = -n * Math.LN2; // log P(X = 0)
  let logSum = logTerm;
  for (let i = 0; i < k; i++) {
    logTerm += Math.log((n - i) / (i + 1));
    const hi = Math.max(logSum, logTerm);
    logSum = hi + Math.log(Math.exp(logSum - hi) + Math.exp(logTerm - hi));
  }
  // Double in log space: the one-sided tail can underflow to 0 when the two-sided p is still representable (2^-1074).
  return Math.min(1, Math.exp(logSum + Math.LN2));
}

/** Counts paired tasks by which arm has the higher task mean, with the exact sign test on the untied ones. */
export function discordance(
  a: Trial[],
  b: Trial[],
): { bBetter: number; aBetter: number; tied: number; signP: number | null } {
  let bBetter = 0;
  let aBetter = 0;
  let tied = 0;
  for (const x of pairedTaskDiffs(a, b)) {
    if (x > 0) bBetter++;
    else if (x < 0) aBetter++;
    else tied++;
  }
  const n = bBetter + aBetter;
  return { bBetter, aBetter, tied, signP: n === 0 ? null : signTestP(n, Math.min(bBetter, aBetter)) };
}

/**
 * Smallest two-sided sign-test p that `untied` tasks can give (all of them going one way):
 * min(1, 2 / 2^untied). Null when untied is not a non-negative integer.
 */
export function minAttainableP(untied: number): number | null {
  if (!Number.isInteger(untied) || untied < 0) return null;
  // One power, not 2 / 2 ** untied: 2 ** untied overflows to Infinity at 1024, but 2 ** (1 - untied)
  // stays representable down to untied = 1075 (Number.MIN_VALUE).
  return Math.min(1, 2 ** (1 - untied));
}

/** Tasks needed to detect a paired mean difference `delta` (two-sided alpha 0.05, 80% power, normal approximation). */
export function tasksNeeded(sd: number, delta: number): number | null {
  if (!Number.isFinite(sd) || !Number.isFinite(delta) || sd < 0 || delta <= 0) return null;
  // Divide first so huge finite inputs (e.g. MAX_VALUE / MAX_VALUE) do not overflow.
  const x = ((1.959964 + 0.841621) * (sd / delta)) ** 2;
  if (!Number.isFinite(x)) return null;
  // A value within rounding error of an integer is that integer: ceil would add a whole task for an
  // ulp of float error (sd 1, delta 0.8087479269538089 is just below 12 exactly but computes above it).
  const r = Math.round(x);
  const n = Math.abs(x - r) <= 1e-9 * Math.max(1, r) ? r : Math.ceil(x);
  return Math.max(1, n);
}

export function similar(diff: Interval, margin = 0.1): boolean {
  return diff.low > -margin && diff.high < margin;
}

/** Number of tasks with fewer than k trials (they cannot enter pass^k / pass@k). */
export function tasksBelowK(trials: Trial[], k: number): number {
  let n = 0;
  for (const ts of byTask(trials).values()) if (ts.length < k) n++;
  return n;
}

export function passHatK(trials: Trial[], k: number): number {
  const xs: number[] = [];
  for (const ts of byTask(trials).values()) {
    const n = ts.length;
    if (n < k) continue;
    const c = ts.filter((t) => t.solved).length;
    xs.push(chooseRatio(c, n, k));
  }
  return avg(xs);
}

export function passAtK(trials: Trial[], k: number): number {
  const xs: number[] = [];
  for (const ts of byTask(trials).values()) {
    const n = ts.length;
    if (n < k) continue;
    const c = ts.filter((t) => t.solved).length;
    xs.push(1 - chooseRatio(n - c, n, k));
  }
  return avg(xs);
}

export function costPerRun(trials: Trial[]): number | null {
  const costs = trials.map((t) => t.costUsd).filter((c): c is number => c !== null);
  return costs.length === 0 ? null : avg(costs);
}

export function tokensPerSolved(trials: Trial[]): number | null {
  let solved = 0;
  let total = 0;
  for (const t of trials) {
    if (!t.tokens) continue;
    if (t.solved) solved++;
    total += t.tokens.input + t.tokens.output + t.tokens.cacheWrite + t.tokens.cacheRead;
  }
  return solved === 0 ? null : total / solved;
}

export function harnessTax(
  a: Trial[],
  b: Trial[],
  opts: ResampleOpts & { margin?: number } = {},
): { similar: boolean; conclusive: boolean; tax: number | null; dearer: string | null } {
  const paired = pairedDifference(a, b, opts);
  const isSimilar = similar(paired.difference, opts.margin);
  // When the interval is wider than the margin on its own, "not similar" only means "cannot tell".
  const conclusive = paired.halfWidth <= (opts.margin ?? 0.1);
  const ca = costPerRun(a);
  const cb = costPerRun(b);
  if (ca === null || cb === null) return { similar: isSimilar, conclusive, tax: null, dearer: null };
  const aDearer = ca >= cb;
  const dearerTrials = aDearer ? a : b;
  const dearer = dearerTrials[0]?.arm ?? null;
  const dearCost = aDearer ? ca : cb;
  const cheapCost = aDearer ? cb : ca;
  const tax = isSimilar && cheapCost > 0 ? dearCost / cheapCost : null;
  return { similar: isSimilar, conclusive, tax, dearer };
}

export function flipRate(trials: Trial[], runA: number, runB: number): number {
  let both = 0;
  let flipped = 0;
  for (const ts of byTask(trials).values()) {
    const x = ts.find((t) => t.run === runA);
    const y = ts.find((t) => t.run === runB);
    if (!x || !y) continue;
    both++;
    if (x.solved !== y.solved) flipped++;
  }
  return both === 0 ? NaN : flipped / both;
}

/** Mean over tasks with >= 2 trials of the fraction of trial pairs whose outcome differs. */
export function disagreement(trials: Trial[]): number {
  const xs: number[] = [];
  for (const ts of byTask(trials).values()) {
    const n = ts.length;
    if (n < 2) continue;
    const c = ts.filter((t) => t.solved).length;
    xs.push((c * (n - c)) / ((n * (n - 1)) / 2));
  }
  return avg(xs);
}

export function rate(trials: Trial[], field: "mergeReady" | "trustworthy"): number | null {
  const judged = trials.map((t) => t[field]).filter((v): v is boolean => v === true || v === false);
  if (judged.length === 0) return null;
  return judged.filter(Boolean).length / judged.length;
}

export function mean(trials: Trial[], field: "turns" | "durationS"): number | null {
  const xs = trials.map((t) => t[field]).filter((v): v is number => v !== null);
  return xs.length === 0 ? null : avg(xs);
}

export function summarize(
  trials: Trial[],
  armA: string,
  armB: string,
  opts: ResampleOpts & { k?: number } = {},
): {
  arms: Record<
    string,
    {
      /** All trials of the arm, including errored ones. */
      trials: number;
      /** Trials the metrics below are computed on (errored ones excluded). */
      scoredTrials: number;
      errored: number;
      tasks: number;
      /** Solved trials over trials. */
      successRate: number;
      /** Mean of the per-task means, with its task-bootstrap interval. */
      success: Interval;
      passHatK: number;
      passAtK: number;
      costPerRun: number | null;
      tokensPerSolved: number | null;
      mergeReady: number | null;
      trustworthy: number | null;
      turns: number | null;
      durationS: number | null;
      flipRate: number;
      disagreement: number;
      tasksBelowK: number;
    }
  >;
  paired: ReturnType<typeof pairedDifference>;
  /** Which arm has the higher task mean on the paired tasks, with the exact sign test. */
  discordance: ReturnType<typeof discordance>;
  /** Sample sd of the per-task differences; null with fewer than 2 paired tasks. */
  pairedSd: number | null;
  tax: ReturnType<typeof harnessTax>;
} {
  const k = opts.k ?? 3;
  const a = trials.filter((t) => t.arm === armA);
  const b = trials.filter((t) => t.arm === armB);
  const describe = (all: Trial[]) => {
    const ts = scored(all);
    return {
      trials: all.length,
      scoredTrials: ts.length,
      errored: all.length - ts.length,
      tasks: byTask(ts).size,
      successRate: successRate(ts),
      success: bootstrapSuccess(ts, opts),
      passHatK: passHatK(ts, k),
      passAtK: passAtK(ts, k),
      costPerRun: costPerRun(ts),
      tokensPerSolved: tokensPerSolved(ts),
      mergeReady: rate(ts, "mergeReady"),
      trustworthy: rate(ts, "trustworthy"),
      turns: mean(ts, "turns"),
      durationS: mean(ts, "durationS"),
      flipRate: flipRate(ts, 0, 1),
      disagreement: disagreement(ts),
      tasksBelowK: tasksBelowK(ts, k),
    };
  };
  const sa = scored(a);
  const sb = scored(b);
  return {
    arms: { [armA]: describe(a), [armB]: describe(b) },
    paired: pairedDifference(sa, sb, opts),
    discordance: discordance(sa, sb),
    pairedSd: pairedDiffSd(sa, sb),
    tax: harnessTax(sa, sb, opts),
  };
}
