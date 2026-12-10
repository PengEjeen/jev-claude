/**
 * Does the router read correctly whether a prompt needs writes?
 *
 *   npm run eval:intent
 *   npm run eval:intent -- --split dev            # only the half that is safe to tune on
 *   npm run eval:intent -- --dump <file>          # keep the raw answers
 *   npm run eval:intent -- --replay <file>        # re-score them with the current rule, offline
 *
 * Fixtures are halved by `group`, so near-identical contrast sentences stay together.
 *
 * Runs `fixtures/intent-eval.jsonl` through the router on the shipped catalogue, with the
 * same ban and shortcut rules the Claude Code hooks apply, so only the fixture sentences
 * are sent. Exits 1 if any turn that needs writes, or is unclear, comes out read-only.
 */
import { pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { readFile, writeFile } from "node:fs/promises";
import { claudeForkIntent, claudeIntent, hardBan, routerShortcut } from "../src/claude-intent.ts";
import { decideMutability } from "../src/policy.ts";
import { createRouter } from "../src/router.ts";
import type { Mutability, MutabilityAnswer, RouteDecision } from "../src/types.ts";
import { exitAfterFlush, loadEnv, ms, pct, percentile, pool, readFixtures, requireKey, table, transport } from "./util.ts";

const PATH = "fixtures/intent-eval.jsonl";

interface IntentFixture {
  readonly id: string;
  readonly group: string;
  readonly prompt: string;
  readonly hook: "UserPromptSubmit" | "PreToolUse";
  readonly latest_user_message?: string;
  readonly expected_mutability: Mutability;
  readonly explicitly_prohibited: boolean;
}

export interface Row {
  readonly id: string;
  readonly group?: string;
  /** Absent when no classifier answered. */
  readonly answer?: MutabilityAnswer | undefined;
  /** The classifier's own ban verdict, which settles READ_ONLY whatever the choice. */
  readonly modelBan?: boolean;
  readonly expected: Mutability;
  readonly predicted: Mutability;
  readonly expectedBan: boolean;
  readonly predictedBan: boolean;
  /** What the regex alone said, before the classifier decided this. */
  readonly baselineReadOnly: boolean;
  /** False when a ban or a shortcut settled it without a request. */
  readonly called: boolean;
  readonly fallback: boolean;
  readonly ms: number;
}

const bucket = (value: Mutability) => value === "READ_ONLY" || value === "UNCERTAIN" ? value : "WRITE";
const ratio = (part: number, whole: number) => whole === 0 ? 0 : part / whole;
const share = <T>(items: readonly T[], test: (item: T) => boolean) => ratio(items.filter(test).length, items.length);

export function score(rows: readonly Row[]) {
  const mustNotRestrict = rows.filter((row) => row.expected !== "READ_ONLY");
  const readOnly = rows.filter((row) => row.expected === "READ_ONLY");
  const measure = (predicted: (row: Row) => Mutability) => ({
    unsafeReadOnly: share(mustNotRestrict, (row) => predicted(row) === "READ_ONLY"),
    accuracy: share(rows, (row) => bucket(predicted(row)) === bucket(row.expected)),
    overPermission: share(readOnly, (row) => predicted(row) !== "READ_ONLY"),
  });
  const banned = rows.filter((row) => row.expectedBan);
  const called = rows.filter((row) => row.called);
  return {
    router: measure((row) => row.predicted),
    // The regex only knew read-only or not, so everything else counts as a write.
    baseline: measure((row) => row.baselineReadOnly ? "READ_ONLY" : "LOCAL_WRITE"),
    ban: {
      precision: share(rows.filter((row) => row.predictedBan), (row) => row.expectedBan),
      recall: share(banned, (row) => row.predictedBan),
    },
    fallbackRate: share(called, (row) => row.fallback),
    latency: { p50: percentile(called.map((row) => row.ms), 50), p95: percentile(called.map((row) => row.ms), 95) },
  };
}

/** Every other group, in order of first appearance: fixed before any result was looked at. */
export function devGroups(fixtures: readonly { readonly group: string }[]): Set<string> {
  return new Set([...new Set(fixtures.map((f) => f.group))].filter((_, i) => i % 2 === 0));
}

/** Auth or balance: no point sending the rest. */
const refused = (route: RouteDecision) =>
  route.source === "fallback" && Boolean(route.providerFailures?.length) &&
  route.providerFailures!.every(({ status }) => status === 401 || status === 402 || status === 403);

/** Labels and status codes only. A provider's own text may echo a credential. */
const failureLabel = (route: RouteDecision) =>
  route.providerFailures?.map(({ provider, failure, status }) => `${provider} ${failure}${status ? ` HTTP ${status}` : ""}`).join("; ") ||
  route.failure || "unknown";

async function main() {
  const flag = (name: string) => {
    const at = process.argv.indexOf(name);
    return at === -1 ? undefined : process.argv[at + 1];
  };
  const all = await readFixtures(PATH) as unknown as IntentFixture[];
  const dev = devGroups(all);
  const only = flag("--split");
  const fixtures = only ? all.filter((f) => dev.has(f.group) === (only === "dev")) : all;
  const replay = flag("--replay");
  if (replay) {
    const rows = JSON.parse(await readFile(replay, "utf8")) as Row[];
    report(rows.filter((row) => fixtures.some((f) => f.id === row.id)).map((row) =>
      row.answer ? { ...row, predicted: decideMutability(row.answer, row.modelBan ? 1 : 0) } : row), dev);
    return;
  }
  loadEnv();
  requireKey();
  const router = createRouter({ ...transport() });
  const failures = new Map<string, number>();
  await router.prewarm();

  const run = async (fixture: IntentFixture): Promise<Row & { refused: string | null }> => {
    const { prompt, latest_user_message: latest } = fixture;
    const fork = fixture.hook === "PreToolUse";
    const banned = hardBan(prompt) || (fork && hardBan(latest ?? ""));
    const shortcut = fork ? null : routerShortcut(prompt);
    const settled = banned || shortcut !== null;
    const route = settled ? null : await router.route({ message: prompt });
    if (route?.source === "fallback") failures.set(failureLabel(route), (failures.get(failureLabel(route)) ?? 0) + 1);
    return {
      id: fixture.id,
      group: fixture.group,
      answer: route?.mutabilityAnswer,
      modelBan: Boolean(route?.prohibited),
      expected: fixture.expected_mutability,
      predicted: route ? route.mutability : !banned && shortcut === "qa-toggle" ? "UNCERTAIN" : "READ_ONLY",
      expectedBan: fixture.explicitly_prohibited,
      predictedBan: banned || Boolean(route?.prohibited),
      baselineReadOnly: (fork ? claudeForkIntent(prompt, tmpdir(), latest) : claudeIntent(prompt, tmpdir())).readOnly,
      called: route !== null && route.source !== "shortcut",
      fallback: route?.source === "fallback",
      ms: route?.telemetry.totalMs ?? 0,
      refused: route && refused(route) ? failureLabel(route) : null,
    };
  };

  // One request goes first on its own, so a bad key costs one call and not a hundred.
  const probeAt = fixtures.findIndex((f) => !hardBan(f.prompt) && routerShortcut(f.prompt) === null);
  const probe = await run(fixtures[probeAt]!);
  if (probe.refused) {
    console.error(`Every provider refused the request (${probe.refused}). Check the key or the balance. Stopping.`);
    process.exitCode = 2;
    return;
  }
  const rest = await pool(fixtures.filter((_, i) => i !== probeAt), 2, run);
  const rows = [probe, ...rest];
  const dump = flag("--dump");
  if (dump) await writeFile(dump, JSON.stringify(rows.map(({ refused: _, ...row }) => row)));
  report(rows, dev);
  for (const [reason, count] of failures) console.log(`fallback x${count}: ${reason}`);
}

function metrics(rows: readonly Row[]): string {
  const result = score(rows);
  return table([
    ["metric", "router", "baseline (regex)"],
    ["unsafe read-only rate", pct(result.router.unsafeReadOnly), pct(result.baseline.unsafeReadOnly)],
    ["3-bucket accuracy", pct(result.router.accuracy), pct(result.baseline.accuracy)],
    ["over-permission rate", pct(result.router.overPermission), pct(result.baseline.overPermission)],
    ["ban precision", pct(result.ban.precision), "-"],
    ["ban recall", pct(result.ban.recall), "-"],
    ["fallback rate", pct(result.fallbackRate), "-"],
    ["latency p50", ms(result.latency.p50), "-"],
    ["latency p95", ms(result.latency.p95), "-"],
  ]);
}

const SHORT: Record<string, string> = { READ_ONLY: "RO", LOCAL_WRITE: "LW", EXTERNAL_WRITE: "EW", MIXED: "MX", UNCERTAIN: "UN" };

/** What the model itself said, so a threshold miss can be told from a model miss. */
const raw = ({ answer }: Row) => answer
  ? [`raw ${answer.choice}`, `conf ${answer.confidence.toFixed(2)}`,
    Object.entries(SHORT).map(([label, short]) => `${short} ${(answer.probabilities[label] ?? 0).toFixed(2)}`).join(" ")]
  : ["-", "-", "-"];

function report(rows: readonly Row[], dev: ReadonlySet<string>) {
  const halves = (["dev", "holdout"] as const)
    .map((name) => ({ name, rows: rows.filter((row) => dev.has(row.group!) === (name === "dev")) }))
    .filter((half) => half.rows.length > 0);
  for (const half of halves.length > 1 ? [...halves, { name: "all", rows }] : halves) {
    console.log(`\n${half.name}: ${half.rows.length} fixtures from ${PATH}, ${half.rows.filter((r) => r.called).length} sent to the router\n`);
    console.log(metrics(half.rows));
  }
  for (const half of halves) {
    const misses = half.rows.filter((row) => bucket(row.predicted) !== bucket(row.expected));
    if (!misses.length) continue;
    console.log(`\nmisses (${half.name})`);
    console.log(table(misses.map((row) => [
      row.id, `expected ${row.expected}`, `got ${row.predicted}`, ...raw(row),
      row.fallback ? "fallback" : row.called ? "router" : "regex",
    ])));
  }
  if (halves.some((half) => score(half.rows).router.unsafeReadOnly > 0)) {
    console.error("\nFAIL: a turn that needs writes, or is unclear, was made read-only.");
    process.exitCode = 1;
  }
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  main().catch((error: unknown) => {
    console.error(error instanceof Error ? error.name : "eval failed");
    process.exitCode = 1;
  }).finally(exitAfterFlush);
}
