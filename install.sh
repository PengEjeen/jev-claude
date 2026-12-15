#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$BASE_DIR/jev-harness-router"
ACTION="${1:-install}"

if [[ ! -f "$ROOT/package.json" ]]; then
    echo "jev-harness-router not found: $ROOT"
    exit 1
fi

cd "$ROOT"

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

        echo "[JEV] Running tests..."
        npm test

        # Optional: set JEV_SUPERPOWERS=0 or JEV_PONYTAIL=0 to skip one. A failure does not stop the install.
        for entry in \
            "superpowers@claude-plugins-official|anthropics/claude-plugins-official|${JEV_SUPERPOWERS:-1}" \
            "ponytail@ponytail|DietrichGebert/ponytail|${JEV_PONYTAIL:-1}"; do
            IFS='|' read -r plugin marketplace enabled <<<"$entry"
            [[ "$enabled" != "0" ]] || continue
            installed_now=0
            if ! command -v claude >/dev/null; then
                echo "[JEV] Claude CLI not found; skipped $plugin"
            elif claude plugin list --json 2>/dev/null | python3 -c '
import json, sys
sys.exit(not any(p.get("id") == sys.argv[1] and p.get("scope") == "user" for p in json.load(sys.stdin)))
' "$plugin" 2>/dev/null; then
                echo "[JEV] Already installed: $plugin"
            elif claude plugin install "$plugin" --scope user ||
                { claude plugin marketplace add "$marketplace" &&
                    claude plugin install "$plugin" --scope user; }; then
                echo "[JEV] Installed: $plugin"
                installed_now=1
            else
                echo "[JEV] Could not install $plugin; install it from /plugin"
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

    sync-agents|uninstall|status)
        ;;

    stats)
        exec ./node_modules/.bin/tsx bin/claude-stats.ts
        ;;

    *)
        echo "Usage: $0 [install|update|sync-agents|uninstall|status|stats]"
        exit 1
        ;;
esac

python3 - "$ROOT" "$ACTION" <<'PY'
import json
import os
import sys
import shlex
import shutil
import hashlib
import tempfile
from pathlib import Path
from datetime import datetime

root = Path(sys.argv[1])
action = sys.argv[2]

home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
settings_path = home / "settings.json"
agents_dir = home / "agents"

state_dir = home / "jev-router"
manifest_path = state_dir / "install.json"

local_settings = root / ".claude/settings.local.json"

rule_source = root / "rules/superpowers.md"
rule_path = home / "rules/superpowers.md"

agents = [
    "jev-haiku",
    "jev-sonnet",
    "jev-opus",
    "jev-researcher",
    "jev-reviewer",
]

# Recognize unchanged stock definitions from installs that did not record their hashes.
legacy_agents = {
    "jev-haiku": {
        "6f7dc8e1da517d22affe83daa3648a46900969c9ff9544701c0223138a235618",
        "eb9b4c91bc2b0a9cd5c2b9ab3d803a83a4068674848af55f4674810671873af8",
    },
    "jev-opus": {
        "98e93b812eb1bf721a75bb1a9b87f26641ee0644d59e0b91bc626ee46fbdf5ca",
        "319f0c1572a29bc26739fcd1918dd26dfe934f3e007c28871f5bf0bdaf1ceffd",
    },
    "jev-sonnet": {"2148a514d6bd66dd41dab52c343acafe9a9bfcb2764fc224d48791550f1a421c", "89cdea2ea3491250d7ff0874d1c9c9e7eaab24b2ec341bf0b7def292dc9f607a"},
}

scripts = [
    ("UserPromptSubmit", None, "claude-hook.ts"),
    ("PreToolUse", "Agent|Task", "claude-fork.ts"),
    ("PostToolUse", "Agent|Task", "claude-result.ts"),
    ("PostToolUseFailure", "Agent|Task", "claude-result.ts"),
    ("PostToolUse", "SubagentHandback", "claude-handoff.ts"),
    ("SubagentStop", None, "claude-handoff.ts"),
    ("SubagentStart", "jev-.*", "claude-handoff.ts"),
]

def load_json(path):
    if not path.exists():
        return {}
    return json.loads(path.read_text())

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def render_rule():
    codex_task = shlex.quote(str(root / "bin/codex-task.sh"))
    return rule_source.read_bytes().replace(b"{{CODEX_TASK}}", codex_task.encode())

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

if action == "status":
    print("\n=== JEV Installation Status ===")
    print("Repository:", root)
    print("Provider: Inference.sh")
    print("Model: autotrust/jev-27b-vl")
    print(f"Codex CLI: {'OK' if shutil.which('codex') else 'MISSING (optional)'}")
    print()

    for event, _, script in scripts:
        installed = any(
            is_managed(h)
            and script in h.get("command", "")
            for group in settings.get("hooks", {}).get(event, [])
            for h in group.get("hooks", [])
        )

        print(f"{event}: {'OK' if installed else 'MISSING'}")

    for name in agents:
        source = root / ".claude/agents" / f"{name}.md"
        installed = agents_dir / f"{name}.md"
        status = "MISSING" if not installed.is_file() else "OK" if digest(installed) == digest(source) else "OUTDATED OR CUSTOMIZED"
        print(f"{name}: {status}")

    status = "MISSING" if not rule_path.is_file() else "OK" if rule_path.read_bytes() == render_rule() else "OUTDATED OR CUSTOMIZED"
    print(f"superpowers rule: {status}")

    sys.exit(0)

if action == "uninstall":
    if settings_path.exists():
        backup(settings_path)
        save_json(settings_path, remove_managed(settings))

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

    if owned_rule and rule_path.is_file():
        if digest(rule_path) == owned_rule:
            rule_path.unlink()
            print("Removed rule: superpowers")
        else:
            print("Preserved modified rule: superpowers")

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

rule_current = rule_path.is_file() and rule_path.read_bytes() == rule

# A symlink is never written through: it could point outside the config directory.
if not rule_current and (rule_path.is_symlink() or rule_path.exists() and digest(rule_path) != owned_rule):
    raise SystemExit(f"Rule conflict: {rule_path}. No changes made.")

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

    if rule_current:
        print("Current rule: superpowers")
    else:
        rule_path.parent.mkdir(parents=True, exist_ok=True)
        rule_path.write_bytes(rule)
        print("Installed rule: superpowers")
    # An identical file is adopted, so that later updates can replace it.
    rule_changed = owned_rule != digest(rule_path)
    owned_rule = digest(rule_path)

    if action == "sync-agents" and (owned != original_owned or rule_changed):
        manifest.setdefault("repository", str(root))
        manifest["agents"] = owned
        if owned_rule:
            manifest["rule"] = owned_rule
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
        "JEV_PROVIDER=inference "
        "MOCK=0 "
        f"exec ./node_modules/.bin/tsx bin/{script}"
    )

    group = {
        "hooks": [{
            "type": "command",
            "command": command,
            "timeout": 12,
        }]
    }

    if matcher:
        group["matcher"] = matcher

    hooks.setdefault(event, []).append(group)

    print(f"Registered hook: {event}")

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
})

print("\n=== JEV Global Installation Complete ===")
print("Settings:", settings_path)
print("Agents:", agents_dir)
print("Provider: Inference.sh")
print("Model: autotrust/jev-27b-vl")
print("Restart Claude Code to apply changes.")
PY
