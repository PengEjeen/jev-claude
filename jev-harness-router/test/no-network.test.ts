import { execFileSync } from "node:child_process";
import { createSocket } from "node:dgram";
import { connect } from "node:net";
import { expect, it } from "vitest";

it("cannot reach the network from a test", async () => {
  await expect(fetch("https://example.invalid/")).rejects.toThrow("blocked in tests");
  expect(() => connect(443, "example.invalid")).toThrow("blocked in tests");
});

it("cannot send datagrams", () => {
  const socket = createSocket("udp4");
  try {
    expect(() => socket.send("x", 53, "127.0.0.1")).toThrow("blocked in tests");
    expect(() => socket.connect(53, "127.0.0.1")).toThrow("blocked in tests");
  } finally { socket.close(); }
});

it("cannot reach the network from a process a test starts", () => {
  const script = 'fetch("https://example.invalid/").catch(error => process.stdout.write(error.message))';
  expect(execFileSync(process.execPath, ["-e", script]).toString()).toContain("blocked in tests");
});

it("does not hand real API keys to tests", () => {
  expect(process.env.TYPESAFE_API_KEY).toBeUndefined();
  expect(process.env.INFERENCE_API_KEY).toBeUndefined();
});
