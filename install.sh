#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$BASE_DIR/jev-harness-router"
ACTION="${1:-install}"
# Set below from the plugin step only; never taken from the caller's environment.
unset JEV_SUPERPOWERS_STATUS

if [[ ! -f "$ROOT/package.json" ]]; then
    echo "jev-harness-router not found: $ROOT"
    exit 1
fi

cd "$ROOT"

# The embedded Python. Its optional second argument "preflight" runs only the checks that
# precede any change, so a conflict is reported before anything is installed.
jev_python() {
python3 - "$ROOT" "$ACTION" "$@" <<'PY'
import json
import os
import re
import sys
import errno
import shlex
import shutil
import hashlib
import subprocess
import tempfile
from pathlib import Path
from datetime import datetime
from stat import S_ISREG

root = Path(sys.argv[1])
action = sys.argv[2]
preflight = sys.argv[3:] == ["preflight"]

home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
settings_path = home / "settings.json"
agents_dir = home / "agents"

state_dir = home / "jev-router"
manifest_path = state_dir / "install.json"

local_settings = root / ".claude/settings.local.json"

workflows_src = root / "workflows"
workflows_dir = home / "workflows"

rule_source = root / "rules/superpowers.md"
rule_path = home / "rules/superpowers.md"

skill_name = "creative-web-development"
skill_source = root.parent / "skills" / skill_name
skill_dir = home / "skills" / skill_name
# Build output and dependencies of the skill's runnable kit are never copied or touched.
skill_skip = {"node_modules", "dist", "shots"}

agents = [
    "jev-explorer",
    "jev-builder",
    "jev-architect",
    "jev-researcher",
    "jev-reviewer",
]

# Earlier names; an unchanged definition under one of them is removed on upgrade.
renamed_agents = {
    "jev-haiku": "jev-explorer",
    "jev-sonnet": "jev-builder",
    "jev-opus": "jev-architect",
}

# Recognize unchanged stock definitions from installs that did not record their hashes.
legacy_agents = {
    "jev-haiku": {
        "6f7dc8e1da517d22affe83daa3648a46900969c9ff9544701c0223138a235618",
        "eb9b4c91bc2b0a9cd5c2b9ab3d803a83a4068674848af55f4674810671873af8",
        "7df573587674f4433d6af9aba8c160f5038bba69dc1ebb93c9c88e72dc3f1498",
        "ede3fc71b88932e67c2d554f1de459514118655522d35b81ca1357e61a58a94d",
    },
    "jev-opus": {
        "98e93b812eb1bf721a75bb1a9b87f26641ee0644d59e0b91bc626ee46fbdf5ca",
        "319f0c1572a29bc26739fcd1918dd26dfe934f3e007c28871f5bf0bdaf1ceffd",
        "35347071fa1f8566d4d8ff49faece56451ad68c09278e37e44eab11010c1bbd2",
        "e2bcab6b5990cbc3bb38acf33d3317c01cf0263eff81eac2b8a3ab958bb325de",
    },
    "jev-sonnet": {
        "2148a514d6bd66dd41dab52c343acafe9a9bfcb2764fc224d48791550f1a421c",
        "89cdea2ea3491250d7ff0874d1c9c9e7eaab24b2ec341bf0b7def292dc9f607a",
        "5f4c74149031618d6650f15f14e371f47eb20471b511237b67d61067e5f2f9ea",
    },
}

scripts = [
    ("UserPromptSubmit", None, "claude-hook.ts"),
    ("PreToolUse", "Agent|Task", "claude-fork.ts"),
    ("PostToolUse", "Agent|Task|Workflow", "claude-result.ts"),
    ("PostToolUseFailure", "Agent|Task", "claude-result.ts"),
    ("PostToolUse", "SubagentHandback", "claude-handoff.ts"),
    ("SubagentStop", None, "claude-handoff.ts"),
    ("SubagentStart", None, "claude-handoff.ts"),
    ("PostToolUse", None, "board-post-tool.mjs"),
    ("PreToolUse", "SendMessage", "board-send-policy.mjs"),
    ("PreToolUse", "Edit|Write|NotebookEdit", "claude-checkpoint.ts"),
    ("PostToolUse", "Skill", "claude-result.ts"),
    ("PreToolUse", "Bash", "test-guard.mjs"),
    ("PostToolUse", "Bash|Edit|Write|NotebookEdit", "test-guard.mjs"),
]

# Per-script hook timeout in seconds; the first-edit checkpoint and the test guard must answer fast. Default 12.
timeouts = {"claude-checkpoint.ts": 5, "test-guard.mjs": 5}

# The rule is read, written and removed only through a descriptor of its directory that was
# opened without following a symlink, so a symlink swapped in after the checks is not followed
# either. The config directory itself may be a symlink.
def open_rules_dir(create, conflict):
    """The rules directory as a descriptor, or None when it does not exist."""
    if create:
        home.mkdir(parents=True, exist_ok=True)
    try:
        home_fd = os.open(str(home), os.O_RDONLY | os.O_DIRECTORY)
    except FileNotFoundError:
        return None
    try:
        if create:
            try:
                os.mkdir(rule_path.parent.name, 0o777, dir_fd=home_fd)
            except FileExistsError:
                pass
        try:
            return os.open(rule_path.parent.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=home_fd)
        except FileNotFoundError:
            return None
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.ENOTDIR):
                raise SystemExit(f"Rule conflict: {rule_path.parent} is a symlink or not a directory. {conflict}")
            raise
    finally:
        os.close(home_fd)

