"""Pure configuration builders for the JEV benchmark arms. Python 3.9, stdlib only.

No Harbor import and no I/O beyond reading files under the repository. Everything the Harbor
agent subclass (jev_agent.py) decides lives here so it can be unit-tested on a machine
without Docker or Harbor.

Arms:
  jev-off  plain Claude Code; the only difference is JEV_DISABLED=1 in the agent environment.
  jev-on   Claude Code plus this repository's JEV hooks, agent definitions and rule file.

Mirrors install.sh (the `scripts = [...]` list and the hook command template). A test parses
install.sh and fails if the two drift.
"""
import copy
import json
import os
import posixpath
import shlex
from typing import Dict, List, Mapping, Optional, Tuple

REMOTE_ROUTER_DIR = "/opt/jev-harness-router"
# Staging area inside the container for files that belong in Claude Code's config dir. Harbor
# points CLAUDE_CONFIG_DIR at a per-trial directory that only exists at run() time, so the
# agent copies from here at the start of run() (see jev_agent.py).
REMOTE_CONFIG_DIR = "/opt/jev-claude-config"

ARMS = ("jev-on", "jev-off")

# Names from jev-harness-router/.env.example. install.sh calls INFERENCE_API_KEY required (the
# hooks run with JEV_PROVIDER=none, the classifier off, which needs no key; install.sh still checks it); TYPESAFE_DEFAULT_MODEL is an optional pin. The other
# two names in that file (TYPESAFE_API_KEY, ANTHROPIC_API_KEY) are for other entry points.
REQUIRED_ENV = ("INFERENCE_API_KEY",)
OPTIONAL_ENV = ("TYPESAFE_DEFAULT_MODEL",)

# Same list as install.sh `scripts`: (event, matcher, script).
HOOK_SCRIPTS = (
    ("UserPromptSubmit", None, "claude-hook.ts"),
    ("PreToolUse", "Agent|Task", "claude-fork.ts"),
    ("PostToolUse", "Agent|Task", "claude-result.ts"),
    ("PostToolUseFailure", "Agent|Task", "claude-result.ts"),
    ("PostToolUse", "SubagentHandback", "claude-handoff.ts"),
    ("SubagentStop", None, "claude-handoff.ts"),
    ("SubagentStart", "jev-.*", "claude-handoff.ts"),
    ("PostToolUse", "Skill", "claude-result.ts"),
)
HOOK_TIMEOUT_SECONDS = 12
AGENT_NAMES = ("jev-explorer", "jev-builder", "jev-architect", "jev-researcher", "jev-reviewer")

_ROUTER_FILES = ("package.json", "package-lock.json", "tsconfig.json", "tsconfig.build.json")
_ROUTER_TREES = ("src", "bin")


def hook_command(router_dir: str, script: str) -> str:
    """The command install.sh writes for one hook, with `router_dir` as the install root."""
    return (
        'if [ "${JEV_DISABLED:-0}" = "1" ]; then exit 0; fi; '
        "cd %s && JEV_PROVIDER=none MOCK=0 exec ./node_modules/.bin/tsx bin/%s"
        % (shlex.quote(router_dir), script)
    )


def hook_settings(router_dir: str) -> dict:
    """Claude Code settings fragment registering the same hooks install.sh does."""
    hooks = {}  # type: Dict[str, list]
    for event, matcher, script in HOOK_SCRIPTS:
        group = {
            "hooks": [
                {
                    "type": "command",
                    "command": hook_command(router_dir, script),
                    "timeout": HOOK_TIMEOUT_SECONDS,
                }
            ]
        }  # type: dict
        if matcher:
            group["matcher"] = matcher
        hooks.setdefault(event, []).append(group)
    return {"hooks": hooks}


