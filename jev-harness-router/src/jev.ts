import { performance } from "node:perf_hooks";
import { APIConnectionError, APIUserAbortError, TypeSafeClient, TypeSafeError, noul } from "@typesafe-ai/sdk";
import type { Fetch, JsonValue, Questions, SystemOneResult } from "@typesafe-ai/sdk";
import type { TurnState } from "./types.ts";
import { inferenceSystemOne } from "./inference.ts";

/**
 * The only module that talks to TypeSafe.
 *
 * Everything else in this package consumes typed judgments and never learns that a
 * network exists.
 */

/** Pinned, not `jev-latest`. Aliases move on every release and these thresholds are calibrated. */
export const DEFAULT_MODEL = process.env.TYPESAFE_DEFAULT_MODEL ?? "jev-1.13.0";

/**
 * The router sits in front of every turn, so a slow answer is worse than no answer.
 *
 * The SDK ships `timeout: 10_000` per attempt and `maxRetries: 2` with 500 ms backoff —
 * sane for a batch job, and up to ~31 seconds of dead air here. Both are overridden.
 *
 * 600 ms, not the 400 ms this was first built with. `npm run bench` measured a 217 ms
 * bare TCP connect to the API from here, so ~300 ms is a floor nothing in this repo can
 * move: ten times the tokens changes the round trip by nothing (306 tokens took 371 ms,
 * 3,199 took 325 ms). At 400 ms, 29% of turns fell back; at 600 ms it is about 5%, and
 * falling back is expensive — skill accuracy drops from 90.7% to the heuristic's 81.5%,
 * and under-provisioned model tiers go from 7.4% to 31.5%.
 */
export const DEADLINE_ENV = "HARNESS_ROUTER_DEADLINE_MS";

/** The shipped fallback, used when nothing has been calibrated. */
export const FALLBACK_DEADLINE_MS = 600;

/**
 * Read once at import, from `HARNESS_ROUTER_DEADLINE_MS` if it is set.
 *
 * `npm run calibrate` measures the round trip from wherever you actually are and writes
 * that variable into `.env`. The shipped 600 was fitted to one machine in Buenos Aires,
 * where a bare TCP connect to the API is 217ms; from somewhere closer it is pessimistic
 * and from somewhere further it is optimistic. Neither is a number to inherit.
 */
/**
 * Read at call time, never at import.
 *
 * ESM hoists every `import` above the module body, so a constant computed here would be
 * fixed before a CLI's `loadEnv()` ever ran — which is exactly the bug that made
 * `npm run calibrate` write a value the bench then ignored.
 */
export function defaultDeadlineMs(): number {
  const raw = Number(process.env[DEADLINE_ENV]);
  return Number.isFinite(raw) && raw > 0 ? raw : FALLBACK_DEADLINE_MS;
}

export class MissingKeyError extends Error {
  constructor() {
    super(
      "TYPESAFE_API_KEY is not set. Export it (never commit it), or run with MOCK=1 for the clearly-labelled offline mode.",
    );
    this.name = "MissingKeyError";
  }
}

export interface JevOptions {
  readonly deadlineMs?: number;
  readonly model?: string;
  /** Injected in tests so the whole router runs offline. */
  readonly fetch?: Fetch;
  /** Remembers providers that refused our credentials, so the next turn does not ask again. */
  readonly gate?: ProviderGate;
}

export interface ProviderGate {
  /** The HTTP status that put the provider on hold, while the hold lasts. */
  blocked(provider: Provider): number | undefined;
  block(provider: Provider, status: number): void;
}

const CREDENTIAL_STATUSES: readonly number[] = [401, 402, 403];

/** Called when an answer lands after the deadline already gave up on it. */
export type LateHandler<Q extends Questions> = (outcome: JevOutcome<Q>) => void;

export interface JevOutcome<Q extends Questions> {
  readonly answers: SystemOneResult<Q>["answers"];
  /** Wall clock around the call itself, measured the same way on every path. */
  readonly jevMs: number;
  readonly inputTokens: number;
  readonly outputTokens: number;
  readonly model: string;
  readonly requestId: string | undefined;
}

