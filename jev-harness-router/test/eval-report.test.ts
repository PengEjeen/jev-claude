import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, it } from "vitest";
import { loadOut, median, renderReport, taskType } from "../src/eval-report.ts";

const root = mkdtempSync(join(tmpdir(), "eval-report-"));
afterAll(() => rmSync(root, { recursive: true, force: true }));

function trial(out: string, arm: string, task: string, run: number, ok: boolean, secs: number, tokens: number, extra: Record<string, unknown> = {}, cache = 0): void {
  const dir = join(out, arm, `${task}__r${run}`);
  mkdirSync(dir, { recursive: true });
  const end = new Date(Date.UTC(2026, 0, 1, 0, 0, secs)).toISOString();
  writeFileSync(
    join(dir, "result.json"),
    JSON.stringify({
      task_name: task,
      agent_result: { n_input_tokens: tokens, n_cache_tokens: cache, n_output_tokens: 0, cost_usd: 1 },
      verifier_result: { rewards: { reward: ok ? 1 : 0 } },
      ...extra,
      agent_execution: { started_at: "2026-01-01T00:00:00Z", finished_at: end },
    }),
  );
}

function fixture(): string {
  const out = mkdtempSync(join(root, "out-"));
  for (const arm of ["jev-off", "jev-on", "jev-on-noboard"]) {
    const fast = arm === "jev-off" ? 100 : 60;
    for (const task of ["s1", "s2", "m1", "p1"]) {
      for (let r = 0; r < 3; r++) trial(out, arm, task, r, task !== "p1" || arm !== "jev-off" || r > 0, fast + r, 1000 * (r + 1));
    }
  }
  return out;
}

describe("eval-report", () => {
  it("median and task type", () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([1, 2, 3, 4])).toBe(2.5);
    expect(taskType("m12-foo")).toBe("m");
  });

  it("loads arms from an out directory and renders every section", () => {
    const text = renderReport(loadOut(fixture()).trials);
    expect(text).toContain("arm: jev-off");
    expect(text).toContain("type m");
    expect(text).toContain("task");
    expect(text).toContain("jev-on vs jev-off");
    expect(text).toContain("jev-on vs jev-on-noboard");
    expect(text).toMatch(/time ratio 0\.60 \[/);
    expect(text).toContain("tokens/solved");
  });

  it("excludes an infrastructure error and scores a timeout with rewards", () => {
    const out = mkdtempSync(join(root, "out-"));
    trial(out, "jev-on", "s1", 0, true, 10, 100);
    trial(out, "jev-on", "s1", 1, false, 1800, 100, { exception_info: { exception_type: "timeout" } });
    trial(out, "jev-on", "s1", 2, false, 5000, 100, { exception_info: { exception_type: "timeout" }, verifier_result: null });
    const text = renderReport(loadOut(out).trials);
    expect(text).toContain("3 trials, 1 errored");
    expect(text).toContain("success 1/2 50%");
    expect(text).toContain("time median/mean 905.0/905.0s");
  });

  it("prints new tokens apart from total tokens (cache reads)", () => {
    const out = mkdtempSync(join(root, "out-"));
    trial(out, "jev-on", "s1", 0, true, 10, 1000, {}, 900);
    const text = renderReport(loadOut(out).trials);
    expect(text).toContain("new tokens median/mean 100/100");
    expect(text).toContain("total tokens median/mean 1000/1000");
    expect(text).toContain("1/1 10s 100 (1000)");
  });

  it("marks noise-level differences inconclusive", () => {
    const out = mkdtempSync(join(root, "out-"));
    for (const arm of ["jev-off", "jev-on"]) for (const task of ["s1", "s2"]) for (let r = 0; r < 3; r++) trial(out, arm, task, r, r === 0, 50, 1000);
    expect(renderReport(loadOut(out).trials)).toContain("inconclusive");
  });
});