# Variables that define the arm. The arm owns them: extra_env (`--ae`) may repeat the arm's value
# but never change or remove it.
#   JEV_DISABLED: every hook command starts with `if [ "${JEV_DISABLED:-0}" = "1" ]; then exit 0; fi`
#     (install.sh hook template). jev-on sets "0" explicitly so an image-level value cannot silence it.
#   JEV_CODEX_DISABLED (jev-on only, lead decision D1): the container has no Codex CLI or login, so
#     the Codex QA gate cannot run. With it set to "1":
#       jev-harness-router/bin/claude-hook.ts:84 drops the "QA GATE: ... codex-task.sh verify" lines
#         (`!disableQa && process.env.JEV_CODEX_DISABLED !== "1" ? [ ...QA GATE... ]`);
#       jev-harness-router/src/claude-routing.ts:44 keeps Codex out of the routing candidates
#         (`includeCodex = ... && process.env.JEV_CODEX_DISABLED !== "1"`), so no codexMode route;
#       jev-harness-router/bin/codex-task.sh:68 exits early if it is run anyway.
#     Tests check that all three guards are still present in the router source.
ARM_CONTROL = {
    "jev-off": {"JEV_DISABLED": "1"},
    "jev-on": {"JEV_DISABLED": "0", "JEV_CODEX_DISABLED": "1"},
}  # type: Dict[str, Dict[str, str]]
CONTROL_NAMES = ("JEV_DISABLED", "JEV_CODEX_DISABLED")

# Variables the wrapper depends on but does not set itself, so extra_env (`--ae`) may not set them
# at all, on either arm (the value is irrelevant: any value is rejected).
#   CLAUDE_CONFIG_DIR: ClaudeCode.run() points it at <environment_logs_dir>/sessions, and
#     JevClaudeCode.run() copies the staged agents and rule there. Harbor applies extra_env with the
#     highest precedence, so an --ae value would send Claude Code (and the hooks, which read it in
#     src/claude-plugins.ts) to a directory without them.
# Checked and not listed: JEV_PROVIDER and MOCK are assigned inline in the hook command
# (`JEV_PROVIDER=none MOCK=0 exec ...`), which overrides any environment value. PATH also
# decides which `node` runs the hooks, but extra_env applies to setup as well, so the setup's node
# re-check sees the same PATH; rejecting it would also block legitimate use.
WRAPPER_OWNED_ENV = ("CLAUDE_CONFIG_DIR",)


def arm_env(arm: str, host_env: Mapping[str, str]) -> Dict[str, str]:
    """Environment variables the agent process needs for `arm`. Never includes other host vars.

    Error messages name variables, never values.
    """
    if arm == "jev-off":
        return dict(ARM_CONTROL[arm])
    if arm == "jev-on":
        missing = [name for name in REQUIRED_ENV if not host_env.get(name)]
        if missing:
            raise ValueError("jev-on needs these non-empty environment variables (host or --ae): " + ", ".join(missing))
        env = {name: host_env[name] for name in REQUIRED_ENV + OPTIONAL_ENV if host_env.get(name)}
        env.update(ARM_CONTROL[arm])
        return env
    raise ValueError("unknown arm %r; expected one of %s" % (arm, ", ".join(ARMS)))


def final_env(arm: str, host_env: Mapping[str, str], extra_env: Mapping[str, str]) -> dict:
    """The agent's extra_env for `arm`: Harbor's `--ae` values merged with the arm's, arm winning.

    - JEV_DISABLED / JEV_CODEX_DISABLED in extra_env must equal the arm's value (absent in the arm
      counts as a different value); otherwise ValueError, so `--ae` cannot change the arm.
    - WRAPPER_OWNED_ENV (CLAUDE_CONFIG_DIR) in extra_env is a ValueError for both arms, whatever
      the value.
    - REQUIRED_ENV / OPTIONAL_ENV: a non-empty extra_env value is preferred over host_env; an empty
      one is ignored (it never replaces a usable host value).
    - Every other extra_env variable passes through unchanged. Host variables are never copied
      except those listed above.
    Error messages name variables, never values.
    """
    if arm not in ARMS:
        raise ValueError("unknown arm %r; expected one of %s" % (arm, ", ".join(ARMS)))
    control = ARM_CONTROL[arm]
    for name in CONTROL_NAMES:
        if name in extra_env and extra_env[name] != control.get(name):
            raise ValueError(
                "%s is set by the arm and cannot be overridden through extra_env (--ae) for %s" % (name, arm)
            )
    for name in WRAPPER_OWNED_ENV:
        if name in extra_env:
            raise ValueError(
                "%s is fixed by the wrapper (Harbor's Claude Code runner sets it and the JEV files are "
                "staged there) and cannot be set through extra_env (--ae) for %s" % (name, arm)
            )
    sources = dict(host_env)
    for name in REQUIRED_ENV + OPTIONAL_ENV:
        if extra_env.get(name):
            sources[name] = extra_env[name]
    own = arm_env(arm, sources)
    merged = {name: value for name, value in extra_env.items() if not (name in REQUIRED_ENV + OPTIONAL_ENV and not value)}
    merged.update(own)
    return merged


