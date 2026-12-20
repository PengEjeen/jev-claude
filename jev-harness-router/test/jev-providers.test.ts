import { noul } from "@typesafe-ai/sdk";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Jev, JevError } from "../src/jev.ts";

const questions = { q: noul("Is this a test?") };
const ask = (deadlineMs = 400, signal?: AbortSignal) => new Jev({ deadlineMs }).ask({} as never, questions, signal);
const failureOf = (promise: Promise<unknown>) =>
  promise.then(() => { throw new Error("expected a rejection"); }, (error: unknown) => error as JevError);

type Reply = () => Promise<Response>;
const hang: Reply = () => new Promise(() => {});
const typesafeOk: Reply = async () => Response.json({
  model: "jev-typesafe", answers: { q: { type: "noul", noul: 0.5 } }, usage: { input_tokens: 1, output_tokens: 1 },
});
const inferenceOk: Reply = async () => Response.json({
  data: { status: 10, output: { model: "jev-inference", nouls: { q: { noul: 0.5 } } } },
});
const status = (code: number, body: string): Reply => async () => new Response(body, { status: code });

function stub(order: string, replies: { typesafe?: Reply; inference?: Reply }) {
  vi.stubEnv("JEV_PROVIDER", order);
  vi.stubEnv("TYPESAFE_API_KEY", "ts-test-key");
  vi.stubEnv("INFERENCE_API_KEY", "inf-test-key");
  const fetch = vi.fn((url: unknown) =>
    (String(url).includes("inference.sh") ? replies.inference ?? hang : replies.typesafe ?? hang)());
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("provider chain", () => {
  it("never calls a provider when the classifier is off (JEV_PROVIDER=none)", async () => {
    const fetch = stub("none", { typesafe: typesafeOk, inference: inferenceOk });
    const error = await failureOf(ask());
    expect(error).toBeInstanceOf(JevError);
    expect(error.failure).toBe("config");
    expect(error.message).toContain("JEV classifier is off");
    expect(fetch).not.toHaveBeenCalled();
    await expect(new Jev({ deadlineMs: 400 }).prewarm()).resolves.toBe(true);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("gives the fallback part of the deadline when the first provider is silent", async () => {
    stub("typesafe,inference", { inference: inferenceOk });
    await expect(ask()).resolves.toMatchObject({ model: "jev-inference" });
  });

  it("does the same in the other order", async () => {
    stub("inference,typesafe", { typesafe: typesafeOk });
    await expect(ask()).resolves.toMatchObject({ model: "jev-typesafe" });
  });

  it("still accepts a slow first provider after the fallback has started", async () => {
    const fetch = stub("typesafe,inference", {
      typesafe: () => new Promise(resolve => setTimeout(() => void typesafeOk().then(resolve), 300)),
    });
    await expect(ask()).resolves.toMatchObject({ model: "jev-typesafe" });
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("does not call the fallback when the first provider answers in time", async () => {
    const fetch = stub("typesafe,inference", { typesafe: typesafeOk });
    await ask();
    await new Promise(resolve => setTimeout(resolve, 300));
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("keeps every provider's error", async () => {
    stub("typesafe,inference", {
      typesafe: status(401, '{"error":"bad key"}'),
      inference: status(402, '{"detail":"insufficient balance"}'),
    });
    const error = await failureOf(ask());
    expect(error).toMatchObject({ failure: "api", status: 402 });
    expect(error.providers).toMatchObject([
      { provider: "typesafe", failure: "api", status: 401 },
      { provider: "inference", failure: "api", status: 402 },
    ]);
    expect(error.message).toMatch(/typesafe.*401.*inference.*insufficient balance/s);
  });

  it("reports the first provider's error when the fallback runs out of time", async () => {
    stub("typesafe,inference", { typesafe: status(401, '{"error":"bad key"}') });
    const error = await failureOf(ask(100));
    expect(error.failure).toBe("deadline");
    expect(error.message).toMatch(/typesafe.*401/);
    expect(error.message).toMatch(/inference: no answer/);
  });

  it("stops the chain when the caller cancels", async () => {
    const controller = new AbortController();
    const fetch = stub("inference,typesafe", {
      inference: async () => {
        controller.abort();
        throw new DOMException("This operation was aborted", "AbortError");
      },
    });
    expect((await failureOf(ask(400, controller.signal))).failure).toBe("aborted");
    await new Promise(resolve => setTimeout(resolve, 300));
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("failure classes", () => {
  it.each(["TYPESAFE_API_KEY", "INFERENCE_API_KEY"])("calls a missing %s a config error", async (name) => {
    const fetch = stub(name === "TYPESAFE_API_KEY" ? "typesafe" : "inference", {});
    vi.stubEnv(name, "");
    expect((await failureOf(ask())).failure).toBe("config");
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([
    ["an unfinished task", () => Response.json({ data: { status: 3, status_text: "failed" } })],
    ["a missing answer", () => Response.json({ data: { status: 10, output: {} } })],
    ["a body that is not JSON", () => new Response("<html>ok</html>")],
    ["a JSON null body", () => Response.json(null)],
  ])("calls %s from Inference.sh a protocol error", async (_name, reply) => {
    stub("inference", { inference: async () => reply() });
    expect((await failureOf(ask())).failure).toBe("protocol");
  });

  it("keeps the answers Inference.sh gave when it leaves one out", async () => {
    stub("inference", { inference: async () => Response.json({
      data: { status: 10, output: { nouls: { q: { noul: 0.99 } } } },
    }) });
    const both = { q: noul("Is this a test?"), r: noul("Is this another?") };
    const outcome = await new Jev({ deadlineMs: 400 }).ask({} as never, both);
    expect(outcome.answers).toEqual({ q: { type: "noul", noul: 0.99 } });
  });

  it("calls a TypeSafe response without answers a protocol error", async () => {
    stub("typesafe", { typesafe: async () => Response.json({ unexpected: true }) });
    expect((await failureOf(ask())).failure).toBe("protocol");
  });

  it.each([
    [502, "<html>Bad gateway</html>"],
    [503, ""],
  ])("keeps HTTP %i with a non-JSON body as an API error", async (code, body) => {
    stub("inference", { inference: status(code, body) });
    const error = await failureOf(ask());
    expect(error).toMatchObject({ failure: "api", status: code });
    expect(error.message).toContain(`HTTP ${code}`);
  });

  it.each(["typesafe", "inference"] as const)("still calls a transport failure from %s a network error", async (name) => {
    stub(name, { [name]: async () => { throw new TypeError("fetch failed"); } });
    expect((await failureOf(ask())).failure).toBe("network");
  });
});
