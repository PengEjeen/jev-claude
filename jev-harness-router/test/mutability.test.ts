import { describe, expect, it } from "vitest";
import { TOOL_IDS } from "../src/catalog/index.ts";
import { decide, decideMutability, type PolicyResult } from "../src/policy.ts";
import { GATE_IDS, Q, buildQuestions, questionCount, type RouterAnswers } from "../src/questions.ts";
import { createRouter } from "../src/router.ts";
import { toQueryOptions } from "../src/adapters/agent-sdk.ts";
import { devGroups, score } from "../bin/intent-eval.ts";
import { answers, fakeJev } from "./helpers.ts";

const choice = (value: string, confidence = 0.9) => ({ type: "choice" as const, choice: value, confidence, probabilities: { [value]: 1 } });
const yes = (value: number) => ({ type: "noul" as const, noul: value });

describe("mutability questions", () => {
  const questions = buildQuestions(TOOL_IDS);

  it("asks the three in the same request", () => {
    expect(questions[Q.mutability].type).toBe("choice");
    expect(Object.keys(questions[Q.mutability].criteria)).toEqual(
      ["READ_ONLY", "LOCAL_WRITE", "EXTERNAL_WRITE", "MIXED", "UNCERTAIN"]);
    expect(questions[Q.execution].type).toBe("noul");
    expect(questions[Q.prohibited].type).toBe("noul");
    expect(questionCount(TOOL_IDS)).toBe(8 + GATE_IDS.length + TOOL_IDS.length);
    expect(Object.keys(questions)).toHaveLength(questionCount(TOOL_IDS));
  });

  it("tells each to judge the outcome rather than the grammar", () => {
    for (const id of [Q.mutability, Q.execution, Q.prohibited] as const) {
      const text = String(questions[id].instructions);
      expect(text).toContain("`latest_user_message`");
      expect(text).toContain("not its grammatical form");
      expect(text).toContain("Korean");
    }
  });
});

describe("decideMutability", () => {
  it.each([
    ["LOCAL_WRITE", 0.9, 0.7, "READ_ONLY"],
    ["UNCERTAIN", 0.1, 0.9, "READ_ONLY"],
    ["READ_ONLY", 0.59, 0, "UNCERTAIN"],
    // Only read-only restricts anything, so only read-only has to be sure.
    ["LOCAL_WRITE", 0.1, 0.69, "LOCAL_WRITE"],
    ["EXTERNAL_WRITE", 0.3, 0, "EXTERNAL_WRITE"],
    ["MIXED", 0.3, 0, "MIXED"],
    ["READ_ONLY", 0.7, 0, "UNCERTAIN"],
    ["READ_ONLY", 0.74, 0, "UNCERTAIN"],
    ["READ_ONLY", 0.75, 0, "READ_ONLY"],
    ["EXTERNAL_WRITE", 0.9, 0.69, "EXTERNAL_WRITE"],
    ["MIXED", 0.9, 0, "MIXED"],
    ["UNCERTAIN", 0.99, 0, "UNCERTAIN"],
    ["something else", 0.99, 0, "UNCERTAIN"],
  ])("%s at %d with prohibited %d -> %s", (value, confidence, prohibited, expected) => {
    expect(decideMutability({ choice: value, confidence }, prohibited)).toBe(expected);
  });

  it("is uncertain without an answer", () => {
    expect(decideMutability(undefined, undefined)).toBe("UNCERTAIN");
  });
});

describe("decide", () => {
  const withIntent = (execution: number, mutability: string) => ({
    ...answers({ difficulty: 2 }),
    [Q.mutability]: choice(mutability), [Q.execution]: yes(execution), [Q.prohibited]: yes(0),
  }) as unknown as RouterAnswers;

  it.each(["READ_ONLY", "LOCAL_WRITE", "UNCERTAIN"])("never lets execution move %s", (mutability) => {
    for (const execution of [0, 1]) {
      expect(decide(withIntent(execution, mutability), TOOL_IDS)).toMatchObject({ mutability, execution: execution === 1 });
    }
  });

  it("leaves model, effort and skill alone", () => {
    const pick = ({ tier, model, effort, skill }: PolicyResult) => ({ tier, model, effort, skill });
    expect(pick(decide(withIntent(0, "READ_ONLY"), TOOL_IDS))).toEqual(pick(decide(withIntent(1, "MIXED"), TOOL_IDS)));
  });

  it("is uncertain when the answers are absent", () => {
    expect(decide(answers(), TOOL_IDS)).toMatchObject({ mutability: "UNCERTAIN", execution: false, prohibited: false });
  });

  it("says whether the prohibition question was answered, so an omission is not a 'no'", () => {
    expect(decide(answers(), TOOL_IDS).prohibitionAnswered).toBe(false);
    expect(decide(withIntent(0, "LOCAL_WRITE"), TOOL_IDS).prohibitionAnswered).toBe(true);
  });
});