def read_rule(rules_fd):
    """("missing" | "symlink" | "other" | "file", contents, stat) of the rule in `rules_fd`."""
    if rules_fd is None:
        return "missing", None, None
    try:
        fd = os.open(rule_path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=rules_fd)
    except FileNotFoundError:
        return "missing", None, None
    except OSError as error:
        if error.errno == errno.ELOOP:
            return "symlink", None, None
        return "other", None, None
    with os.fdopen(fd, "rb") as stream:
        stat = os.fstat(stream.fileno())
        if not S_ISREG(stat.st_mode):
            return "other", None, stat
        return "file", stream.read(), stat

def sha(data):
    return hashlib.sha256(data).hexdigest()

def load_json(path):
    if not path.exists():
        return {}
    return json.loads(path.read_text())

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def workflow_digest(path):
    # The installed copy carries a per-machine skill/MCP snapshot; compare it without that block.
    text = re.sub(rb"(// <jev-catalog:begin>\n).*?(\n// <jev-catalog:end>)", rb"\1const JEV_CATALOG = {}\2", path.read_bytes(), flags=re.S)
    return hashlib.sha256(text).hexdigest()

def install_workflow(src, dst):
    builder = root / "bin/build-workflow.ts"
    tsx = root / "node_modules/.bin/tsx"
    if builder.is_file() and tsx.is_file():
        done = subprocess.run([str(tsx), str(builder), "--out", str(dst), "--catalog", str(home)], cwd=root, capture_output=True)
        if done.returncode == 0:
            return
        print(f"warning: workflow build failed for {src.stem}, installed a plain copy")
    shutil.copy2(src, dst)

def render_rule():
    codex_task = shlex.quote(str(root / "bin/codex-task.sh"))
    return rule_source.read_bytes().replace(b"{{CODEX_TASK}}", codex_task.encode())

def tree(base):
    files = {}
    for directory, dirs, names in os.walk(base):
        dirs[:] = [d for d in dirs if d not in skill_skip]
        for name in names:
            path = Path(directory, name)
            if not path.is_symlink():
                files[path.relative_to(base).as_posix()] = path
    return files

def in_skill(path):
    """The path and its parents up to and including the skill directory."""
    return [path, *path.parents][:len(path.relative_to(skill_dir).parts) + 1]

def unchanged(path, original_hash):
    return (not any(p.is_symlink() for p in in_skill(path))
            and path.is_file() and digest(path) == original_hash)

def prune(path):
    for directory in in_skill(path):
        try:
            directory.rmdir()
        except OSError:
            break

def remove_renamed(owned):
    for old, new in renamed_agents.items():
        path = agents_dir / f"{old}.md"
        if not path.is_symlink() and not path.exists():
            owned.pop(old, None)
        elif (not path.is_symlink() and path.is_file()
                and digest(path) in legacy_agents[old] | {owned.get(old)}):
            path.unlink()
            owned.pop(old, None)
            print(f"Removed agent: {old} (renamed to {new})")
        else:
            print(f"Preserved modified agent: {old} (renamed to {new})")

def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    )
    temp.chmod(0o600)
    temp.replace(path)

def backup(path):
    if not path.exists():
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")

    destination = path.with_name(
        f"{path.name}.jev-backup-{stamp}"
    )

    shutil.copy2(path, destination)

settings = {} if action == "sync-agents" else load_json(settings_path)
manifest = load_json(manifest_path)
owned = manifest.get("agents", {})
original_owned = dict(owned)
owned_rule = manifest.get("rule")
owned_skill = {
    name: value for name, value in manifest.get("skill", {}).items()
    if not Path(name).is_absolute() and ".." not in Path(name).parts
}

managed_roots = {str(root)}

if manifest.get("repository"):
    managed_roots.add(manifest["repository"])

