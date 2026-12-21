#!/usr/bin/env python3
"""Docker-free local benchmark runner: one headless Claude Code run per (task, arm, run),
scored with hidden tests, written in the Harbor job layout. Python 3.9, stdlib only."""
import argparse
import fnmatch
import json
import math
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import trial  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
# Repo layout: <root>/eval/local/run.py and <root>/jev-harness-router are siblings under the root.
ROUTER_DIR = os.path.join(os.path.dirname(os.path.dirname(HERE)), "jev-harness-router")
VERIFIER_SETUP_FAILED = "verifier_setup_failed"
PIPE_GRACE_S = 5
SCORING_PAIRS = [("jev-on", "jev-off"), ("jev-on-noboard", "jev-off"), ("jev-on", "jev-on-noboard"),
                 ("jev-on-noqa", "jev-off"), ("jev-on", "jev-on-noqa")]


def no_config_warning(arm):
    """The stderr warning for an arm without --config-dir, naming that arm."""
    if arm == "stock-native":
        return ("warning: arm stock-native has no --config-dir: it loads the ambient user profile "
                "including JEV rules and agents and is NOT a native baseline; build one with "
                "eval/local/make_native_config.py DIR and pass --config-dir stock-native=DIR")
    if arm == "stock":
        return ("warning: arm %s has no --config-dir: user-level settings are excluded by "
                "--setting-sources, but the login and plugins directory are shared" % arm)
    return ("warning: arm %s has no --config-dir: without an isolated config directory, "
            "%s still loads the installed rules and agent definitions" % (arm, arm))


def eprint(*a):
    print(*a, file=sys.stderr)