/** Why a call did not produce answers. The router maps each of these onto the fallback. */
export type JevFailure = "deadline" | "aborted" | "api" | "network" | "config" | "protocol";

export type Provider = "typesafe" | "inference";

export interface ProviderFailure {
  readonly provider: Provider;
  readonly failure: JevFailure;
  readonly message: string;
  readonly status: number | undefined;
}

export class JevError extends Error {
  constructor(
    readonly failure: JevFailure,
    message: string,
    readonly status?: number,
    /** What each provider in the chain reported, when there was more than one to report. */
    readonly providers: readonly ProviderFailure[] = [],
  ) {
    super(message);
    this.name = "JevError";
  }
}

export class Jev {
  private client: TypeSafeClient | null = null;

  constructor(private readonly options: JevOptions = {}) {}

  get deadlineMs(): number {
    return this.options.deadlineMs ?? defaultDeadlineMs();
  }

  /** How long an abandoned request is allowed to keep running before the SDK gives up. */
  get backstopMs(): number {
    return Math.max(this.deadlineMs * 8, 10_000);
  }

  private getClient(): TypeSafeClient {
    if (this.client) return this.client;
    if (!process.env.TYPESAFE_API_KEY && !this.options.fetch) throw new MissingKeyError();
    this.client = new TypeSafeClient({
      // Not the deadline. The SDK's timeout aborts the fetch, and aborting destroys the
      // pooled TLS connection — which is exactly the alternating-fallback bug this
      // module is written to avoid. The router's own timer is the contract; this is only
      // a backstop so an abandoned request cannot leak forever.
      timeout: Math.max(this.deadlineMs * 8, 10_000),
      // One shot. A retry costs at least another full deadline, and by then the turn is
      // better served by the heuristic than by a late correct answer.
      retry: { maxRetries: 0 },
      defaultModel: this.options.model ?? DEFAULT_MODEL,
      logLevel: "error",
      ...(this.options.fetch ? { fetch: this.options.fetch, apiKey: "test-key" } : {}),
    });
    return this.client;
  }

  /**
   * Opens the connection before a real turn needs it.
   *
   * Measured from here: a cold call is ~1,150ms, a warm one ~300ms, and a bare TCP
   * connect to the API is 217ms. All of that gap is DNS, TCP and TLS, and the first turn
   * of a session pays it — which is exactly the turn least able to afford it. Call this
   * at harness startup and throw the result away.
   */
  async prewarm(): Promise<boolean> {
    if (classifierOff(Boolean(this.options.fetch))) return true;
    if (providerOrder(Boolean(this.options.fetch))[0] === "inference") return true;
    try {
      // Two calls, not one, and this is the whole reason the method exists in this shape.
      //
      // Timing a fresh process against the live API: request 1 takes ~885ms, request 2
      // ~912ms, and only from request 3 does it settle at ~350ms. One warmup left the
      // first routed turn missing a 600ms deadline in four runs out of four. Two does
      // not. Payload size is not the variable — warming with a full-sized body instead
      // of this two-word one changed nothing, also four out of four.
      const warm = { state: "warmup", questions: { warm: noul("Is this a warmup request?") } };
      const options = { timeout: 10_000, retry: { maxRetries: 0 } } as const;
      await this.getClient().systemOne(warm, options);
      await this.getClient().systemOne(warm, options);
      return true;
    } catch {
      // Warming is best-effort. A failure here says nothing about whether routing works.
      return false;
    }
  }