def is_managed(hook):
    command = hook.get("command", "")

    return any(
        directory in command
        for directory in managed_roots
    ) and any(
        f"bin/{script}" in command
        for _, _, script in scripts
    )

def remove_managed(settings):
    hooks = settings.get("hooks", {})

    for event in list(hooks):
        groups = []

        for group in hooks[event]:
            remaining = [
                h for h in group.get("hooks", [])
                if not is_managed(h)
            ]

            if remaining:
                groups.append({
                    **group,
                    "hooks": remaining
                })

        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)

    return settings

# Settings the integration needs besides its hooks, as (label, path, value); a list value names one entry of
# a list. Install adds what is absent and never changes a value the user set; the manifest records what it
# added, and uninstall takes back only that.
default_settings = [
    ("env.JEV_CODEX_DISABLED", ("env", "JEV_CODEX_DISABLED"), "1"),   # Codex QA off; "0" turns it on
    ("permissions.allow Workflow", ("permissions", "allow"), ["Workflow"]),   # jev-fanout runs without asking
    ("enableWorkflows", ("enableWorkflows",), True),
]
added_settings = set(manifest.get("settings", []))

def setting_state(settings, keys, value):
    """missing, ok or customized"""
    for key in keys:
        if not isinstance(settings, dict):
            return "customized"
        if key not in settings:
            return "missing"
        settings = settings[key]
    if isinstance(value, list):
        return "customized" if not isinstance(settings, list) else "ok" if value[0] in settings else "missing"
    return "ok" if settings == value else "customized"

def add_defaults(settings):
    for label, keys, value in default_settings:
        if setting_state(settings, keys, value) != "missing":
            continue
        parent = settings
        for key in keys[:-1]:
            parent = parent.setdefault(key, {})
        if isinstance(value, list):
            parent.setdefault(keys[-1], []).extend(value)
        else:
            parent[keys[-1]] = value
        added_settings.add(label)
        print(f"Added setting: {label}")

def remove_defaults(settings):
    for label, keys, value in default_settings:
        if label not in added_settings or setting_state(settings, keys, value) != "ok":
            continue
        parents = [settings]
        for key in keys[:-1]:
            parents.append(parents[-1][key])
        if isinstance(value, list):
            parents[-1][keys[-1]].remove(value[0])
        else:
            del parents[-1][keys[-1]]
        for parent, key in zip(reversed(parents), reversed(keys)):   # no empty blocks left behind
            if parent.get(key) in ({}, []):
                del parent[key]
        print(f"Removed setting: {label}")

if action == "status":
    print("\n=== JEV Installation Status ===")
    print("Repository:", root)
    print("Provider: Inference.sh")
    print("Model: autotrust/jev-27b-vl")
    print(f"Codex CLI: {'OK' if shutil.which('codex') else 'MISSING (optional)'}")
    print()

    for event, matcher, script in scripts:
        installed = any(
            is_managed(h)
            and script in h.get("command", "")
            for group in settings.get("hooks", {}).get(event, [])
            if group.get("matcher") == matcher
            for h in group.get("hooks", [])
        )

        print(f"{event}{f' ({matcher})' if matcher else ''}: {'OK' if installed else 'MISSING'}")

    for label, keys, value in default_settings:
        print(f"setting {label}: {setting_state(settings, keys, value).upper()}")

    for name in agents:
        source = root / ".claude/agents" / f"{name}.md"
        installed = agents_dir / f"{name}.md"
        status = "MISSING" if not installed.is_file() else "OK" if digest(installed) == digest(source) else "OUTDATED OR CUSTOMIZED"
        print(f"{name}: {status}")

    for src in sorted(workflows_src.glob("*.js")):
        dst = workflows_dir / src.name
        status = "MISSING" if not dst.is_file() else "OK" if workflow_digest(dst) == workflow_digest(src) else "OUTDATED OR CUSTOMIZED"
        print(f"workflow {src.stem}: {status}")

    status = "MISSING" if not rule_path.is_file() else "OK" if rule_path.read_bytes() == render_rule() else "OUTDATED OR CUSTOMIZED"
    print(f"superpowers rule: {status}")

    files = tree(skill_source)
    current = all(unchanged(skill_dir / name, digest(src)) for name, src in files.items())
    stale = any((skill_dir / name).is_file() for name in owned_skill if name not in files)
    status = "MISSING" if not (skill_dir / "SKILL.md").is_file() else "OK" if current and not stale else "OUTDATED OR CUSTOMIZED"
    print(f"{skill_name} skill: {status}")

    sys.exit(0)