def merge_settings(user: Optional[dict], hooks: dict) -> dict:
    """Claude Code settings: the user's `config` with `hooks["hooks"]` added per event.

    The user's hook groups for an event are kept, in order, and JEV's are appended after them.
    Other keys of `user` are kept. Neither input is modified.
    """
    if user is None:
        user = {}
    if not isinstance(user, dict):
        raise ValueError("config must be a JSON object")
    user_hooks = user.get("hooks")
    if user_hooks is None:
        user_hooks = {}
    if not isinstance(user_hooks, dict):
        raise ValueError('config "hooks" must be an object of event -> list of hook groups')
    merged = copy.deepcopy(user)
    out = {}  # type: Dict[str, list]
    for event, groups in user_hooks.items():
        if not isinstance(groups, list):
            raise ValueError('config "hooks.%s" must be a list of hook groups' % event)
        out[event] = copy.deepcopy(groups)
    for event, groups in hooks["hooks"].items():
        out.setdefault(event, []).extend(copy.deepcopy(groups))
    merged["hooks"] = out
    return merged


# Names excluded as any path component (directory or file, at any depth), and file-name patterns
# excluded anywhere.
_EXCLUDED_DIRS = frozenset(("node_modules", "test", "fixtures", "docs"))


def _skip_dir(name: str) -> bool:
    return name in _EXCLUDED_DIRS


def _skip_file(name: str) -> bool:
    return name.startswith(".env") or name.endswith(".bak") or ".before-" in name


def upload_manifest(repo_root: str) -> List[Tuple[str, str]]:
    """(local_path, remote_path) pairs to copy into the container for the jev-on arm."""
    router = os.path.join(repo_root, "jev-harness-router")
    pairs = []  # type: List[Tuple[str, str]]
    for name in _ROUTER_FILES:
        pairs.append((os.path.join(router, name), posixpath.join(REMOTE_ROUTER_DIR, name)))
    for tree in _ROUTER_TREES:
        base = os.path.join(router, tree)
        for current, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if not _skip_dir(d))
            for name in sorted(files):
                local = os.path.join(current, name)
                rel = os.path.relpath(local, router).replace(os.sep, "/")
                # Pruning `dirs` already skips excluded directories below `base`; checking every
                # component of the relative path, the file name included (a file named `test` is
                # excluded too), keeps the rule independent of the walk.
                if _skip_file(name) or any(_skip_dir(part) for part in rel.split("/")):
                    continue
                pairs.append((local, posixpath.join(REMOTE_ROUTER_DIR, rel)))
    for name in AGENT_NAMES:
        pairs.append(
            (
                os.path.join(router, ".claude", "agents", name + ".md"),
                posixpath.join(REMOTE_CONFIG_DIR, "agents", name + ".md"),
            )
        )
    pairs.append(
        (
            os.path.join(router, "rules", "superpowers.md"),
            posixpath.join(REMOTE_CONFIG_DIR, "rules", "superpowers.md"),
        )
    )
    return pairs


def remote_dirs(manifest: List[Tuple[str, str]]) -> List[str]:
    """Directories to create (mkdir -p) before uploading `manifest` file by file."""
    return sorted({posixpath.dirname(remote) for _, remote in manifest})


def _default_package_json() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "..", "..", "jev-harness-router", "package.json")


# Fails (exit 1) unless the `node` first on PATH has major version >= 22. A missing node prints
# nothing, so the comparison sees 0.
_NODE_RECHECK = (
    'major="$(node -p \'process.versions.node.split(".")[0]\' 2>/dev/null || echo 0)"; '
    'if ! [ "${major:-0}" -ge 22 ] 2>/dev/null; then '
    'echo "node on PATH ($(command -v node || echo none)) is not >= 22 after the Node install step" >&2; exit 1; fi'
)


