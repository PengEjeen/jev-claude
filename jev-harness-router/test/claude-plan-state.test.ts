import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { checkpoint, beginPlanTurn, latestPlanSession, planTask, readPlanState, savePlan } from "../src/claude-plan-state.ts";
import { parsePlanMarker, planMarker, type Plan } from "../src/claude-plan-types.ts";

const temp = mkdtempSync(join(tmpdir(), "jev-plan-state-"));
afterAll(() => rmSync(temp, { recursive: true, force: true }));
process.env.CLAUDE_CONFIG_DIR = temp;

const plan = (): Plan => ({
  id: "p1", strategy: "parallel", reason: "two independent modules", origin: "lead", createdAt: 1,
  tasks: [{ id: "a", title: "A", requirement: "do a", expectedFiles: [], files: ["a.ts"], readOnly: false, dependsOn: [] }],
});

let n = 0;
let session = "";
beforeEach(() => { session = `s${++n}`; });

describe("plan state and first-edit checkpoint", () => {
  it("allows when nothing was asked for or the request is not complex", () => {
    expect(checkpoint(session)).toEqual({ action: "allow", why: "no-state" });
    beginPlanTurn(session, temp, false);
    expect(checkpoint(session)).toEqual({ action: "allow", why: "not-needed" });
  });

  it("denies once for a complex request without a plan, then lets work continue", () => {
    beginPlanTurn(session, temp, true);
    expect(checkpoint(session)).toEqual({ action: "deny", why: "denied" });
    expect(checkpoint(session)).toEqual({ action: "allow", why: "bypassed" });
    expect(checkpoint(session)).toEqual({ action: "allow", why: "bypassed" });
    expect(readPlanState(session)?.denials).toBe(1);
  });

  it("never checks again once a plan is confirmed, and a direct plan counts", () => {
    beginPlanTurn(session, temp, true);
    savePlan(session, temp, { ...plan(), strategy: "direct", tasks: [] });
    expect(checkpoint(session)).toEqual({ action: "allow", why: "planned" });
    expect(readPlanState(session)).toMatchObject({ needsPlan: false, denials: 0 });
  });

  it("a plan saved after the first denial still ends the checks", () => {
    beginPlanTurn(session, temp, true);
    expect(checkpoint(session).action).toBe("deny");
    savePlan(session, temp, plan());
    expect(checkpoint(session)).toEqual({ action: "allow", why: "planned" });
  });

  it("an unclear prompt keeps the state, a complex one resets it, a small one clears the need but keeps the plan", () => {
    beginPlanTurn(session, temp, true);
    beginPlanTurn(session, temp, null);
    expect(readPlanState(session)?.needsPlan).toBe(true);
    savePlan(session, temp, plan());
    beginPlanTurn(session, temp, false);
    expect(readPlanState(session)).toMatchObject({ needsPlan: false, plan: { id: "p1" } });
    beginPlanTurn(session, temp, true);
    expect(readPlanState(session)).toMatchObject({ needsPlan: true, denials: 0 });
    expect(readPlanState(session)?.plan).toBeUndefined();
  });

  it("a new complex request keeps the running plan resolvable for its workers", () => {
    beginPlanTurn(session, temp, true);
    savePlan(session, temp, plan());
    beginPlanTurn(session, temp, true);
    expect(readPlanState(session)?.plan).toBeUndefined();
    expect(planTask(session, "p1", "a")?.id).toBe("a");
    for (const id of ["p2", "p3", "p4", "p5"]) { savePlan(session, temp, { ...plan(), id }); beginPlanTurn(session, temp, true); }
    expect(planTask(session, "p1", "a")).toBeUndefined();
    expect(planTask(session, "p5", "a")?.id).toBe("a");
  });

  it("finds the latest session of a checkout and a task of the saved plan", () => {
    beginPlanTurn(session, temp, true);
    expect(latestPlanSession(temp)).toBe(session);
    savePlan(session, temp, plan());
    expect(planTask(session, "p1", "a")?.files).toEqual(["a.ts"]);
    expect(planTask(session, "other", "a")).toBeUndefined();
    expect(planTask(session, "p1", "zzz")).toBeUndefined();
  });

  it("ignores an unusable session id and never throws", () => {
    expect(beginPlanTurn("unknown", temp, true)).toBeUndefined();
    expect(checkpoint("unknown")).toEqual({ action: "allow", why: "no-state" });
    expect(savePlan("../x", temp, plan())).toBeUndefined();
  });

  it("the marker round-trips and is found inside a prompt", () => {
    expect(parsePlanMarker(`${planMarker("p-1", "t.2")}\nDo the thing`)).toEqual({ planId: "p-1", taskId: "t.2" });
    expect(parsePlanMarker("no marker")).toBeUndefined();
    expect(parsePlanMarker(undefined)).toBeUndefined();
  });
});