if action == "uninstall":
    # Deleting through a symlink could remove a file outside the config directory.
    rules_fd = open_rules_dir(False, "No changes made.") if owned_rule else None
    rule_kind, rule_found, rule_stat = read_rule(rules_fd)
    if rule_kind == "symlink":
        raise SystemExit(f"Rule conflict: {rule_path} is a symlink. No changes made.")

    if settings_path.exists():
        backup(settings_path)
        settings = remove_managed(settings)
        remove_defaults(settings)
        save_json(settings_path, settings)

    for name, original_hash in owned.items():
        if name not in agents:
            continue

        path = agents_dir / f"{name}.md"

        if path.exists():
            if digest(path) == original_hash:
                path.unlink()
                print(f"Removed agent: {name}")
            else:
                print(f"Preserved modified agent: {name}")

    remove_renamed(owned)

    # Definitions the gate generated from jev-builder, one per MCP server (connectServers in src/claude-agent-tools.ts).
    for path in agents_dir.glob("jev-builder-mcp__*.md"):
        if path.is_file() and not path.is_symlink() and b"# generated by jev-fanout from jev-builder;" in path.read_bytes():
            path.unlink()
            print(f"Removed agent: {path.stem}")

    if rule_kind == "file":
        current = os.stat(rule_path.name, dir_fd=rules_fd, follow_symlinks=False)
        # Removed only if it is still the file whose contents were checked.
        if sha(rule_found) == owned_rule and (current.st_dev, current.st_ino) == (rule_stat.st_dev, rule_stat.st_ino):
            os.unlink(rule_path.name, dir_fd=rules_fd)
            print("Removed rule: superpowers")
        else:
            print("Preserved modified rule: superpowers")

    for src in sorted(workflows_src.glob("*.js")):
        dst = workflows_dir / src.name
        if dst.is_file() and workflow_digest(dst) == workflow_digest(src):
            dst.unlink()
            print(f"Removed workflow: {src.stem}")
        elif dst.exists():
            print(f"Preserved modified workflow: {src.stem}")

    removed = False
    for name, original_hash in owned_skill.items():
        path = skill_dir / name
        if unchanged(path, original_hash):
            path.unlink()
            prune(path.parent)
            removed = True
        elif path.is_symlink() or path.exists():
            print(f"Preserved modified skill file: {path}")
    if removed:
        print(f"Removed skill: {skill_name}")

    # Saved subagent reports are session data, not telemetry.
    shutil.rmtree(state_dir / "handoffs", ignore_errors=True)

    if manifest_path.exists():
        manifest_path.unlink()

    print("\nJEV global integration removed.")
    print("Repository, API keys and telemetry preserved.")
    sys.exit(0)

# Validate all source files before changing global settings.

if action != "sync-agents":
    for _, _, script in scripts:
        if not (root / "bin" / script).is_file():
            raise SystemExit(f"Missing hook: {script}")
else:
    # Agents that may send messages are safe only behind the policy hook; refuse before copying anything.
    # The hook counts only if its script exists in the checkout its command changes into (no stale registration).
    # shortcut: checks the command's shape and script file, not that it runs it; a hand-edited settings file can defeat it.
    def runs_send_policy(hook):
        try:
            words = shlex.split(hook.get("command", ""))
        except ValueError:
            return False
        # Install writes `if [ JEV_DISABLED ... ]; then exit 0; fi; cd <checkout> && ...`; older commands start at `cd`.
        checkout = words[words.index("cd") + 1:][:1] if "cd" in words else []
        return (is_managed(hook) and bool(checkout)
                and "bin/board-send-policy.mjs" in words
                and (Path(checkout[0]) / "bin/board-send-policy.mjs").is_file())

    send_guarded = any(
        runs_send_policy(h)
        for group in load_json(settings_path).get("hooks", {}).get("PreToolUse", [])
        if group.get("matcher") == "SendMessage"
        for h in group.get("hooks", [])
    )
    sends = any(
        re.search(r"^tools:.*\bSendMessage\b", (root / ".claude/agents" / f"{name}.md").read_text(), re.M)
        for name in agents if (root / ".claude/agents" / f"{name}.md").is_file()
    )
    if sends and not send_guarded:
        raise SystemExit("The agents can use SendMessage but the SendMessage policy hook is not installed in "
                         f"{settings_path}. Run the full install (./install.sh install) first. No changes made.")

for name in agents:
    src = root / ".claude/agents" / f"{name}.md"
    dst = agents_dir / f"{name}.md"

    if not src.is_file():
        raise SystemExit(f"Missing agent: {src}")

    if dst.exists() and digest(src) != digest(dst):
        existing_hash = digest(dst)
        if existing_hash in legacy_agents.get(name, ()):
            owned[name] = existing_hash
        elif owned.get(name) != existing_hash:
            raise SystemExit(
                f"Agent conflict: {dst}. No changes made."
            )