  /**
   * One round trip: one state, every question, evaluated in parallel.
   *
   * Rejects with a `JevError` classifying the failure, so the caller can fall back
   * without having to know the SDK's error hierarchy.
   */
  async ask<const Q extends Questions>(
    state: TurnState,
    questions: Q,
    signal?: AbortSignal,
    onLate?: LateHandler<Q>,
  ): Promise<JevOutcome<Q>> {
    if (classifierOff(Boolean(this.options.fetch))) {
      throw new JevError("config", "JEV classifier is off (JEV_PROVIDER=none)");
    }
    const gate = this.options.gate;
    const configured = providerOrder(Boolean(this.options.fetch));
    const held = configured.flatMap((provider) => {
      const status = gate?.blocked(provider);
      return status ? [{ provider, failure: "api" as const, message: "skipped after a recent refusal", status }] : [];
    });
    const order = configured.filter((provider) => !held.some((f) => f.provider === provider));
    if (!order.length) {
      throw new JevError("api", held.map(describeFailure).join("; "), held.at(-1)?.status, held);
    }
    // The SDK's state type is JSON; a structural round trip is how the reference
    // projects hand it an arbitrary object.
    const payload = JSON.parse(JSON.stringify(state)) as { [key: string]: JsonValue };

    const started = performance.now();
    /**
     * The deadline does not abort the request. This is deliberate and was measured.
     *
     * Aborting tears down the pooled TLS connection, and re-establishing it costs about
     * as much as the deadline itself — so one slow turn made the next one slow, which
     * aborted, which made the one after that slow. Routes alternated
     * fallback/jev/fallback/jev indefinitely. Letting the abandoned request finish on
     * its own returns the socket to the pool clean, and the answer is not wasted either:
     * `onLate` hands it to the cache, so a re-sent turn is free.
     *
     * The caller's own signal still aborts, because that is a real cancellation rather
     * than a timeout.
     */
    const call = async (provider: Provider) => {
      const reply =
        provider === "inference"
          ? await inferenceSystemOne(payload, questions, signal)
          : await this.getClient()
              .systemOne({ state: payload, questions }, signal ? { signal } : {})
              .withResponse();
      if (!reply.data?.answers || !reply.data.usage) {
        throw new JevError("protocol", `${provider} response has no answers or usage`);
      }
      return reply;
    };
    const chain: Chain = { started: new Set(), failures: [] };
    const inflight = firstAnswer(order, call, this.deadlineMs / order.length, chain, signal);

    try {
      const { data, requestId } = await Promise.race([
        inflight,
        deadlineRejection(this.deadlineMs),
      ]);
      return {
        answers: data.answers,
        jevMs: performance.now() - started,
        inputTokens: data.usage.input_tokens,
        outputTokens: data.usage.output_tokens,
        model: data.model,
        requestId,
      };
    } catch (error) {
      let failure = signal?.aborted ? new JevError("aborted", "Jev call was cancelled") : classify(error);
      if (failure.failure === "deadline" && order.length > 1) failure = chainDeadline(order, chain);
      if (failure.failure === "deadline" && onLate) {
        inflight.then(
          ({ data, requestId }) =>
            onLate({
              answers: data.answers,
              jevMs: performance.now() - started,
              inputTokens: data.usage.input_tokens,
              outputTokens: data.usage.output_tokens,
              model: data.model,
              requestId,
            }),
          () => {},
        );
      } else {
        // Nothing is waiting on it any more; swallow so it cannot surface as an
        // unhandled rejection.
        inflight.catch(() => {});
      }
      const report = providerReport(order, chain, failure.failure);
      for (const { provider, status } of report) {
        if (status && CREDENTIAL_STATUSES.includes(status)) gate?.block(provider, status);
      }
      throw new JevError(failure.failure, failure.message, failure.status, report);
    }
  }
}

/** Rejects once the deadline passes, so a silent transport cannot outlive it. */
function deadlineRejection(ms: number): Promise<never> {
  return new Promise((_resolve, reject) => {
    const timer = setTimeout(() => reject(new JevError("deadline", "Jev missed the router deadline")), ms);
    // Node keeps the process alive for a pending timer; this one must never do that.
    timer.unref?.();
  });
}

interface Chain {
  readonly started: Set<Provider>;
  readonly failures: ProviderFailure[];
}

/**
 * Tries providers in order. A failure moves on at once. Silence moves on after `shareMs`,
 * without aborting the slow request, so whichever answers first wins. A real cancellation
 * stops the chain.
 */
