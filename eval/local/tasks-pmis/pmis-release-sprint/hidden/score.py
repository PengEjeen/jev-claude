#!/usr/bin/env python3
"""Hidden grader for pmis-release-sprint. Run from the workspace root after the overlay (hidden/ contents copied to the root).

Per ticket (a_edms b_schedule c_safety d_meetings): test_core 10, test_perms 5, test_integrity 5, frontend file 5 points;
points of a file = weight * passed/total. Every file runs in its own process (own timeout); a collection error scores 0 for
that file only. Prints a table and one line `PMIS_SCORE {json}`. Exit 0 only when every scored test passed and the optional
regression check (regression_backend/ next to this file) passed.
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path.cwd()
HIDDEN = Path(os.environ.get("PMIS_HIDDEN_DIR") or Path(__file__).resolve().parent)
TICKETS = {"a": "a_edms", "b": "b_schedule", "c": "c_safety", "d": "d_meetings"}
BACKEND = [("test_core", 10), ("test_perms", 5), ("test_integrity", 5)]
FE_WEIGHT = 5

logdir = Path(tempfile.mkdtemp(prefix="pmis-score-"))
T0 = time.time()


def run(cmd, cwd, timeout, log, env=None):
    """Run in its own process group; returns returncode, or None on timeout (group killed)."""
    e = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    e["PMIS_HIDDEN_DIR"] = str(HIDDEN)
    e.update(env or {})
    try:
        fh = open(log, "w")
        p = subprocess.Popen(cmd, cwd=str(cwd), env=e, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError:
        return -1
    try:
        return p.wait(timeout=max(5, timeout))
    except subprocess.TimeoutExpired:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(p.pid, sig)
            except ProcessLookupError:
                break
            time.sleep(2)
        p.wait()
        return None
    finally:
        fh.close()
        try:  # leftovers of the group (e.g. a runserver child) after a normal exit
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def result(weight, passed=0, total=0, status="ok", failed=()):
    pts = round(weight * passed / total, 2) if total else 0.0
    return {"max": weight, "points": pts, "passed": passed, "total": total, "status": status, "failed": list(failed)[:25]}


def parse_junit(xml):
    passed, total, failed = 0, 0, []
    for c in ET.parse(xml).getroot().iter("testcase"):
        if c.find("skipped") is not None:
            continue
        total += 1
        if c.find("failure") is None and c.find("error") is None:
            passed += 1
        else:
            failed.append((c.get("classname") or "").split(".")[-1] + "::" + (c.get("name") or ""))
    return passed, total, failed


def pytest_cmd(xml, targets):
    return [sys.executable, "-m", "pytest", "-c", str(ROOT / "backend" / "pytest.ini"), "--rootdir", str(ROOT / "backend"),
            "-p", "no:cacheprovider", "-q", "-rA", "-o", "addopts=", "--junitxml=" + str(xml)] + [str(t) for t in targets]


def pytest_env():
    return {"EDMS_MEDIA_ROOT": tempfile.mkdtemp(prefix="pmis-media-", dir=logdir)}


def pytest_file(weight, path, timeout, tag):
    if not path.exists():
        return result(weight, status="missing")
    xml, log = logdir / (tag + ".xml"), logdir / (tag + ".log")
    rc = run(pytest_cmd(xml, [path]), ROOT / "backend", timeout, log, pytest_env())
    if rc is None:
        return result(weight, status="timeout")
    try:
        passed, total, failed = parse_junit(xml)
    except (ET.ParseError, FileNotFoundError):
        return result(weight, status="collect_error")
    if total == 0 or rc >= 2:  # 2 interrupted (collection error), 3/4/5 internal/usage/no tests
        return result(weight, status="collect_error", failed=failed)
    return result(weight, passed, total, "ok" if passed == total else "failed", failed)


def pytest_info(targets, timeout, tag):
    """Non-scored run: returns {'status','passed','total'} (status ok / failed / timeout / error)."""
    xml, log = logdir / (tag + ".xml"), logdir / (tag + ".log")
    rc = run(pytest_cmd(xml, targets), ROOT / "backend", timeout, log, pytest_env())
    if rc is None:
        return {"status": "timeout", "passed": 0, "total": 0}
    try:
        passed, total, _ = parse_junit(xml)
    except (ET.ParseError, FileNotFoundError):
        return {"status": "error", "passed": 0, "total": 0}
    return {"status": "ok" if rc == 0 and total > 0 else "failed", "passed": passed, "total": total}


def vitest_file(weight, fname, timeout, tag):
    if not (HIDDEN / "frontend_tests" / fname).exists():
        return result(weight, status="missing")
    out, log = logdir / (tag + ".json"), logdir / (tag + ".log")
    cmd = ["npx", "--no-install", "vitest", "run", "--config", "__hidden_fe__/vitest.hidden.config.ts", "--root", ".",
           "__hidden_fe__/" + fname, "--reporter=json", "--outputFile=" + str(out)]
    rc = run(cmd, ROOT / "frontend", timeout, log)
    if rc is None:
        return result(weight, status="timeout")
    try:
        data = json.loads(out.read_text())
    except (OSError, ValueError):
        return result(weight, status="collect_error")
    passed, total, failed = 0, 0, []
    for f in data.get("testResults", []):
        for t in f.get("assertionResults", []):
            if t.get("status") in ("pending", "skipped", "todo"):
                continue
            total += 1
            if t.get("status") == "passed":
                passed += 1
            else:
                failed.append(t.get("fullName") or t.get("title"))
    if total == 0:
        return result(weight, status="collect_error")
    return result(weight, passed, total, "ok" if passed == total else "failed", failed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=240, help="per backend test file, seconds")
    ap.add_argument("--fe-timeout", type=int, default=240, help="per frontend test file, seconds")
    ap.add_argument("--budget", type=int, default=1440, help="overall seconds (default 24 min)")
    ap.add_argument("--only", default="", help="ticket letters, e.g. a,c or ac")
    a = ap.parse_args()
    letters = [c for c in a.only.lower() if c in TICKETS] if a.only else list(TICKETS)

    def left():
        return a.budget - (time.time() - T0)

    files = {}  # (ticket letter, file key) -> result
    for L in letters:
        d = TICKETS[L]
        for key, w in BACKEND:
            files[(L, key)] = (result(w, status="skipped_budget") if left() < 10
                               else pytest_file(w, HIDDEN / "backend_tests" / d / (key + ".py"), min(a.timeout, left()), f"{L}_{key}"))

    fe = ROOT / "frontend"
    if letters:
        installed = (fe / "node_modules").is_dir()
        if not installed and fe.is_dir():
            rc = run(["npm", "ci", "--prefer-offline", "--no-audit", "--no-fund"], fe, min(600, max(30, left() - 60)), logdir / "npm-ci.log")
            installed = rc == 0 and (fe / "node_modules").is_dir()
        staged = fe / "__hidden_fe__"
        try:
            if installed:
                shutil.rmtree(staged, ignore_errors=True)
                shutil.copytree(HIDDEN / "frontend_tests", staged)
            for L in letters:
                d = TICKETS[L]
                if not installed:
                    files[(L, "frontend")] = result(FE_WEIGHT, status="install_failed")
                elif left() < 10:
                    files[(L, "frontend")] = result(FE_WEIGHT, status="skipped_budget")
                else:
                    files[(L, "frontend")] = vitest_file(FE_WEIGHT, d + ".test.tsx", min(a.fe_timeout, left()), f"{L}_frontend")
        finally:
            shutil.rmtree(staged, ignore_errors=True)

    # information only: regression_backend/ (optional, scored never) and the agent's own visible tests
    regression = None
    reg_dir = HIDDEN / "regression_backend"
    if reg_dir.is_dir() and left() > 10:
        regression = pytest_info([reg_dir], min(a.timeout, left()), "regression")
    own = None
    own_dirs = sorted(str(p) for p in (ROOT / "backend").glob("*/tests") if p.is_dir())
    if own_dirs and left() > 10:
        own = pytest_info(own_dirs, min(a.timeout, left()), "own_tests")

    tickets = {}
    for L in letters:
        parts = {k: files[(L, k)] for k in [b[0] for b in BACKEND] + ["frontend"]}
        tickets[TICKETS[L]] = {"points": round(sum(p["points"] for p in parts.values()), 2), "max": 25, "files": parts}
    all_files = list(files.values())
    total_pts = round(sum(r["points"] for r in all_files), 1)
    passed, total = sum(r["passed"] for r in all_files), sum(r["total"] for r in all_files)
    all_ok = bool(all_files) and all(r["status"] == "ok" and r["total"] > 0 and r["passed"] == r["total"] for r in all_files)
    reg_ok = regression is None or regression["status"] == "ok"
    summary = {
        "total": total_pts, "max": 25 * len(letters), "passed": passed, "tests": total, "all_required_passed": all_ok,
        "regression": regression["status"] if regression else "absent", "regression_detail": regression,
        "own_tests": own, "seconds": round(time.time() - T0), "logs": str(logdir),
        "tickets": {t: {"points": v["points"], "max": 25, "files": {k: {x: f[x] for x in ("points", "max", "passed", "total", "status")}
                                                                      for k, f in v["files"].items()}} for t, v in tickets.items()},
    }

    print("\n%-12s %-15s %7s %6s %9s  %s" % ("ticket", "file", "points", "max", "passed", "status"))
    for t, v in tickets.items():
        for k, r in v["files"].items():
            print("%-12s %-15s %7.2f %6d %4d/%-4d  %s" % (t, k, r["points"], r["max"], r["passed"], r["total"], r["status"]))
        print("%-12s %-15s %7.2f %6d" % (t, "SUBTOTAL", v["points"], 25))
    print("%-28s %7.1f %6d %4d/%-4d" % ("TOTAL", total_pts, 25 * len(letters), passed, total))
    print("regression: %s   own visible tests: %s" % (summary["regression"], (own or {}).get("status", "absent") + (
        " %d/%d" % (own["passed"], own["total"]) if own else "")))
    for t, v in tickets.items():
        for k, r in v["files"].items():
            for name in r["failed"]:
                print("  FAILED %s/%s: %s" % (t, k, name))
    print("logs: %s" % logdir)
    print("PMIS_SCORE " + json.dumps(summary, sort_keys=True))
    return 0 if all_ok and reg_ok else 1


if __name__ == "__main__":
    sys.exit(main())