if not rule_source.is_file():
    raise SystemExit(f"Missing rule: {rule_source}")

rule = render_rule()

# A symlink, at the rule or at its directory, is never written through or adopted: it could
# point outside the config directory, and an adopted rule is deleted on uninstall.
rules_fd = open_rules_dir(False, "No changes made.")
rule_kind, rule_found, rule_stat = read_rule(rules_fd)
rule_current = rule_kind == "file" and rule_found == rule

if not rule_current and rule_kind != "missing" and (rule_kind != "file" or sha(rule_found) != owned_rule):
    raise SystemExit(f"Rule conflict: {rule_path}. No changes made.")

if not (skill_source / "SKILL.md").is_file():
    raise SystemExit(f"Missing skill: {skill_source}")

def skill_conflict(path):
    raise SystemExit(f"Skill conflict: {path}. No changes made.")

skill_files = tree(skill_source)
stale_files = {
    skill_dir / name: value
    for name, value in owned_skill.items() if name not in skill_files
}
removable = {path for path, value in stale_files.items() if unchanged(path, value)}

if skill_dir.is_symlink() or skill_dir.exists() and not skill_dir.is_dir():
    skill_conflict(skill_dir)
# A directory we never installed may only hold files identical to the source.
if not owned_skill:
    for name, path in tree(skill_dir).items():
        if name not in skill_files:
            skill_conflict(path)
for path in stale_files:
    if (path.is_symlink() or path.is_file()) and path not in removable:
        skill_conflict(path)
for name, src in skill_files.items():
    dst = skill_dir / name
    for path in in_skill(dst):
        if path.is_symlink() or path != dst and path.is_file() and path not in removable:
            skill_conflict(path)
    if dst.is_dir():
        if any(path not in removable for path in tree(dst).values()):
            skill_conflict(dst)
    elif dst.is_file() and digest(dst) not in (digest(src), owned_skill.get(name)):
        skill_conflict(dst)

if preflight:
    if rules_fd is not None:
        os.close(rules_fd)
    sys.exit(0)

local = {} if action == "sync-agents" else load_json(local_settings)
try:
    agents_dir.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if action != "sync-agents":
        state_dir.chmod(0o700)
    for name in agents:
        src = root / ".claude/agents" / f"{name}.md"
        dst = agents_dir / f"{name}.md"
        if dst.exists() and digest(src) == digest(dst):
            print(f"Current agent: {name}")
            continue
        with tempfile.NamedTemporaryFile(dir=agents_dir, prefix=f".{name}-", delete=False) as stream:
            temporary = Path(stream.name)
        try:
            shutil.copy2(src, temporary)
            temporary.replace(dst)
        finally:
            if temporary.exists():
                temporary.unlink()
        owned[name] = digest(dst)
        print(f"Installed agent: {name}")
    remove_renamed(owned)

    if rule_current:
        # As for a written rule: the directory read through may no longer be the one at the
        # intended path, so the file there must still be the one whose contents were checked.
        try:
            placed = os.lstat(str(rule_path))
        except OSError:
            placed = None
        if placed is None or (placed.st_dev, placed.st_ino) != (rule_stat.st_dev, rule_stat.st_ino):
            raise SystemExit(
                f"Rule conflict: {rule_path} is not the rule just checked; its directory changed during the install. "
                "Agent definitions may have been updated; the rule was not recorded."
            )
        print("Current rule: superpowers")
    else:
        if rules_fd is None:
            rules_fd = open_rules_dir(True, "Agent definitions may have been updated; the rule was not.")
        # Written beside the rule and renamed over it: a rename replaces a symlink, never follows it.
        temporary = f".{rule_path.name}-{os.urandom(8).hex()}"
        stream_fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666, dir_fd=rules_fd)
        try:
            with os.fdopen(stream_fd, "wb") as stream:
                stream.write(rule)
                written = os.fstat(stream.fileno())
            os.rename(temporary, rule_path.name, src_dir_fd=rules_fd, dst_dir_fd=rules_fd)
        except BaseException:
            try:
                os.unlink(temporary, dir_fd=rules_fd)
            except FileNotFoundError:
                pass
            raise
        # The directory written through may no longer be the one at the intended path.
        try:
            placed = os.lstat(str(rule_path))
        except OSError:
            placed = None
        if placed is None or (placed.st_dev, placed.st_ino) != (written.st_dev, written.st_ino):
            raise SystemExit(
                f"Rule conflict: {rule_path} is not the rule just written; its directory changed during the install. "
                "Agent definitions may have been updated; the rule was not recorded."
            )
        print("Installed rule: superpowers")
    # An identical file is adopted, so that later updates can replace it.
    rule_changed = owned_rule != sha(rule)
    owned_rule = sha(rule)

    skill_updated = bool(removable)
    for path in removable:
        path.unlink()
        prune(path.parent)
    for name, src in skill_files.items():
        dst = skill_dir / name
        if dst.is_file() and digest(src) == digest(dst):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dst.parent, prefix=".jev-", delete=False) as stream:
            temporary = Path(stream.name)
        try:
            shutil.copy2(src, temporary)
            temporary.replace(dst)
        finally:
            if temporary.exists():
                temporary.unlink()
        skill_updated = True
    print(f"{'Installed' if skill_updated else 'Current'} skill: {skill_name}")
    for src in sorted(workflows_src.glob("*.js")):
        dst = workflows_dir / src.name
        if dst.is_file() and workflow_digest(dst) == workflow_digest(src):
            continue
        workflows_dir.mkdir(parents=True, exist_ok=True)
        backup(dst)
        install_workflow(src, dst)
        print(f"Installed workflow: {src.stem}")

    original_skill = owned_skill
    owned_skill = {name: digest(skill_dir / name) for name in skill_files}

    if action == "sync-agents" and (owned != original_owned or rule_changed or owned_skill != original_skill):
        manifest.setdefault("repository", str(root))
        manifest["agents"] = owned
        if owned_rule:
            manifest["rule"] = owned_rule
        manifest["skill"] = owned_skill
        save_json(manifest_path, manifest)