def parse_args(argv):
    # Abbreviations are off: a new option must never change what an existing prefix means.
    p = argparse.ArgumentParser(description="Local Claude Code benchmark runner (no Docker).",
                                allow_abbrev=False)
    p.add_argument("--tasks", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--model", required=True, help="full model id; bare aliases are rejected")
    p.add_argument("--arms")
    p.add_argument("--parallel-team", action="store_true",
                   help="compare stock solo execution with JEV's normal delegation")
    p.add_argument("--effort", metavar="LEVEL",
                   help="export CLAUDE_CODE_EFFORT_LEVEL=LEVEL (low|medium|high|xhigh|max) to every arm")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--only", action="append", default=[], metavar="GLOB")
    p.add_argument("--max-turns", type=int, default=60)
    p.add_argument("--timeout-s", type=float, default=1800)
    p.add_argument("--claude-bin", default="claude")
    p.add_argument("--config-dir", action="append", default=[], metavar="ARM=DIR")
    p.add_argument("--permission-mode", default=trial.DEFAULT_PERMISSION_MODE)
    p.add_argument("--allowed-tools", default=trial.DEFAULT_ALLOWED_TOOLS)
    p.add_argument("--max-budget-usd", action="append", default=[], metavar="AMOUNT",
                   help="pass --max-budget-usd to every trial (finite, > 0; the last one wins)")
    p.add_argument("--strict-mcp-config", action="store_true")
    p.add_argument("--no-session-persistence", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--resume", action="store_true")
    a = p.parse_args(argv)
    if a.arms is None:
        a.arms = ",".join(trial.PARALLEL_ARMS if a.parallel_team else trial.DEFAULT_ARMS)
    for name in ("tasks", "out", "model", "arms", "claude_bin", "permission_mode", "allowed_tools"):
        if "\x00" in getattr(a, name):
            p.error("--%s must not contain a NUL character" % name.replace("_", "-"))
    for item in a.only + a.config_dir:
        if "\x00" in item:
            p.error("--only / --config-dir values must not contain a NUL character")
    if not math.isfinite(a.timeout_s) or a.timeout_s <= 0:
        p.error("--timeout-s must be a finite positive number")
    budget = None
    for raw in a.max_budget_usd:
        try:
            budget = float(raw)
        except ValueError:
            budget = None
        if budget is None or not math.isfinite(budget) or budget <= 0:
            eprint("error: --max-budget-usd must be a finite number > 0, got %r" % raw)
            raise SystemExit(1)
    a.max_budget_usd = budget
    if a.max_turns < 1:
        p.error("--max-turns must be >= 1")
    err = trial.validate_model(a.model)
    if err:
        p.error(err)
    if os.sep in a.claude_bin or (os.altsep and os.altsep in a.claude_bin):
        a.claude_bin = os.path.abspath(a.claude_bin)
    a.arms = [x.strip() for x in a.arms.split(",") if x.strip()]
    for arm in a.arms:
        if arm not in trial.ARM_ENV:
            p.error("unknown arm %r (known: %s)" % (arm, ", ".join(trial.ARM_ENV)))
    if len(set(a.arms)) != len(a.arms) or not a.arms:
        p.error("--arms must be a non-empty list without duplicates")
    if a.parallel_team and not set(a.arms) <= set(trial.PARALLEL_ARMS):
        p.error("--parallel-team takes only the arms " + ", ".join(trial.PARALLEL_ARMS))
    if a.effort is not None and a.effort not in ("low", "medium", "high", "xhigh", "max"):
        p.error("--effort must be one of low, medium, high, xhigh, max")
    if a.runs < 1:
        p.error("--runs must be >= 1")
    cfg = {}
    for item in a.config_dir:
        arm, sep, d = item.partition("=")
        if not sep or arm not in trial.ARM_ENV or not d:
            p.error("--config-dir expects ARM=DIR with a known arm, got %r" % item)
        cfg[arm] = os.path.abspath(os.path.expanduser(d))
    a.config_dirs = cfg
    return a


def task_error(tid, field, why):
    return SystemExit("task %s: field %s: %s" % (tid, field, why))


def inside(path, root):
    """True when real path `path` equals or is under real path `root` (component-wise)."""
    return os.path.commonpath([path, root]) == root


def check_symlinks(tid, root):
    """Every symlink under `root` must be relative and resolve inside `root` (an absolute
    link would still point at the source after copying)."""
    real_root = os.path.realpath(root)
    name = os.path.basename(root)
    for dp, dns, fns in os.walk(root):
        for n in dns + fns:
            p = os.path.join(dp, n)
            if not os.path.islink(p):
                continue
            rel = os.path.relpath(p, root)
            if os.path.isabs(os.readlink(p)):
                raise task_error(tid, name, "symlink %s is absolute; use a relative link" % rel)
            target = os.path.realpath(p)
            if not inside(target, real_root):
                raise task_error(tid, name, "symlink %s resolves outside %s/ (%s)" % (rel, name, target))


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def is_real_dir(path):
    return not os.path.islink(path) and os.path.isdir(path)


def read_prompt_file(tid, base, pf):
    field = "prompt_file"
    if not isinstance(pf, str) or not pf:
        raise task_error(tid, field, "must be a non-empty string")
    if "\x00" in pf:
        raise task_error(tid, field, "must not contain a NUL character")
    if os.sep in pf or (os.altsep and os.altsep in pf) or pf in (os.curdir, os.pardir):
        raise task_error(tid, field, "%r must name a file directly inside the task directory" % pf)
    path = os.path.join(base, pf)
    try:
        st = os.lstat(path)
    except OSError as e:
        raise task_error(tid, field, "cannot read %s (%s)" % (pf, e))
    if not stat.S_ISREG(st.st_mode):
        raise task_error(tid, field, "%s must be a regular file, not a symlink or directory" % pf)
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError) as e:
        raise task_error(tid, field, "cannot read %s (%s)" % (pf, e))


def is_task_candidate(root, name):
    """Directories under --tasks are tasks, except hidden ones and Python caches."""
    return (not name.startswith(".") and name != "__pycache__"
            and os.path.isdir(os.path.join(root, name)))


def load_tasks(root, only):
    tasks = {}
    if not os.path.isdir(root):
        raise SystemExit("--tasks %s is not a directory" % root)
    for tid in sorted(os.listdir(root)):
        if not is_task_candidate(root, tid):
            continue
        if only and not any(fnmatch.fnmatch(tid, g) for g in only):
            continue
        base = os.path.join(root, tid)
        spec_path = os.path.join(base, "task.json")
        if not os.path.isfile(spec_path):
            raise task_error(tid, "task.json", "missing or not a regular file")
        try:
            with open(spec_path, encoding="utf-8") as f:
                spec = json.load(f)
        except (OSError, ValueError) as e:
            raise task_error(tid, "task.json", "unreadable or not JSON (%s)" % e)
        if not isinstance(spec, dict):
            raise task_error(tid, "task.json", "must be a JSON object")
        for sub in ("workspace", "hidden", "reference"):
            p = os.path.join(base, sub)
            if sub == "reference" and not os.path.lexists(p):
                continue
            if not is_real_dir(p):
                raise task_error(tid, sub, "must be a real directory (not a symlink)")
        check_symlinks(tid, os.path.join(base, "workspace"))
        has_prompt, has_file = "prompt" in spec, "prompt_file" in spec
        if has_prompt == has_file:
            raise task_error(tid, "prompt", "give exactly one of prompt / prompt_file")
        if has_prompt:
            prompt, field = spec["prompt"], "prompt"
        else:
            field = "prompt_file"
            prompt = read_prompt_file(tid, base, spec["prompt_file"])
        if not isinstance(prompt, str) or not prompt.strip():
            raise task_error(tid, field, "must give a non-empty prompt string")
        if "\x00" in prompt:
            raise task_error(tid, field, "prompt must not contain a NUL character")
        cmd = spec.get("test_cmd")
        if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
            raise task_error(tid, "test_cmd", "must be a non-empty list of strings")
        if any("\x00" in x for x in cmd):
            raise task_error(tid, "test_cmd", "must not contain a NUL character")
        timeout = spec.get("test_timeout_s", 120)
        if not is_number(timeout) or not math.isfinite(timeout) or timeout <= 0:
            raise task_error(tid, "test_timeout_s", "must be a finite positive number")
        tasks[tid] = {"id": tid, "dir": base, "prompt": prompt, "test_cmd": cmd, "test_timeout_s": timeout}
    return tasks


def check_out_dir(tasks_root, out):
    """--out must not be "/" or overlap the tasks directory (inside, equal, or containing it)."""
    t, o = os.path.realpath(tasks_root), os.path.realpath(out)
    if o == os.path.realpath(os.sep) or inside(o, t) or inside(t, o):
        raise SystemExit("--out %s overlaps the tasks directory %s (or is the filesystem root); "
                         "choose a separate directory" % (out, tasks_root))


def check_trial_parent(args, arm):
    """The real path of <out>/<arm> must be inside the real --out and outside the tasks
    tree (an arm directory may be a symlink)."""
    parent = os.path.realpath(os.path.join(args.out, arm))
    out_real, tasks_real = os.path.realpath(args.out), os.path.realpath(args.tasks)
    if parent == out_real or not inside(parent, out_real) or inside(parent, tasks_real):
        raise SystemExit("arm directory %s resolves to %s, which is outside --out %s or inside the tasks "
                         "directory; refusing to write" % (os.path.join(args.out, arm), parent, args.out))


_DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _dir_id(fd):
    st = os.fstat(fd)
    return st.st_dev, st.st_ino


class _DirCursor:
    """One open directory descriptor moved down and up a tree, so neither the recursion
    limit, the path length limit nor the descriptor limit depends on the tree's depth.
    Descends only into real directories (O_NOFOLLOW); going back up checks the parent is
    still the directory it came from."""

    def __init__(self, path):
        self.fd = os.open(path, _DIR_FLAGS | _NOFOLLOW)
        self.ids = []

    def down(self, name):
        fd = os.open(name, _DIR_FLAGS | _NOFOLLOW, dir_fd=self.fd)
        self.ids.append(_dir_id(self.fd))
        os.close(self.fd)
        self.fd = fd

    def up(self):
        fd = os.open(os.pardir, _DIR_FLAGS, dir_fd=self.fd)
        os.close(self.fd)
        self.fd = fd
        if _dir_id(fd) != self.ids.pop():
            raise OSError("directory moved while walking it")

    def close(self):
        os.close(self.fd)


def check_arm_aliases(args):
    """Two arms whose output directories resolve to the same real path would overwrite
    each other's trials."""
    seen = {}
    for arm in args.arms:
        real = os.path.realpath(os.path.join(args.out, arm))
        if real in seen:
            raise SystemExit("arm directories %s and %s both resolve to %s; refusing to write" % (
                os.path.join(args.out, seen[real]), os.path.join(args.out, arm), real))
        seen[real] = arm


def remove_tree(path):
    """Remove the directory tree at `path` iteratively, never following symlinks."""
    cur = _DirCursor(path)
    names = []
    try:
        while True:
            child = None
            with os.scandir(cur.fd) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        child = e.name
                        break
                    os.unlink(e.name, dir_fd=cur.fd)
            if child is not None:
                cur.down(child)
                names.append(child)
            elif names:
                cur.up()
                os.rmdir(names.pop(), dir_fd=cur.fd)
            else:
                break
    finally:
        cur.close()
    os.rmdir(path)


def remove_path(path):
    """Remove whatever is at `path` without following a symlink there."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(st.st_mode):
        remove_tree(path)
    else:
        os.unlink(path)


def cleanup_workspace(path):
    """Remove the temp workspace. Never raises: returns an error string or None."""
    try:
        remove_tree(path)
        return None
    except (Exception, RecursionError) as e:
        return "%s: %s" % (type(e).__name__, e)


def _path_max(path):
    try:
        return os.pathconf(path, "PC_PATH_MAX")
    except (OSError, ValueError, AttributeError):
        return 1024


def link_inside(real_dir, target, real_root, limit):
    """True when a link in real directory `real_dir` with `target` resolves to an existing
    path inside `real_root`. Paths too long to resolve reliably count as outside."""
    joined = os.path.join(real_dir, target)
    if len(joined) >= limit:
        return False
    real = os.path.realpath(joined)
    return len(real) < limit and os.path.exists(real) and inside(real, real_root)


def remove_outside_links(real_work):
    """Remove every symlink under `real_work` whose target resolves outside it (dangling
    links included); return their relative paths. Never follows a link while walking."""
    limit = _path_max(real_work)
    removed = []
    cur = _DirCursor(real_work)

    def scan(rel):
        links, subdirs = [], []
        with os.scandir(cur.fd) as it:
            for e in it:
                if e.is_symlink():
                    links.append(e.name)
                elif e.is_dir(follow_symlinks=False):
                    subdirs.append(e.name)
        real_dir = os.path.join(real_work, rel) if rel else real_work
        for n in sorted(links):
            if not link_inside(real_dir, os.readlink(n, dir_fd=cur.fd), real_work, limit):
                os.unlink(n, dir_fd=cur.fd)
                removed.append(os.path.join(rel, n) if rel else n)
        return [rel, sorted(subdirs, reverse=True)]

    try:
        stack = [scan("")]
        while stack:
            rel, subdirs = stack[-1]
            if subdirs:
                n = subdirs.pop()
                cur.down(n)
                stack.append(scan(os.path.join(rel, n) if rel else n))
            else:
                stack.pop()
                if stack:
                    cur.up()
    finally:
        cur.close()
    return removed


def _raise(err):
    raise err


def overlay_hidden(src, dst, real_dst):
    """Copy the trusted `src` tree over the untrusted temp workspace `dst`. Whatever the
    agent left at a destination path is removed first unless it is a real directory where
    a directory is needed (lstat only, links are never followed); every directory written
    into must resolve inside `real_dst`."""
    st = os.lstat(dst)
    if not stat.S_ISDIR(st.st_mode) or os.path.realpath(dst) != real_dst:
        raise RuntimeError("temp workspace %s was replaced" % dst)
    # Any error reading hidden/ aborts the overlay: an incomplete copy must never be graded.
    for dp, dns, fns in os.walk(src, onerror=_raise):
        rel = os.path.relpath(dp, src)
        tdir = dst if rel == os.curdir else os.path.join(dst, rel)
        if not inside(os.path.realpath(tdir), real_dst):
            raise RuntimeError("overlay directory %s resolves outside the temp workspace" % tdir)
        for n in dns + fns:
            s, d = os.path.join(dp, n), os.path.join(tdir, n)
            if os.path.islink(s):
                remove_path(d)
                os.symlink(os.readlink(s), d)
            elif n in dns:
                try:
                    is_dir = stat.S_ISDIR(os.lstat(d).st_mode)
                except FileNotFoundError:
                    is_dir = False
                if not is_dir:
                    remove_path(d)
                    os.mkdir(d)
            else:
                remove_path(d)
                shutil.copy2(s, d)


def run_capture(argv, cwd, env, timeout_s):
    """Run in its own process group; kill the group on timeout. Returns
    (stdout, stderr, returncode, timed_out, launch_error) with stdout and stderr as the raw
    bytes the child produced. launch_error is a message when the process could not be
    started (stdout/stderr are then empty), else None. Partial output survives a timeout,
    and a process outside the group that still holds the pipes cannot hang the run."""
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)
    except (OSError, ValueError) as e:
        return b"", b"", None, False, "failed to start %s: %s" % (argv[0], e)
    try:
        out, err = proc.communicate(timeout=timeout_s)
        return out, err, proc.returncode, False, None
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            out, err = proc.communicate(timeout=PIPE_GRACE_S)
        except subprocess.TimeoutExpired as e:
            out, err = e.output, e.stderr
            for pipe in (proc.stdout, proc.stderr):
                try:
                    pipe.close()
                except OSError:
                    pass
            proc.kill()
            proc.wait()
        return out or b"", err or b"", proc.returncode, True, None


def decode(data):
    return (data or b"").decode("utf-8", errors="replace")


def claude_version(claude_bin, env):
    try:
        out, _, rc, timed_out, _ = run_capture([claude_bin, "--version"], None, env, 20)
        return decode(out).strip() or None if rc == 0 and not timed_out else None
    except Exception:
        return None


def events_path(config_dir):
    d = config_dir or os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(d, "jev-router", "events.jsonl")


def write_json(path, obj):
    """Strict JSON only: a non-finite float that was not sanitised raises."""
    text = json.dumps(obj, indent=2, allow_nan=False)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text + "\n")


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def build_arm_argv(args, prompt, arm):
    return trial.build_argv(args.claude_bin, prompt, args.model, args.max_turns,
                            args.permission_mode, args.allowed_tools, arm=arm,
                            max_budget_usd=args.max_budget_usd,
                            strict_mcp_config=args.strict_mcp_config,
                            no_session_persistence=args.no_session_persistence,
                            parallel_team=args.parallel_team)


def integration_counts(stdout):
    matches = re.findall(r"^JEV_INTEGRATION_TESTS=([0-9]{1,9})/([0-9]{1,9})$", stdout, re.MULTILINE)
    if len(matches) != 1:
        return None
    passed, total = map(int, matches[0])
    return {"passed": passed, "total": total} if 0 < total and passed <= total else None


def run_trial(args, task, step, version):
    arm, r = step["arm"], step["run"]
    name = "%s__r%d" % (task["id"], r)
    tdir = os.path.join(args.out, arm, name)
    check_trial_parent(args, arm)
    remove_path(tdir)
    config_dir = args.config_dirs.get(arm)
    env = trial.build_env(os.environ, arm, config_dir, args.parallel_team)
    if args.effort:
        env["CLAUDE_CODE_EFFORT_LEVEL"] = args.effort
    argv = build_arm_argv(args, task["prompt"], arm)
    started = trial.now_iso()
    clock_start = time.monotonic()
    work = tempfile.mkdtemp(prefix="jev-local-")
    real_work = os.path.realpath(work)
    tb = ""
    removed_links = None
    try:
        shutil.copytree(os.path.join(task["dir"], "workspace"), work, symlinks=True, dirs_exist_ok=True)
        agent_started = trial.now_iso()
        stdout, stderr, rc, timed_out, launch_error = run_capture(argv, work, env, args.timeout_s)
        agent_finished = trial.now_iso()
        parsed = trial.parse_stream(decode(stdout))
        if launch_error:
            reason = "launch_failed (%s)" % launch_error
        else:
            reason = trial.classify_errored(parsed, timed_out, rc, decode(stderr))
        reward, test_output, integration = None, "not run: trial errored\n", None
        if not reason or reason == "timeout":
            # A timed-out agent still gets its work graded (a failed, full-length trial).
            # Everything below touches what the agent left behind: any failure is recorded
            # on this trial, never allowed to abort the run.
            try:
                removed_links = remove_outside_links(real_work)
                overlay_hidden(os.path.join(task["dir"], "hidden"), work, real_work)
                tout, terr, trc, tto, terr_launch = run_capture(
                    task["test_cmd"], work, trial.verifier_env(os.environ), task["test_timeout_s"])
                if terr_launch:
                    raise RuntimeError(terr_launch)
                tout, terr = decode(tout), decode(terr)
                reward = 1 if (trc == 0 and not tto) else 0
                if args.parallel_team and not tto:
                    integration = integration_counts(tout)
                test_output = "exit code: %s%s\n--- stdout ---\n%s\n--- stderr ---\n%s\n" % (
                    trc, " (timed out)" if tto else "", tout, terr)
            except Exception:
                tb = traceback.format_exc()
                reward, reason = None, VERIFIER_SETUP_FAILED
                test_output = "not run: verifier setup failed\n" + tb
        finished = trial.now_iso()
        end_to_end_s = round(time.monotonic() - clock_start, 3)

        result = trial.build_result(task["id"], r, started, finished, agent_started, agent_finished,
                                    parsed, reward, reason, tb)
        res = parsed["result"] or {}
        turns = res.get("num_turns")
        write_json(os.path.join(tdir, "agent", "trajectory.json"),
                   {"final_metrics": {"total_steps": trial.finite_number(turns)}})
        write_bytes(os.path.join(tdir, "agent", "stdout.jsonl"), stdout)
        write_bytes(os.path.join(tdir, "agent", "stderr.txt"), stderr)
        write_text(os.path.join(tdir, "verifier", "test-output.txt"), test_output)
        source = trial.token_totals(parsed["result"])[0]
        mu = res.get("modelUsage") if isinstance(res.get("modelUsage"), dict) else None
        jev = {
            "command": trial.recorded_command(argv),
            "arm": arm, "model": args.model, "claude_version": version, "order_index": step["index"],
            "task": task["id"], "run": r,
            "errored": bool(reason), "errored_reason": reason,
            "subtype": res.get("subtype"),
            "usage": trial.usage_numbers(res) if parsed["result"] else None,
            "usage_raw": res.get("usage") if parsed["result"] else None,
            "usage_source": source,
            "model_usage_raw": mu,
            "models_used": sorted(mu) if mu else [],
            "subagent_tokens_missing": source == "usage" and parsed["agent_calls"] > 0,
            "init": parsed["init"],
            "agent_calls": parsed["agent_calls"], "agent_types": parsed["agent_types"],
            "skill_calls": parsed["skill_calls"], "skills": parsed["skills"], "codex_calls": parsed["codex_calls"],
            "permission_denied": parsed["permission_denied"],
            "permission_denied_async": parsed["permission_denied_async"],
            "session_id": parsed["session_id"], "context": parsed["context"],
            "removed_links": removed_links, "cleanup_error": None,
        }
        if args.parallel_team:
            peak = parsed["peak_parallel_builders"]
            jev["parallel_team"] = {
                "end_to_end_s": end_to_end_s,
                "integration_tests": integration,
                "builders_started": parsed["builders_started"],
                "peak_parallel_builders": peak,
                "agent_calls": parsed["agent_calls"],
                "execution_format_met": (peak > 1 if arm == "jev-on"
                                         else parsed["result"] is not None
                                         and (arm == "stock-native" or parsed["agent_calls"] == 0)),
            }
        jev["effort"] = env.get("CLAUDE_CODE_EFFORT_LEVEL")
        jev.update(trial.route_fields(events_path(config_dir), parsed["session_id"]))
        # Values copied from the stream may hold non-finite floats, nest arbitrarily deep or
        # hold unprintable integers: unsafe fields become null and are named in metadata_dropped.
        jev = trial.bound_metadata(jev)
        jev_path = os.path.join(tdir, "jev.json")
        write_json(jev_path, jev)
        # result.json last: its presence marks the trial as finished for --resume.
        write_json(os.path.join(tdir, "result.json"), result)
    except BaseException:
        # A runner bug, an artifact write error or an interrupt: clean up, then re-raise.
        cleanup_workspace(work)
        raise
    # Every artifact is on disk before cleanup; a cleanup failure is recorded, never raised.
    err = cleanup_workspace(work)
    if err:
        eprint("warning: could not remove temp workspace %s (%s); remove it by hand" % (work, err))
        jev["cleanup_error"] = err
        write_json(jev_path, jev)
    return result


def valid_result(path):
    try:
        with open(path, encoding="utf-8") as f:
            obj = trial.strict_loads(f.read())
        return obj if isinstance(obj, dict) and isinstance(obj.get("task_name"), str) else None
    except (OSError, ValueError, RecursionError):
        return None


def summarize(args, plan):
    lines = []
    for arm in args.arms:
        n = solved = errored = format_met = solved_with_format = 0
        for step in plan:
            if step["arm"] != arm:
                continue
            tdir = os.path.join(args.out, arm, "%s__r%d" % (step["task"], step["run"]))
            res = valid_result(os.path.join(tdir, "result.json"))
            if res is None:
                continue
            n += 1
            met = False
            if args.parallel_team:
                detail = valid_metadata(os.path.join(tdir, "jev.json")).get("parallel_team")
                met = isinstance(detail, dict) and detail.get("execution_format_met") is True
                format_met += met
            vr = res.get("verifier_result")
            rewards = vr.get("rewards") if isinstance(vr, dict) else None
            reward = rewards.get("reward") if isinstance(rewards, dict) else None
            if is_number(reward) and reward == 1:
                solved += 1
                solved_with_format += met
            elif isinstance(res.get("exception_info"), dict) and not isinstance(rewards, dict):
                errored += 1
        line = "%s: trials=%d solved=%d errored=%d" % (arm, n, solved, errored)
        if args.parallel_team:
            line += " execution_format_met=%d/%d solved_with_format=%d" % (format_met, n, solved_with_format)
        lines.append(line)
    return lines


def valid_metadata(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = trial.strict_loads(f.read())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def scoring_commands(args):
    """One command per applicable pair of arms."""
    cmds = []
    out = os.path.abspath(args.out)
    for first, second in SCORING_PAIRS:
        if first in args.arms and second in args.arms:
            cmds.append("cd %s && npm run eval:agent -- --arm %s --arm %s --k %d" % (
                shlex.quote(ROUTER_DIR),
                shlex.quote("%s=%s" % (first, os.path.join(out, first))),
                shlex.quote("%s=%s" % (second, os.path.join(out, second))), args.runs))
    return cmds


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    check_out_dir(args.tasks, args.out)
    tasks = load_tasks(args.tasks, args.only)
    if not tasks:
        eprint("no tasks selected under %s" % args.tasks)
        return 2
    plan = trial.plan_order(sorted(tasks), args.arms, args.runs)

    ignored = trial.inherited_switches(os.environ)
    if ignored:
        eprint("note: %s set in the parent environment: ignored (each arm sets its own)" % ", ".join(ignored))
    for arm in args.arms:
        if arm not in args.config_dirs:
            eprint(no_config_warning(arm))

    if args.dry_run:
        for step in plan:
            t = tasks[step["task"]]
            cfg = args.config_dirs.get(step["arm"])
            argv_ = build_arm_argv(args, t["prompt"], step["arm"])
            print("#%d arm=%s task=%s run=%d" % (step["index"], step["arm"], step["task"], step["run"]))
            print("  argv: %s" % shlex.join(argv_))
            print("  env (extra names): %s" % ", ".join(trial.arm_env_names(step["arm"], cfg, args.parallel_team,
                                                                  os.environ.get("CLAUDE_CODE_EFFORT_LEVEL") or args.effort)))
        return 0

    check_arm_aliases(args)
    version = claude_version(args.claude_bin, trial.build_env(os.environ, args.arms[0], None))
    os.makedirs(args.out, exist_ok=True)
    for step in plan:
        path = os.path.join(args.out, step["arm"], "%s__r%d" % (step["task"], step["run"]), "result.json")
        done = valid_result(path) if args.resume else None
        # A trial recorded under another effort is not comparable: rerun it.
        if done is not None and valid_metadata(os.path.join(os.path.dirname(path), "jev.json")).get("effort") != (
                args.effort or os.environ.get("CLAUDE_CODE_EFFORT_LEVEL")):
            done = None
        if done is not None and (not args.parallel_team or
                                 "parallel_team" in valid_metadata(os.path.join(os.path.dirname(path), "jev.json"))):
            print("[%d/%d] skip (resume) %s %s r%d" % (step["index"] + 1, len(plan), step["arm"], step["task"], step["run"]))
            continue
        print("[%d/%d] %s %s r%d" % (step["index"] + 1, len(plan), step["arm"], step["task"], step["run"]), flush=True)
        res = run_trial(args, tasks[step["task"]], step, version)
        status = "ERRORED: " + res["exception_info"]["exception_message"] if res["exception_info"] else \
            "reward=%s" % res["verifier_result"]["rewards"]["reward"]
        if args.parallel_team:
            detail = valid_metadata(os.path.join(os.path.dirname(path), "jev.json"))["parallel_team"]
            counts = detail["integration_tests"]
            cost = (res["agent_result"] or {}).get("cost_usd")
            status += " | end_to_end=%.3fs cost=%s integration=%s builders_started=%d peak_parallel_builders=%d format=%s" % (
                detail["end_to_end_s"], "$%.4f" % cost if cost is not None else "unavailable",
                "%(passed)d/%(total)d" % counts if counts else "unavailable",
                detail["builders_started"], detail["peak_parallel_builders"],
                "met" if detail["execution_format_met"] else "unverified")
        print("    " + status, flush=True)
    for line in summarize(args, plan):
        print(line)
    if args.parallel_team:
        return 0
    cmds = scoring_commands(args)
    if not cmds:
        print("score with: needs two arms")
    else:
        print("score with:")
        for c in cmds:
            print("  " + c)
    return 0


if __name__ == "__main__":
    sys.exit(main())
