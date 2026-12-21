import json
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_native_config as m  # noqa: E402

SETTINGS = {
    "model": "opus", "enabledPlugins": {"p@m": True}, "permissions": {"allow": ["Read"]},
    "env": {"JEV_X": "1", "OTHER": "2"},
    "hooks": {
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "node /x/jev-harness-router/bin/h.ts"}]}],
        "PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "jev-harness-router/a"}, {"type": "command", "command": "keep.sh"}]}],
    },
}


def touch(p, text="x"):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)


def snapshot(root):
    out = {}
    for r, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(r, f)
            out[p] = (open(p).read(), os.stat(p).st_mtime_ns)
    return out


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = os.path.join(self.tmp.name, "src")
        self.dest = os.path.join(self.tmp.name, "dest")
        touch(self.src + "/.credentials.json", "dummy")
        touch(self.src + "/plugins/p.txt")
        touch(self.src + "/.mcp.json", "{}")
        touch(self.src + "/CLAUDE.md")
        touch(self.src + "/jev-router/e.jsonl")
        for a in ("jev-builder.md", "mine.md"):
            touch(self.src + "/agents/" + a)
        for r in ("superpowers.md", "other.md"):
            touch(self.src + "/rules/" + r)
        for s in ("creative-web-development", "qa"):
            touch(self.src + "/skills/%s/SKILL.md" % s)
        touch(self.src + "/settings.json", json.dumps(SETTINGS))

    def test_build(self):
        before = snapshot(self.src)
        m.build(self.src, self.dest)
        link = lambda rel: os.path.islink(os.path.join(self.dest, rel))
        for rel in (".credentials.json", "plugins", ".mcp.json", "agents/mine.md", "rules/other.md", "skills/qa"):
            self.assertTrue(link(rel), rel)
        for rel in ("agents/jev-builder.md", "rules/superpowers.md", "skills/creative-web-development",
                    "CLAUDE.md", "jev-router"):
            self.assertFalse(os.path.lexists(os.path.join(self.dest, rel)), rel)
        s = json.load(open(self.dest + "/settings.json"))
        self.assertNotIn("jev-harness-router", json.dumps(s))
        self.assertEqual(s["env"], {"OTHER": "2"})
        self.assertEqual(s["enabledPlugins"], SETTINGS["enabledPlugins"])
        self.assertEqual(s["permissions"], SETTINGS["permissions"])
        self.assertNotIn("UserPromptSubmit", s["hooks"])
        self.assertEqual(s["hooks"]["PreToolUse"][0]["hooks"], [{"type": "command", "command": "keep.sh"}])
        self.assertEqual(before, snapshot(self.src))

    def test_claude_json_mcp_only_and_silent(self):
        cj = os.path.join(self.tmp.name, "claude.json")
        secret = "SECRET-TOKEN-123"
        touch(cj, json.dumps({
            "oauthAccount": {"email": "x"}, "projects": {"/p": {"mcpServers": {"proj": {}}}},
            "mcpServers": {"notion": {"command": "npx", "env": {"TOKEN": secret}},
                           "jev-board": {"command": "x"}, "other": {"command": "node /a/jev-harness-router/b"}}}))
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            m.main([self.dest, "--src", self.src, "--claude-json", cj])
        got = json.load(open(self.dest + "/.claude.json"))
        self.assertEqual(list(got), ["mcpServers"])
        self.assertEqual(list(got["mcpServers"]), ["notion"])
        self.assertIn("notion", out.getvalue())
        self.assertNotIn(secret, out.getvalue())

    def test_missing_claude_json_is_skipped(self):
        m.build(self.src, self.dest, claude_json=os.path.join(self.tmp.name, "none.json"))
        self.assertFalse(os.path.exists(self.dest + "/.claude.json"))

    def test_refuses_nonempty_and_force_is_idempotent(self):
        touch(self.dest + "/f")
        with self.assertRaises(SystemExit):
            m.build(self.src, self.dest)
        m.build(self.src, self.dest, force=True)
        m.build(self.src, self.dest, force=True)
        self.assertTrue(os.path.islink(self.dest + "/plugins"))
        self.assertTrue(os.path.exists(self.src + "/plugins/p.txt"))


if __name__ == "__main__":
    unittest.main()