function firstAnswer<T>(
  order: readonly Provider[],
  call: (provider: Provider) => Promise<T>,
  shareMs: number,
  chain: Chain,
  signal: AbortSignal | undefined,
): Promise<T> {
  return new Promise((resolve, reject) => {
    let next = 0;
    let settled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const settle = (finish: () => void) => {
      settled = true;
      clearTimeout(timer);
      finish();
    };
    const start = () => {
      clearTimeout(timer);
      if (settled || signal?.aborted) return;
      const provider = order[next++] as Provider;
      chain.started.add(provider);
      if (next < order.length) {
        timer = setTimeout(start, shareMs);
        timer.unref?.();
      }
      call(provider).then(
        (value) => settle(() => resolve(value)),
        (error: unknown) => {
          if (error instanceof APIUserAbortError || signal?.aborted) return settle(() => reject(error));
          const { failure, message, status } = classify(error);
          chain.failures.push({ provider, failure, message, status });
          if (next < order.length && provider === order[next - 1]) start();
          else if (chain.failures.length === order.length) {
            settle(() => reject(order.length === 1 ? error : chainFailure(order, chain.failures)));
          }
        },
      );
    };
    start();
  });
}

/** One entry per provider that was tried. One that never answered shares the call's outcome. */
function providerReport(order: readonly Provider[], { started, failures }: Chain, outcome: JevFailure): ProviderFailure[] {
  return order
    .filter((provider) => started.has(provider))
    .map((provider) =>
      failures.find((f) => f.provider === provider) ?? { provider, failure: outcome, message: "no answer", status: undefined });
}

const describeFailure = (f: ProviderFailure): string => `${f.provider} ${f.failure}: ${f.message}`;

/** Every provider failed. The last one in the chain decides the class, as it always has. */
function chainFailure(order: readonly Provider[], failures: readonly ProviderFailure[]): JevError {
  const sorted = [...failures].sort((a, b) => order.indexOf(a.provider) - order.indexOf(b.provider));
  const last = sorted.at(-1) as ProviderFailure;
  return new JevError(last.failure, sorted.map(describeFailure).join("; "), last.status, sorted);
}

function chainDeadline(order: readonly Provider[], { started, failures }: Chain): JevError {
  const report = order.map((provider) => {
    const failed = failures.find((f) => f.provider === provider);
    if (failed) return describeFailure(failed);
    return `${provider}: ${started.has(provider) ? "no answer" : "not tried"}`;
  });
  return new JevError("deadline", `Jev missed the router deadline (${report.join("; ")})`, undefined, [...failures]);
}

/** JEV_PROVIDER=none turns the classifier off: no provider is called and the lead routes itself. */
export function classifierOff(customFetch = false): boolean {
  return !customFetch && (process.env.JEV_PROVIDER ?? "").trim() === "none";
}

/** JEV_PROVIDER is a comma list, tried in order. Tests (custom fetch) always use TypeSafe. */
export function providerOrder(customFetch = false): Provider[] {
  if (customFetch) return ["typesafe"];
  const names = (process.env.JEV_PROVIDER ?? "typesafe")
    .split(",")
    .map(name => name.trim())
    .filter((name): name is Provider => name === "typesafe" || name === "inference");
  return names.length ? [...new Set(names)] : ["typesafe"];
}

function classify(error: unknown): JevError {
  if (error instanceof JevError) return error;
  if (!(error instanceof Error)) return new JevError("network", String(error));
  if (error instanceof APIUserAbortError) return new JevError("aborted", error.message);
  const { status, failure } = error as Error & { status?: unknown; failure?: unknown };
  if (typeof status === "number") return new JevError("api", error.message, status);
  if (failure === "config" || failure === "protocol") return new JevError(failure, error.message);
  // The SDK throws its bare base class for a client or question it refuses to send.
  const refused = error instanceof TypeSafeError && !(error instanceof APIConnectionError);
  if (error instanceof MissingKeyError || refused) return new JevError("config", error.message);
  return new JevError("network", error.message);
}
