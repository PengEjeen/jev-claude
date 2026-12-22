#!/usr/bin/env python3
"""Hidden grader for edms-review-flow. Run from the workspace root after the overlay (hidden/ copied in).

Every area is run on its own (own pytest / vitest process, own timeout), so a collection failure or a hang in one
area scores 0 for that area only. Prints a table and one machine-readable line `EDMS_SCORE {json}`.
Exit 0 only when every test of every area passed, otherwise 1.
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
HIDDEN = Path(__file__).resolve().parent

# (area key, weight, kind, file)
BACKEND = [
    ("workflow", 25, "test_area_workflow.py"),
    ("permissions", 20, "test_area_permissions.py"),
    ("list_query", 15, "test_area_list_query.py"),
    ("history_dashboard", 15, "test_area_history_dashboard.py"),
    ("compat", 10, "test_area_compat.py"),
]
FRONTEND = [("list", 5, "list.test.tsx"), ("detail", 5, "detail.test.tsx"), ("dashboard", 5, "dashboard.test.tsx")]

logdir = Path(tempfile.mkdtemp(prefix="edms-score-"))
T0 = time.time()


def run(cmd, cwd, timeout, log, env=None):
    """Run a command in its own process group; returns (returncode or None on timeout)."""
    e = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    e['EDMS_HIDDEN_DIR'] = str(HIDDEN)
    e.update(env or {})
    with open(log, "w") as fh:
        p = subprocess.Popen(cmd, cwd=str(cwd), env=e, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return p.wait(timeout=max(5, timeout))
        except subprocess.TimeoutExpired:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(p.pid, sig)
                except ProcessLookupError:
                    break
                time.sleep(2)
            return None


def result(weight, passed=0, total=0, status="ok", failed=()):
    pts = round(weight * passed / total, 2) if total else 0.0
    return {"max": weight, "points": pts, "passed": passed, "total": total, "status": status, "failed": list(failed)[:25]}


def pytest_area(weight, fname, timeout):
    xml = logdir / (fname + ".xml")
    log = logdir / (fname + ".log")
    backend = ROOT / "backend"
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-rA", "-o", "addopts=", "--junitxml=" + str(xml)]
    if (backend / "pytest.ini").exists():
        cmd[3:3] = ["-c", "pytest.ini", "--rootdir", "."]
    cmd.append(str(HIDDEN / "backend_tests" / fname))
    rc = run(cmd, backend, timeout, log, {"DJANGO_SETTINGS_MODULE": "config.settings"})
    if rc is None:
        return result(weight, status="timeout")
    try:
        cases = ET.parse(xml).getroot().iter("testcase")
        passed, total, failed = 0, 0, []
        for c in cases:
            if c.find("skipped") is not None:
                continue
            total += 1
            if c.find("failure") is None and c.find("error") is None:
                passed += 1
            else:
                failed.append(c.get("name"))
    except (ET.ParseError, FileNotFoundError):
        return result(weight, status="collect_error")
    if total == 0 or rc >= 2:  # 2 = interrupted (collection error), 3/4/5 = internal/usage/no tests
        return result(weight, status="collect_error", failed=failed)
    return result(weight, passed, total, "ok" if passed == total else "failed", failed)


def vitest_area(weight, fname, timeout):
    out = logdir / (fname + ".json")
    log = logdir / (fname + ".log")
    fe = ROOT / "frontend"
    cmd = ["npx", "--no-install", "vitest", "run", "--config", "__hidden_fe__/vitest.hidden.config.ts", "--root", ".",
           "__hidden_fe__/" + fname, "--reporter=json", "--outputFile=" + str(out)]
    rc = run(cmd, fe, timeout, log)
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
    ap.add_argument("--fe-timeout", type=int, default=300, help="per frontend test file, seconds")
    ap.add_argument("--budget", type=int, default=1140, help="overall seconds (default 19 min)")
    ap.add_argument("--only", default="", help="comma separated area keys (backend names or frontend_<part>)")
    a = ap.parse_args()
    only = {x for x in a.only.split(",") if x}

    def left():
        return a.budget - (time.time() - T0)

    areas = {}
    for key, w, fname in BACKEND:
        if only and key not in only:
            continue
        areas[key] = result(w, status="skipped_budget") if left() < 10 else pytest_area(w, fname, min(a.timeout, left()))

    fe_parts = {}
    fe_wanted = [(k, w, f) for k, w, f in FRONTEND if not only or ("frontend_" + k) in only]
    if fe_wanted:
        fe = ROOT / "frontend"
        installed = (fe / "node_modules").is_dir()
        if not installed and fe.is_dir():
            rc = run(["npm", "ci", "--prefer-offline", "--no-audit", "--no-fund"], fe, min(600, max(30, left() - 60)),
                     logdir / "npm-ci.log")
            installed = rc == 0 and (fe / "node_modules").is_dir()
        staged = fe / "__hidden_fe__"
        try:
            if installed:
                shutil.rmtree(staged, ignore_errors=True)
                shutil.copytree(HIDDEN / "frontend_tests", staged)
            for k, w, fname in fe_wanted:
                if not installed:
                    fe_parts[k] = result(w, status="install_failed")
                elif left() < 10:
                    fe_parts[k] = result(w, status="skipped_budget")
                else:
                    fe_parts[k] = vitest_area(w, fname, min(a.fe_timeout, left()))
        finally:
            shutil.rmtree(staged, ignore_errors=True)
        fe_total = {
            "max": sum(p["max"] for p in fe_parts.values()),
            "points": round(sum(p["points"] for p in fe_parts.values()), 2),
            "passed": sum(p["passed"] for p in fe_parts.values()),
            "total": sum(p["total"] for p in fe_parts.values()),
            "status": "ok" if all(p["status"] == "ok" for p in fe_parts.values()) else "failed",
            "parts": fe_parts,
        }
        areas["frontend"] = fe_total

    total_pts = round(sum(r["points"] for r in areas.values()), 1)
    passed = sum(r["passed"] for r in areas.values())
    total = sum(r["total"] for r in areas.values())
    complete = bool(only) or len(areas) == len(BACKEND) + 1
    all_ok = complete and bool(areas) and all(
        r["status"] == "ok" and r["total"] > 0 and r["passed"] == r["total"] for r in areas.values())
    summary = {"total": total_pts, "max": 100, "passed": passed, "tests": total, "all_required_passed": all_ok,
               "areas": {k: {x: v[x] for x in ("points", "max", "passed", "total", "status")} for k, v in areas.items()},
               "seconds": round(time.time() - T0), "logs": str(logdir)}
    if "frontend" in areas:
        summary["areas"]["frontend"]["parts"] = {k: {x: v[x] for x in ("points", "max", "passed", "total", "status")}
                                                 for k, v in fe_parts.items()}

    print("\n%-22s %7s %6s %9s  %s" % ("area", "points", "max", "passed", "status"))
    for k, r in areas.items():
        print("%-22s %7.2f %6d %4d/%-4d  %s" % (k, r["points"], r["max"], r["passed"], r["total"], r["status"]))
        for p, pr in r.get("parts", {}).items():
            print("  %-20s %7.2f %6d %4d/%-4d  %s" % (p, pr["points"], pr["max"], pr["passed"], pr["total"], pr["status"]))
    print("%-22s %7.1f %6d %4d/%-4d" % ("TOTAL", total_pts, 100, passed, total))
    for k, r in areas.items():
        for name in r.get("failed", []):
            print("  FAILED %s: %s" % (k, name))
        for p, pr in r.get("parts", {}).items():
            for name in pr["failed"]:
                print("  FAILED frontend_%s: %s" % (p, name))
    print("logs: %s" % logdir)
    print("EDMS_SCORE " + json.dumps(summary, sort_keys=True))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