except OSError as error:
    raise SystemExit(f"Cannot update Claude agent definitions in {agents_dir}: {error.strerror}") from error

if action == "sync-agents":
    sys.exit(0)

# Merge global hooks.

settings = remove_managed(settings)
hooks = settings.setdefault("hooks", {})

for event, matcher, script in scripts:
    command = (
        'if [ "${JEV_DISABLED:-0}" = "1" ]; '
        'then exit 0; fi; '
        f"cd {shlex.quote(str(root))} && "
        "JEV_PROVIDER=none "
        "MOCK=0 "
        + (f"exec node bin/{script}" if script.endswith(".mjs") else f"exec ./node_modules/.bin/tsx bin/{script}")
    )

    group = {
        "hooks": [{
            "type": "command",
            "command": command,
            "timeout": timeouts.get(script, 12),
        }]
    }

    if matcher:
        group["matcher"] = matcher

    hooks.setdefault(event, []).append(group)

    print(f"Registered hook: {event}")

add_defaults(settings)

backup(settings_path)
save_json(settings_path, settings)

# Remove duplicate project-local hooks.

if local_settings.exists():
    backup(local_settings)
    save_json(local_settings, remove_managed(local))

save_json(manifest_path, {
    "repository": str(root),
    "provider": "inference",
    "agents": owned,
    **({"rule": owned_rule} if owned_rule else {}),
    "skill": owned_skill,
    "settings": sorted(added_settings),
})

print("\n=== JEV Global Installation Complete ===")
print("Settings:", settings_path)
print("Agents:", agents_dir)
print("Skill:", skill_dir)
print("Workflows:", workflows_dir)
print("Provider: Inference.sh")
print("Model: autotrust/jev-27b-vl")
if os.environ.get("JEV_SUPERPOWERS_STATUS"):
    print("Superpowers plugin:", os.environ["JEV_SUPERPOWERS_STATUS"])
print("Restart Claude Code to apply changes.")
PY
}

# The jev-gate mod (a Claude Code plugin in $ROOT/mod, served by a local marketplace). Optional: any
# failure only warns. JEV_INSTALL_MOD=0 skips it. Only the plugin and marketplace this script added
# (jev-gate@jev-local, pointing at $ROOT/mod) are ever removed.
MOD_PLUGIN="jev-gate@jev-local"
MOD_MARKET="jev-local"
MOD_CONFIG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
MOD_ROOT_FILE="$MOD_CONFIG/jev-router/repo-root"

# Prints installed, disabled or missing for the plugin.
mod_plugin_state() {
    CLAUDE_CONFIG_DIR="$MOD_CONFIG" claude plugin list --json 2>/dev/null | python3 -c '
import json, sys
for p in json.load(sys.stdin):
    if p.get("id") == sys.argv[1]:
        print("installed" if p.get("enabled") else "disabled")
        break
else:
    print("missing")
' "$MOD_PLUGIN" 2>/dev/null || echo missing
}

