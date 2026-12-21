import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const src = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "workflows", "jev-fanout.js"), "utf8").replace("export const", "const");
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
const run = (args: unknown, prompts: string[] = []) => new AsyncFunction("args", "agent", "parallel", "log", src)(
  args, async (p: string, o: { label: string }) => { prompts.push(p); return `r:${o.label}`; },
  (thunks: (() => Promise<unknown>)[]) => Promise.all(thunks.map(t => t())), () => {});

describe("jev-fanout piece validation", () => {
  const edit = { title: "a", prompt: "do a", files: ["f.ts"] };
  it("throws a clear error at start when a piece has no files and is not readOnly", async () => {
    const prompts: string[] = [];
    for (const mode of ["parallel", "pipeline"]) {
      await expect(run({ mode, pieces: [edit, { title: "b", prompt: "do b" }] }, prompts)).rejects.toThrow('piece "b" needs files');
      await expect(run({ mode, pieces: [{ title: "c", prompt: "x", files: [] }] }, prompts)).rejects.toThrow("readOnly: true");
    }
    expect(prompts).toEqual([]); // nothing ran before the error
  });
  it("runs readOnly pieces with a no-edit instruction and edit pieces with their files", async () => {
    const prompts: string[] = [];
    const out = await run({ mode: "parallel", pieces: [edit, { title: "scan", prompt: "look", readOnly: true }] }, prompts);
    expect(out).toEqual([{ title: "a", result: "r:a" }, { title: "scan", result: "r:scan" }]);
    expect(prompts[0]).toContain("Edit only these files: f.ts");
    expect(prompts[1]).toContain("read-only: do not edit any file".replace("read", "Read"));
    expect(prompts[1]).not.toContain("Edit only");
  });
});