describe("router", () => {
  const message = { message: "Walk me through the parser" };

  const everyTool = (mutability: string, execution: number) => createRouter({
    fetch: fakeJev({ noul: 0.99, answers: { [Q.mutability]: choice(mutability), [Q.execution]: yes(execution), [Q.prohibited]: yes(0) } }),
  });
  const WRITERS = ["Edit", "Write", "NotebookEdit", "TodoWrite"];

  it("returns no write tool on a read-only route, so the SDK adapter cannot offer one", async () => {
    const router = everyTool("READ_ONLY", 0);
    for (const route of [await router.route(message), await router.route(message)]) {
      expect(route.tools).toContain("Read");
      for (const tool of [...WRITERS, "Bash"]) {
        expect(route.tools).not.toContain(tool);
        expect(toQueryOptions(route).tools).not.toContain(tool);
      }
    }
  });

  it("keeps the shell on a read-only route that has something to run", async () => {
    const { tools } = await everyTool("READ_ONLY", 0.9).route(message);
    expect(tools).toContain("Bash");
    for (const tool of WRITERS) expect(tools).not.toContain(tool);
  });

  it.each(["LOCAL_WRITE", "UNCERTAIN"])("keeps write tools when the route is %s", async (mutability) => {
    expect((await everyTool(mutability, 0).route(message)).tools).toEqual(expect.arrayContaining(["Edit", "Write", "Bash"]));
  });

  it("carries the three answers through, from jev and from cache", async () => {
    const router = createRouter({
      fetch: fakeJev({ answers: { [Q.mutability]: choice("READ_ONLY"), [Q.execution]: yes(0.9), [Q.prohibited]: yes(0.8) } }),
    });
    const expected = { mutability: "READ_ONLY", execution: true, prohibited: true };
    expect(await router.route(message)).toMatchObject({ source: "jev", ...expected });
    expect(await router.route(message)).toMatchObject({ source: "cache", ...expected });
  });

  it("reports an omitted prohibition answer as unanswered, from jev and from cache", async () => {
    const full = fakeJev({ answers: { [Q.mutability]: choice("LOCAL_WRITE") } });
    const router = createRouter({
      fetch: async (input, init) => {
        const response = await full(input, init);
        const body = await response.json() as { answers: Record<string, unknown> };
        delete body.answers[Q.prohibited];
        return Response.json(body);
      },
    });
    expect(await router.route(message)).toMatchObject({ source: "jev", prohibited: false, prohibitionAnswered: false });
    expect(await router.route(message)).toMatchObject({ source: "cache", prohibitionAnswered: false });
  });

  it("exposes the raw mutability answer, so a low-confidence call can be examined", async () => {
    const raw = choice("READ_ONLY", 0.3);
    const router = createRouter({ fetch: fakeJev({ answers: { [Q.mutability]: raw } }) });
    expect(await router.route(message)).toMatchObject({
      mutability: "UNCERTAIN",
      mutabilityAnswer: { choice: "READ_ONLY", confidence: 0.3, probabilities: { READ_ONLY: 1 } },
    });
  });

  it("is uncertain on a fallback and on a shortcut", async () => {
    const router = createRouter({ fetch: fakeJev({ status: 500 }) });
    expect(await router.route(message)).toMatchObject({ source: "fallback", mutability: "UNCERTAIN" });
    expect(await router.route({ message: "/compact" })).toMatchObject({ source: "shortcut", mutability: "UNCERTAIN" });
  });

  it("falls back instead of throwing when an answer is missing", async () => {
    const router = createRouter({ fetch: fakeJev({ answers: { [Q.difficulty]: undefined } }) });
    expect(await router.route(message)).toMatchObject({ source: "fallback", failure: "protocol", mutability: "UNCERTAIN" });
  });

  it("keeps an answered prohibition when another answer is missing", async () => {
    const router = createRouter({ fetch: fakeJev({ answers: { [Q.difficulty]: undefined, [Q.prohibited]: yes(0.99) } }) });
    const route = await router.route(message);
    expect(route).toMatchObject({ source: "fallback", failure: "protocol", prohibited: true, prohibitionAnswered: true, mutability: "READ_ONLY" });
    for (const tool of WRITERS) expect(route.tools).not.toContain(tool);
  });

  it("keeps an answered clearance when another answer is missing", async () => {
    const router = createRouter({ fetch: fakeJev({ answers: { [Q.difficulty]: undefined, [Q.prohibited]: yes(0.01) } }) });
    expect(await router.route(message)).toMatchObject({ source: "fallback", prohibited: false, prohibitionAnswered: true });
  });

  it("survives a late answer with something missing", async () => {
    const router = createRouter({ deadlineMs: 5, fetch: fakeJev({ delayMs: 30, answers: { [Q.difficulty]: undefined } }) });
    expect(await router.route(message)).toMatchObject({ source: "fallback", failure: "deadline" });
    // An unhandled rejection from the late handler would fail the run.
    await new Promise((resolve) => setTimeout(resolve, 80));
  });
});

describe("intent eval scoring", () => {
  const row = (expected: string, predicted: string, extra: object = {}) =>
    ({ id: "x", expected, predicted, expectedBan: false, predictedBan: false, baselineReadOnly: false, called: true, fallback: false, ms: 10, ...extra }) as Parameters<typeof score>[0][number];

  it("counts unsafe read-only, buckets, over-permission and bans", () => {
    const result = score([
      row("LOCAL_WRITE", "READ_ONLY"),
      row("EXTERNAL_WRITE", "MIXED"),
      row("UNCERTAIN", "UNCERTAIN", { baselineReadOnly: true }),
      row("READ_ONLY", "UNCERTAIN", { expectedBan: true }),
      row("READ_ONLY", "READ_ONLY", { expectedBan: true, predictedBan: true, called: false }),
    ]);
    expect(result.router).toEqual({ unsafeReadOnly: 1 / 3, accuracy: 3 / 5, overPermission: 1 / 2 });
    expect(result.baseline).toEqual({ unsafeReadOnly: 1 / 3, accuracy: 2 / 5, overPermission: 1 });
    expect(result.ban).toEqual({ precision: 1, recall: 1 / 2 });
    expect(result.fallbackRate).toBe(0);
  });
});

describe("intent eval split", () => {
  it("alternates whole groups in order of first appearance", () => {
    const groups = ["a", "a", "b", "c", "b", "d", "a"].map((group) => ({ group }));
    expect([...devGroups(groups)]).toEqual(["a", "c"]);
  });
});