# Prints the directory of the marketplace named jev-local, or nothing.
mod_market_path() {
    CLAUDE_CONFIG_DIR="$MOD_CONFIG" claude plugin marketplace list --json 2>/dev/null | python3 -c '
import json, sys
print(next((m.get("path", "") for m in json.load(sys.stdin) if m.get("name") == sys.argv[1]), ""))
' "$MOD_MARKET" 2>/dev/null || true
}

mod_install() {
    [[ "${JEV_INSTALL_MOD:-1}" != "0" ]] || { echo "[JEV] Mod skipped (JEV_INSTALL_MOD=0)"; return 0; }
    [[ -f "$ROOT/mod/.claude-plugin/marketplace.json" ]] || return 0  # a checkout without the mod
    command -v claude >/dev/null || { echo "[JEV] warning: Claude CLI not found; jev-gate mod not installed"; return 0; }
    local market current=1
    market="$(mod_market_path)"
    if [[ -n "$market" && "$market" != "$ROOT/mod" ]]; then
        echo "[JEV] warning: marketplace $MOD_MARKET already points to $market; jev-gate mod not installed"
        return 0
    fi
    if [[ -z "$market" ]]; then
        CLAUDE_CONFIG_DIR="$MOD_CONFIG" claude plugin marketplace add "$ROOT/mod" --scope user >/dev/null 2>&1 \
            || { echo "[JEV] warning: could not add marketplace $MOD_MARKET; jev-gate mod not installed"; return 0; }
        echo "[JEV] Added marketplace: $MOD_MARKET"; current=0
    fi
    if [[ "$(mod_plugin_state)" == "missing" ]]; then
        CLAUDE_CONFIG_DIR="$MOD_CONFIG" claude plugin install "$MOD_PLUGIN" --scope user >/dev/null 2>&1 \
            || { echo "[JEV] warning: could not install $MOD_PLUGIN"; return 0; }
        echo "[JEV] Installed mod: $MOD_PLUGIN"; current=0
    fi
    # Read by the mod: an installed plugin may run from a copy, so it cannot find the checkout by location.
    if [[ "$(cat "$MOD_ROOT_FILE" 2>/dev/null)" != "$ROOT" ]]; then
        mkdir -p "$(dirname "$MOD_ROOT_FILE")" && printf '%s\n' "$ROOT" > "$MOD_ROOT_FILE" && chmod 644 "$MOD_ROOT_FILE" \
            || { echo "[JEV] warning: could not write $MOD_ROOT_FILE"; return 0; }
        echo "[JEV] Wrote repo-root: $MOD_ROOT_FILE"; current=0
    fi
    [[ "$current" == "0" ]] || echo "[JEV] Current mod: $MOD_PLUGIN"
}

mod_uninstall() {
    command -v claude >/dev/null || { [[ ! -f "$MOD_ROOT_FILE" ]] || echo "[JEV] warning: Claude CLI not found; jev-gate mod left in place"; return 0; }
    if [[ "$(mod_plugin_state)" != "missing" ]] && [[ "$(mod_market_path)" == "$ROOT/mod" ]]; then
        CLAUDE_CONFIG_DIR="$MOD_CONFIG" claude plugin uninstall "$MOD_PLUGIN" --scope user >/dev/null 2>&1 \
            && echo "[JEV] Removed mod: $MOD_PLUGIN" || echo "[JEV] warning: could not remove $MOD_PLUGIN"
    fi
    if [[ "$(mod_market_path)" == "$ROOT/mod" ]]; then
        CLAUDE_CONFIG_DIR="$MOD_CONFIG" claude plugin marketplace remove "$MOD_MARKET" >/dev/null 2>&1 \
            && echo "[JEV] Removed marketplace: $MOD_MARKET" || echo "[JEV] warning: could not remove marketplace $MOD_MARKET"
    fi
    if [[ -f "$MOD_ROOT_FILE" ]]; then rm -f "$MOD_ROOT_FILE" && echo "[JEV] Removed repo-root"; fi
}

mod_status() {
    local state=missing
    command -v claude >/dev/null && [[ "$(mod_market_path)" == "$ROOT/mod" ]] && state="$(mod_plugin_state)"
    case "$state" in installed) state=OK ;; disabled) state=DISABLED ;; *) state=MISSING ;; esac
    echo "jev-gate mod: $state"
    echo "jev-gate repo-root: $(cat "$MOD_ROOT_FILE" 2>/dev/null || echo MISSING)"
}