def apt_mirror_command(mirror: Optional[str], apt_dir: str = "/etc/apt",
                       check: str = "apt-get update -qq --error-on=any") -> Optional[str]:
    """Shell command that points Debian apt sources at `mirror`, or None when no mirror is given.

    Claude Code setup apt-installs Node (hundreds of packages) in images that lack it; with several
    trials at once, fetches from deb.debian.org (Fastly) fail with "Unable to connect" (2026-12-20).
    Rewrites only the main archive (deb.debian.org/debian) in sources.list and deb822 .sources files:
    mirror.kakao.com served a bad debian-security InRelease on 2026-12-20, and security holds few of
    the packages. Then runs `check`; if it fails, the original sources come back.
    """
    if not mirror:
        return None
    d = shlex.quote(apt_dir.rstrip("/"))
    files = "%s/sources.list %s/sources.list.d/*.sources %s/sources.list.d/*.list" % (d, d, d)
    expr = "s#https\\?://deb\\.debian\\.org/debian\\($\\|[ /]\\)#%s/debian\\1#g" % mirror.rstrip("/")
    return (
        'for f in %s; do [ -f "$f" ] && cp "$f" "$f.jev-orig" && sed -i %s "$f"; done; '
        'if ! %s; then for f in %s; do [ -f "$f.jev-orig" ] && cp "$f.jev-orig" "$f"; done; fi; true'
        % (files, shlex.quote(expr), check, files)
    )


def setup_commands(router_dir: str, package_json: Optional[str] = None) -> List[str]:
    """Shell commands, run as root in the container after the manifest is uploaded.

    Node >= 22 (package.json engines) is installed from NodeSource when missing; this assumes a
    Debian/Ubuntu image with apt-get, running as root, and network access.

    The `node` first on PATH must be >= 22 right after the install step, before `npm ci` runs on
    it, and again after `npm ci`; then tsx must exist. Any failure fails the setup. The check
    matters because installing NodeSource nodejs into /usr/bin does not help when an older node
    comes earlier on PATH.
    """
    with open(package_json or _default_package_json(), encoding="utf-8") as stream:
        pkg = json.load(stream)
    if "tsx" not in pkg.get("dependencies", {}) and "tsx" not in pkg.get("devDependencies", {}):
        raise ValueError("tsx is not in package.json dependencies or devDependencies; the hooks need it")
    # Always with dev dependencies, wherever tsx is listed: every hook runs through
    # ./node_modules/.bin/tsx, and plain `npm ci` omits dev dependencies when NODE_ENV=production.
    # Omitting them could only save install time, while omitting wrongly breaks the whole arm.
    npm_ci = "npm ci --include=dev --no-audit --no-fund"

    rule = posixpath.join(REMOTE_CONFIG_DIR, "rules", "superpowers.md")
    codex_task = shlex.quote(posixpath.join(router_dir, "bin", "codex-task.sh"))
    quoted = shlex.quote(router_dir)
    return [
        (
            'if ! [ "$(node -p \'process.versions.node.split(".")[0]\' 2>/dev/null || echo 0)" -ge 22 ]; then '
            "export DEBIAN_FRONTEND=noninteractive && apt-get update && "
            "apt-get install -y ca-certificates curl gnupg && "
            "curl -fsSL https://deb.nodesource.com/setup_22.x | bash - && "
            "apt-get install -y nodejs; fi"
        ),
        _NODE_RECHECK,
        "node --version && npm --version",
        "cd %s && %s" % (quoted, npm_ci),
        _NODE_RECHECK,
        "test -x %s/node_modules/.bin/tsx" % quoted,
        # install.sh renders {{CODEX_TASK}} in the rule with the router's codex-task.sh path.
        'sed -i "s|{{CODEX_TASK}}|%s|g" %s' % (codex_task, shlex.quote(rule)),
        # Hooks run as the (non-root) agent user.
        "chmod -R a+rX %s %s" % (quoted, shlex.quote(REMOTE_CONFIG_DIR)),
    ]
