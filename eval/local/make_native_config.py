"""Build a Claude config dir for the stock-native arm: the user's tools, plugins, skills, MCP
config and permissions are shared by symlink; JEV hooks, env, rules, agents and skill are left out.
Never reads .credentials.json (symlink only). Also writes DEST/.claude.json holding only the user-scope
`mcpServers` of --claude-json (default: ~/.claude.json), minus any server whose name or command mentions
jev; only server names are printed. Python 3.9, stdlib only."""
import argparse
import json
import os
import sys

JEV_SKILLS = {"creative-web-development"}
# (subdir, predicate for entries to skip)
SKIPS = {"skills": lambda n: n in JEV_SKILLS, "agents": lambda n: n.startswith("jev-"),
         "rules": lambda n: n == "superpowers.md"}
ALWAYS = [".credentials.json", "plugins", ".mcp.json"]


def filter_settings(data):
    hooks = {}
    for event, groups in (data.get("hooks") or {}).items():
        kept = []
        for g in groups:
            hs = [h for h in g.get("hooks", []) if "jev-harness-router" not in str(h.get("command", ""))]
            if hs:
                kept.append(dict(g, hooks=hs))
        if kept:
            hooks[event] = kept
    out = dict(data)
    if "hooks" in data:
        out["hooks"] = hooks
        if not hooks:
            del out["hooks"]
    if "env" in data:
        out["env"] = {k: v for k, v in data["env"].items() if not k.startswith("JEV_")}
    return out


def clear(dest):
    """Remove only symlinks and regular files below dest; never follow links."""
    for root, dirs, files in os.walk(dest, topdown=False):
        for n in files + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            os.unlink(os.path.join(root, n))
        for d in dirs:
            p = os.path.join(root, d)
            if os.path.lexists(p):
                os.rmdir(p)  # fails on anything we did not create (non-empty)


def mcp_servers(path):
    """User-scope MCP servers of a .claude.json, without JEV-specific ones; {} if the file is absent."""
    if not path or not os.path.isfile(path):
        return {}
    with open(path) as f:
        servers = json.load(f).get("mcpServers") or {}
    return {k: v for k, v in servers.items() if "jev" not in (k + json.dumps(v.get("command", ""))).lower()}


def build(src, dest, force=False, claude_json=None):
    src = os.path.abspath(os.path.expanduser(src))
    if os.path.lexists(dest) and os.listdir(dest):
        if not force:
            raise SystemExit("refusing: %s exists and is not empty (use --force)" % dest)
        clear(dest)
    os.makedirs(dest, exist_ok=True)
    linked, copied, skipped = [], [], []

    def link(rel):
        s = os.path.join(src, rel)
        if os.path.lexists(s):
            os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
            os.symlink(s, os.path.join(dest, rel))
            linked.append(rel)

    for rel in ALWAYS:
        link(rel)
    for sub, skip in SKIPS.items():
        d = os.path.join(src, sub)
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if n.startswith(".") or skip(n):
                skipped.append(sub + "/" + n)
            else:
                link(sub + "/" + n)
    for n in ("settings.json", "settings.local.json"):
        p = os.path.join(src, n)
        if os.path.isfile(p):
            with open(p) as f:
                data = filter_settings(json.load(f))
            with open(os.path.join(dest, n), "w") as f:
                json.dump(data, f, indent=2)
            copied.append(n)
    servers = mcp_servers(os.path.expanduser(claude_json) if claude_json else None)
    if servers:
        with open(os.path.join(dest, ".claude.json"), "w") as f:
            json.dump({"mcpServers": servers}, f, indent=2)
        copied.append(".claude.json mcpServers[%s]" % ", ".join(servers))
    skipped += ["CLAUDE.md", "jev-router/"]
    return linked, copied, skipped


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dest")
    p.add_argument("--src", default="~/.claude")
    p.add_argument("--claude-json", default="~/.claude.json", help="source of user-scope mcpServers")
    p.add_argument("--force", action="store_true")
    a = p.parse_args(argv)
    linked, copied, skipped = build(a.src, a.dest, a.force, a.claude_json)
    print("linked (%d): %s" % (len(linked), ", ".join(linked)))
    print("copied filtered (%d): %s" % (len(copied), ", ".join(copied)))
    print("skipped (%d): %s" % (len(skipped), ", ".join(skipped)))


if __name__ == "__main__":
    main()