case "$ACTION" in
    install|update)
        command -v node >/dev/null || {
            echo "Node.js is required."
            exit 1
        }

        command -v npm >/dev/null || {
            echo "npm is required."
            exit 1
        }

        command -v python3 >/dev/null || {
            echo "Python 3 is required."
            exit 1
        }

        if [[ "$ACTION" == "update" || ! -d node_modules ]]; then
            npm ci
        fi

        if [[ ! -f .env ]]; then
            echo "Missing .env"
            exit 1
        fi

        env -u INFERENCE_API_KEY \
            node --env-file=.env -e '
            if (!process.env.INFERENCE_API_KEY) {
                console.error("INFERENCE_API_KEY is missing");
                process.exit(1);
            }
            '

        chmod 600 .env

        echo "[JEV] Checking TypeScript..."
        npm run typecheck

        # The suite is skipped only when exactly this content passed it before; any doubt runs it.
        passed="${XDG_CACHE_HOME:-$HOME/.cache}/jev-router/suite-passed"
        content_hash() {
            local list
            list="$(git ls-files -z --cached --others --exclude-standard 2>/dev/null | xargs -0 -r sha256sum -- 2>/dev/null)" || return 1
            [[ -n "$list" ]] && printf '%s' "$list" | sha256sum
        }
        content="$(content_hash)" || content=""
        if [[ "${JEV_FORCE_TESTS:-}" != "1" && -n "$content" && "$(cat "$passed" 2>/dev/null)" == "$content" ]]; then
            echo "[JEV] Tests skipped: this content already passed (JEV_FORCE_TESTS=1 runs them)"
        else
            rm -f "$passed"
            echo "[JEV] Running tests..."
            npm test
            if [[ -n "$content" && "$(content_hash)" == "$content" ]]; then
                { mkdir -p "${passed%/*}" && printf '%s\n' "$content" >"$passed"; } 2>/dev/null || true
            fi
        fi

        # Settings, agent and rule conflicts are found before the plugin is installed.
        jev_python preflight

        # Optional: set JEV_SUPERPOWERS=0 or JEV_PONYTAIL=0 to skip one. A failure does not stop
        # the install; the final summary reports the Superpowers outcome.
        for entry in \
            "superpowers@claude-plugins-official|anthropics/claude-plugins-official|${JEV_SUPERPOWERS:-1}" \
            "ponytail@ponytail|DietrichGebert/ponytail|${JEV_PONYTAIL:-1}"; do
            IFS='|' read -r plugin marketplace enabled <<<"$entry"
            [[ "$enabled" != "0" ]] || continue
            installed_now=0
            if ! command -v claude >/dev/null; then
                echo "[JEV] Claude CLI not found; skipped $plugin"
                plugin_status="not installed (Claude CLI not found); install $plugin from /plugin"
            elif claude plugin list --json 2>/dev/null | python3 -c '
import json, sys
sys.exit(not any(p.get("id") == sys.argv[1] and p.get("scope") == "user" for p in json.load(sys.stdin)))
' "$plugin" 2>/dev/null; then
                echo "[JEV] Already installed: $plugin"
                plugin_status="installed"
            elif claude plugin install "$plugin" --scope user ||
                { claude plugin marketplace add "$marketplace" &&
                    claude plugin install "$plugin" --scope user; }; then
                echo "[JEV] Installed: $plugin"
                plugin_status="installed"
                installed_now=1
            else
                echo "[JEV] Could not install $plugin; install it from /plugin"
                plugin_status="not installed (plugin install failed); install $plugin from /plugin"
            fi
            if [[ "$plugin" == superpowers@* ]]; then
                export JEV_SUPERPOWERS_STATUS="$plugin_status"
            fi

            # A fresh Ponytail install starts in `off` so it only runs when asked. An existing install
            # is left alone, and so is any config the user already has.
            if [[ "$plugin" == "ponytail@ponytail" && "$installed_now" == "1" ]]; then
                ponytail_config="${XDG_CONFIG_HOME:-$HOME/.config}/ponytail/config.json"
                if [[ ! -e "$ponytail_config" ]]; then
                    if mkdir -p "$(dirname "$ponytail_config")" && printf '{"defaultMode": "off"}\n' > "$ponytail_config"; then
                        echo "[JEV] Ponytail default mode set to off: $ponytail_config"
                    else
                        echo "[JEV] Could not write $ponytail_config; run /ponytail off to turn the mode off"
                    fi
                fi
            fi
        done
        ;;

    sync-agents|uninstall|status|mod)
        ;;

    stats)
        exec ./node_modules/.bin/tsx bin/claude-stats.ts
        ;;

    *)
        echo "Usage: $0 [install|update|sync-agents|uninstall|status|mod|stats]"
        exit 1
        ;;
esac

# `mod` installs only the jev-gate mod (install runs it too).
[[ "$ACTION" == "mod" ]] || jev_python

case "$ACTION" in
    install|update|mod) mod_install ;;
    uninstall) mod_uninstall ;;
    status) mod_status ;;
esac
