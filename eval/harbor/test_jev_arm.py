"""Tests for jev_arm (pure builders). Run: python3 -m unittest eval/harbor/test_jev_arm.py -v

Python 3.9, stdlib only. Nothing here touches Harbor, Docker or the network.
"""
import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import jev_arm  # noqa: E402

def _read(path):
    with open(path, encoding="utf-8") as stream:
        return stream.read()


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(data, stream)


REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROUTER = "/opt/jev-harness-router"


def install_sh_scripts():
    """Parse the `scripts = [...]` list that install.sh registers as hooks."""
    text = _read(os.path.join(REPO, "install.sh"))
    block = re.search(r"^scripts = \[\n(.*?)^\]", text, re.S | re.M)
    assert block, "scripts list not found in install.sh"
    out = []
    for line in block.group(1).splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r'\("([A-Za-z]+)", (None|"[^"]*"), "([^"]+)"\),?$', line)
        assert m, "unparsed scripts line: %r" % line
        matcher = None if m.group(2) == "None" else m.group(2).strip('"')
        out.append((m.group(1), matcher, m.group(3)))
    return out


def install_sh_command_expr(text):
    """The `command = (...)` expression of install.sh's registration loop, parsed with `ast`."""
    block = re.search(
        r"^for event, matcher, script in scripts:\n    command = \(\n(.*?)\n    \)\n", text, re.S | re.M
    )
    assert block, "hook command construction not found in install.sh"
    return ast.parse("(\n" + textwrap.dedent(block.group(1)) + "\n)", mode="eval").body


def install_sh_command(text, router_dir, script):
    """The hook command install.sh builds for `script`, with its router directory as `router_dir`.

    install.sh assembles the command as a parenthesized Python expression of adjacent string and
    f-string literals inside `for event, matcher, script in scripts:`. That expression is parsed
    with `ast` (not executed); its only two interpolations, `shlex.quote(str(root))` and `script`,
    are substituted. Anything else in the expression fails the test, so a change to the guard,
    the cd, the env prefix or the exec form cannot pass silently.
    """
    tree = install_sh_command_expr(text)
    parts = tree.values if isinstance(tree, ast.JoinedStr) else [tree]
    values = {"shlex.quote(str(root))": shlex.quote(router_dir), "script": script}
    out = []
    for part in parts:
        if isinstance(part, ast.Constant) and isinstance(part.value, str):
            out.append(part.value)
            continue
        assert isinstance(part, ast.FormattedValue), "unexpected node in install.sh command: %r" % part
        source = ast.unparse(part.value)
        assert part.conversion == -1 and part.format_spec is None, "unexpected format in %r" % source
        assert source in values, "unexpected interpolation in install.sh command: %r" % source
        out.append(values[source])
    return "".join(out)


def install_sh_python(text):
    """The Python program install.sh runs (its `<<'PY'` heredoc), as source text. Not executed."""
    block = re.search(r"<<'PY'\n(.*?)\nPY\n", text, re.S)
    assert block, "embedded Python (<<'PY' ... PY) not found in install.sh"
    return block.group(1)


def _is_name(node, name):
    return isinstance(node, ast.Name) and node.id == name


def _bound_names(node):
    """Names a statement or expression stores into, anywhere inside it."""
    return [n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))]


def _sorted_dicts(node):
    """Copy of `node` with the pairs of every all-literal-key dict sorted by key (order-insensitive dump)."""
    node = ast.parse(ast.unparse(node)).body[0] if isinstance(node, ast.stmt) else ast.parse(
        ast.unparse(node), mode="eval").body
    for sub in ast.walk(node):
        if isinstance(sub, ast.Dict) and all(isinstance(k, ast.Constant) for k in sub.keys):
            pairs = sorted(zip(sub.keys, sub.values), key=lambda pair: str(pair[0].value))
            sub.keys, sub.values = [k for k, _ in pairs], [v for _, v in pairs]
    return node


def _expected_registration_tail():
    """The loop statements after `command = (...)` that jev_arm.hook_settings mirrors, as source."""
    hook = jev_arm.hook_settings(ROUTER)["hooks"]["UserPromptSubmit"][0]["hooks"][0]
    entry = ", ".join("%r: %s" % (k, "command" if k == "command" else repr(v)) for k, v in hook.items())
    return [
        'group = {"hooks": [{%s}]}' % entry,
        "if matcher:\n    group['matcher'] = matcher",
        "hooks.setdefault(event, []).append(group)",
        "print(f'Registered hook: {event}')",
    ]


def install_sh_registered_entry(text):
    """The hook entry install.sh registers, checked statically on its Python with `ast`.

    Returns the entry's fields other than "command" (as literals). Fails (AssertionError) unless,
    in the module-level `for event, matcher, script in scripts:` loop that registers the hooks:
      - the loop iterates the bare name `scripts`, bound once at module level by a list literal and
        never mutated through a method call (so the list install_sh_scripts() parses is the one
        registered);
      - the loop body is, statement for statement, exactly this whitelist (compared as normalized
        `ast.dump`, dict key order ignored), with nothing added, removed or changed:
            command = (...)        # the expression install_sh_command() compares
            group = {"hooks": [{<jev_arm's hook fields>, "command": command}]}
            if matcher:
                group["matcher"] = matcher
            hooks.setdefault(event, []).append(group)
            print(f"Registered hook: {event}")
        so `command`, `event`, `matcher` and `group` cannot be reassigned or rewritten in the loop;
      - the loop has no `else` clause.
    Not covered: code after the loop that could rewrite `settings` before save_json (for example
    remove_managed or a later pass over `hooks`), and runtime behaviour in general; this is a
    static check of the registration loop only.
    """
    update_hint = " (if install.sh changed on purpose, update jev_arm.hook_settings and this test together)"
    module = ast.parse(install_sh_python(text))
    loops = [
        node for node in module.body
        if isinstance(node, ast.For)
        and isinstance(node.target, ast.Tuple)
        and [getattr(e, "id", None) for e in node.target.elts] == ["event", "matcher", "script"]
    ]
    assert len(loops) == 1, "expected one module-level registration loop, found %d" % len(loops)
    (loop,) = loops
    assert _is_name(loop.iter, "scripts"), "registration loop iterates %r, not `scripts`" % ast.unparse(loop.iter)

    script_binds = [n for n in module.body if "scripts" in _bound_names(n)]
    assert len(script_binds) == 1 and isinstance(script_binds[0], ast.Assign), "`scripts` must be bound once"
    assert isinstance(script_binds[0].value, ast.List), "`scripts` must be a list literal"
    for node in ast.walk(module):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and _is_name(node.func.value, "scripts"):
            raise AssertionError("`scripts` is modified: %s" % ast.unparse(node))

    assert not loop.orelse, "the registration loop has an `else` clause" + update_hint

    expected = _expected_registration_tail()
    actual = [ast.unparse(stmt) for stmt in loop.body]
    assert len(loop.body) == 1 + len(expected), (
        "registration loop has %d statements, expected %d: %r%s" % (len(loop.body), 1 + len(expected), actual, update_hint))

    first = loop.body[0]
    assert (
        isinstance(first, ast.Assign) and len(first.targets) == 1 and _is_name(first.targets[0], "command")
        and ast.dump(first.value) == ast.dump(install_sh_command_expr(text))
    ), "the loop must start with the compared `command = (...)`, got %r%s" % (ast.unparse(first), update_hint)

    for index, (stmt, source) in enumerate(zip(loop.body[1:], expected), start=2):
        want = ast.dump(_sorted_dicts(ast.parse(source).body[0]))
        assert ast.dump(_sorted_dicts(stmt)) == want, "registration loop statement %d is %r, expected %r%s" % (
            index, ast.unparse(stmt), source, update_hint)

    (entry,) = loop.body[1].value.values[0].elts
    return {k.value: ast.literal_eval(v) for k, v in zip(entry.keys, entry.values) if k.value != "command"}


def registered(settings):
    """(event, matcher, script) triples found in a hook settings dict."""
    found = []
    for event, groups in settings["hooks"].items():
        for group in groups:
            for hook in group["hooks"]:
                script = re.search(r"bin/([A-Za-z0-9_.-]+\.ts)", hook["command"]).group(1)
                found.append((event, group.get("matcher"), script))
    return found


class HookSettingsTest(unittest.TestCase):
    def test_install_sh_list_is_parsed(self):
        self.assertGreaterEqual(len(install_sh_scripts()), 5)

    def test_registers_every_event_matcher_script_install_sh_does(self):
        self.assertEqual(
            sorted(registered(jev_arm.hook_settings(ROUTER)), key=str),
            sorted(install_sh_scripts(), key=str),
        )

    def test_command_changes_to_router_dir_and_honors_jev_disabled(self):
        settings = jev_arm.hook_settings(ROUTER)
        for groups in settings["hooks"].values():
            for group in groups:
                (hook,) = group["hooks"]
                cmd = hook["command"]
                self.assertTrue(
                    cmd.startswith('if [ "${JEV_DISABLED:-0}" = "1" ]; then exit 0; fi; cd /opt/jev-harness-router && ')
                )
                self.assertIn("JEV_PROVIDER=none MOCK=0 exec ./node_modules/.bin/tsx bin/", cmd)
                self.assertEqual(hook["type"], "command")
                self.assertEqual(hook["timeout"], 12)

    def test_router_dir_is_shell_quoted(self):
        cmd = jev_arm.hook_settings("/opt/my dir")["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
        self.assertIn("cd '/opt/my dir' && ", cmd)

    def test_command_equals_install_sh_command_for_every_script(self):
        text = _read(os.path.join(REPO, "install.sh"))
        for _, _, script in install_sh_scripts():
            for router_dir in (ROUTER, "/opt/my dir", "/opt/it's"):
                self.assertEqual(jev_arm.hook_command(router_dir, script), install_sh_command(text, router_dir, script))

    def test_install_sh_timeout_matches(self):
        self.assertIn('"timeout": %d,' % jev_arm.HOOK_TIMEOUT_SECONDS, _read(os.path.join(REPO, "install.sh")))

    def test_registered_entry_is_the_compared_command_and_other_fields_match(self):
        """The compared `command` is what install.sh registers, and the entry's other fields match."""
        fields = install_sh_registered_entry(_read(os.path.join(REPO, "install.sh")))
        for groups in jev_arm.hook_settings(ROUTER)["hooks"].values():
            for group in groups:
                (hook,) = group["hooks"]
                ours = {k: v for k, v in hook.items() if k != "command"}
                self.assertEqual(ours, fields)

    def test_registration_check_detects_transformed_or_changed_entry(self):
        """Mutations of install.sh's registration (on a copy) must fail the check above."""
        text = _read(os.path.join(REPO, "install.sh"))
        install_sh_registered_entry(text)  # premise: the unmodified file passes
        mutations = (
            ('"command": command,', '"command": command.replace("MOCK=0", "MOCK=1"),'),
            ('"command": command,', '"command": f"{command}",'),
            ('"command": command,', '"command": command + " --x",'),
            ("    group = {\n", '    command = command.replace("MOCK=0", "MOCK=1")\n    group = {\n'),
            ("    if matcher:\n", '    group["hooks"][0]["command"] = "true"\n    if matcher:\n'),
            ('"timeout": 12,', '"timeout": 30,'),
            ('"type": "command",', '"type": "prompt",'),
            ("for event, matcher, script in scripts:\n    command = (",
             "for event, matcher, script in scripts[:1]:\n    command = ("),
            ("hooks.setdefault(event, []).append(group)", "hooks.setdefault(event, []).append(dict(group))"),
            # Whitelist: an extra statement anywhere in the loop body fails, whatever it does.
            ("    hooks.setdefault(event, []).append(group)\n",
             '    group["hooks"][0].update(command=command.replace("MOCK=0", "MOCK=1"))\n'
             "    hooks.setdefault(event, []).append(group)\n"),
            ("    hooks.setdefault(event, []).append(group)\n",
             '    event = "Stop"\n    hooks.setdefault(event, []).append(group)\n'),
            ("    if matcher:\n", '    matcher = "Bash"\n    if matcher:\n'),
            ('    print(f"Registered hook: {event}")\n',
             '    print(f"Registered hook: {event}")\n    hooks[event].pop()\n'),
        )
        for old, new in mutations:
            mutated = text.replace(old, new)
            self.assertNotEqual(mutated, text, old)
            with self.subTest(mutation=new):
                try:
                    fields = install_sh_registered_entry(mutated)
                except AssertionError:
                    continue
                hook = jev_arm.hook_settings(ROUTER)["hooks"]["UserPromptSubmit"][0]["hooks"][0]
                self.assertNotEqual({k: v for k, v in hook.items() if k != "command"}, fields)

    def test_comparison_detects_changed_guard_or_cd(self):
        """The comparison above must fail when install.sh's template changes (checked on a copy)."""
        text = _read(os.path.join(REPO, "install.sh"))
        guard = text.replace('\'if [ "${JEV_DISABLED:-0}" = "1" ]; \'', '\'if [ "${JEV_DISABLED:-0}" != "0" ]; \'')
        cd = text.replace('f"cd {shlex.quote(str(root))} && "', 'f"cd {shlex.quote(str(root))}/sub && "')
        provider = text.replace('"JEV_PROVIDER=none "', '"JEV_PROVIDER=other "')
        for mutated in (guard, cd, provider):
            self.assertNotEqual(mutated, text)
            self.assertNotEqual(
                jev_arm.hook_command(ROUTER, "claude-hook.ts"), install_sh_command(mutated, ROUTER, "claude-hook.ts")
            )
        other_root = text.replace("shlex.quote(str(root))} && ", "shlex.quote(str(root.parent))} && ")
        with self.assertRaises(AssertionError):
            install_sh_command(other_root, ROUTER, "claude-hook.ts")


_SH_IF = re.compile(r"^\s*if\b")
_SH_INLINE_FI = re.compile(r"(?:;|\s)fi\s*(?:;.*)?$")
_SH_FI = re.compile(r"^\s*fi\b")


def codex_task_guard_block(script):
    """(first, last) line indexes of codex-task.sh's JEV_CODEX_DISABLED `if` block, through its matching `fi`.

    Nesting is followed by counting `if`/`fi` lines (a one-line `if ...; fi` opens and closes itself).
    """
    lines = script.splitlines()
    starts = [
        i for i, line in enumerate(lines)
        if re.match(r'^if \[\[ "\$\{JEV_CODEX_DISABLED:-0\}" == 1 \]\]; then$', line)
    ]
    assert len(starts) == 1, "expected one JEV_CODEX_DISABLED guard in codex-task.sh, found %d" % len(starts)
    depth = 0
    for i in range(starts[0], len(lines)):
        code = lines[i].split("#", 1)[0] if not lines[i].lstrip().startswith("#") else ""
        if _SH_IF.match(code) and not _SH_INLINE_FI.search(code):
            depth += 1
        elif _SH_FI.match(code):
            depth -= 1
            if depth == 0:
                return starts[0], i
    raise AssertionError("JEV_CODEX_DISABLED guard in codex-task.sh has no matching `fi`")


def assert_codex_task_guard(case, script):
    """The guard block itself exits non-zero (directly in its body) and starts before the Codex CLI check."""
    start, end = codex_task_guard_block(script)
    lines = script.splitlines()
    exits = [
        int(m.group(1)) for m in (re.match(r"^    exit ([0-9]+)\s*$", line) for line in lines[start + 1:end]) if m
    ]
    case.assertTrue(
        any(code != 0 for code in exits),
        "the JEV_CODEX_DISABLED block (lines %d-%d) has no non-zero `exit` in its body: %r" % (
            start + 1, end + 1, lines[start:end + 1]),
    )
    cli = [
        i for i, line in enumerate(lines)
        if re.match(r"^[^#]*\bcommand -v codex\b", line) or re.match(r"^[^#]*\bcodex (?:exec|e)\b", line)
    ]
    case.assertTrue(cli, "no Codex CLI check or invocation found to order the guard against")
    case.assertLess(start, cli[0], "the JEV_CODEX_DISABLED guard must start before the Codex CLI check")


class ArmEnvTest(unittest.TestCase):
    def test_off_is_exactly_jev_disabled(self):
        self.assertEqual(jev_arm.arm_env("jev-off", {"INFERENCE_API_KEY": "x"}), {"JEV_DISABLED": "1"})

    def test_on_missing_required_names_variable_not_value(self):
        with self.assertRaises(ValueError) as ctx:
            jev_arm.arm_env("jev-on", {})
        self.assertIn("INFERENCE_API_KEY", str(ctx.exception))

    def test_on_empty_value_counts_as_missing(self):
        with self.assertRaises(ValueError):
            jev_arm.arm_env("jev-on", {"INFERENCE_API_KEY": ""})

    def test_on_returns_only_listed_variables(self):
        host = {"INFERENCE_API_KEY": "secret-1", "TYPESAFE_DEFAULT_MODEL": "m", "PATH": "/bin", "HOME": "/h"}
        env = jev_arm.arm_env("jev-on", host)
        self.assertEqual(
            env,
            {"INFERENCE_API_KEY": "secret-1", "TYPESAFE_DEFAULT_MODEL": "m", "JEV_DISABLED": "0", "JEV_CODEX_DISABLED": "1"},
        )

    def test_on_optional_variable_may_be_absent(self):
        self.assertEqual(
            jev_arm.arm_env("jev-on", {"INFERENCE_API_KEY": "k"}),
            {"INFERENCE_API_KEY": "k", "JEV_DISABLED": "0", "JEV_CODEX_DISABLED": "1"},
        )

    def test_on_disables_codex_gate_and_off_does_not_set_it(self):
        self.assertEqual(jev_arm.arm_env("jev-on", {"INFERENCE_API_KEY": "k"})["JEV_CODEX_DISABLED"], "1")
        self.assertNotIn("JEV_CODEX_DISABLED", jev_arm.arm_env("jev-off", {}))

    def test_codex_disabled_variable_still_gates_the_hook_and_routing(self):
        """D1 relies on these exact guards in the router; fail if they are renamed or removed."""
        hook = _read(os.path.join(REPO, "jev-harness-router/bin/claude-hook.ts"))
        routing = _read(os.path.join(REPO, "jev-harness-router/src/claude-routing.ts"))
        self.assertIn('!disableQa && process.env.JEV_CODEX_DISABLED !== "1")', hook)
        self.assertIn(': hasQaGate ? [', hook)
        self.assertIn('QA GATE:', hook)
        self.assertIn(
            'const includeCodex = stage === "prompt" && !intent.djangoReview && process.env.JEV_CODEX_DISABLED !== "1";',
            routing,
        )

    def test_codex_disabled_variable_still_stops_codex_task_sh(self):
        """The third guard: codex-task.sh exits before running Codex when JEV_CODEX_DISABLED=1."""
        script = _read(os.path.join(REPO, "jev-harness-router/bin/codex-task.sh"))
        assert_codex_task_guard(self, script)

    def test_codex_task_guard_check_detects_mutations(self):
        """Mutations of codex-task.sh's guard (on a copy) must fail the check above."""
        script = _read(os.path.join(REPO, "jev-harness-router/bin/codex-task.sh"))
        start, end = codex_task_guard_block(script)
        guard = "\n".join(script.splitlines()[start:end + 1]) + "\n"
        self.assertIn(guard, script)
        after_cli_check = "if ! command -v python3 >/dev/null; then\n"  # the block right after `command -v codex`
        self.assertLess(script.index("command -v codex"), script.index(after_cli_check))
        mutations = {
            "exit 1 removed": script.replace(guard, guard.replace("    exit 1\n", "")),
            "exit 0": script.replace(guard, guard.replace("exit 1", "exit 0")),
            "guard after the CLI check": script.replace(guard, "").replace(
                after_cli_check, guard + "\n" + after_cli_check),
            "exit only in a nested if": script.replace(
                guard, guard.replace("    exit 1\n", "    if false; then\n        exit 1\n    fi\n")),
        }
        # Nested and one-line ifs inside the guard do not end its block early.
        nested = script.replace(guard, guard.replace(
            "    exit 1\n", "    if [[ -n x ]]; then :; fi\n    if true; then\n        :\n    fi\n    exit 1\n"))
        self.assertNotEqual(nested, script)
        assert_codex_task_guard(self, nested)
        for name, mutated in mutations.items():
            self.assertNotEqual(mutated, script, name)
            with self.subTest(mutation=name):
                with self.assertRaises(AssertionError):
                    assert_codex_task_guard(unittest.TestCase(), mutated)

    def test_error_message_never_contains_values(self):
        try:
            jev_arm.final_env("jev-on", {}, {"JEV_DISABLED": "topsecretvalue"})
        except ValueError as exc:
            self.assertNotIn("topsecretvalue", str(exc))
        else:
            self.fail("expected ValueError")

    def test_unknown_arm_raises(self):
        with self.assertRaises(ValueError):
            jev_arm.arm_env("jev-maybe", {"INFERENCE_API_KEY": "k"})

    def test_required_names_come_from_env_example(self):
        names = set(re.findall(r"^([A-Z_]+)=", _read(os.path.join(REPO, "jev-harness-router/.env.example")), re.M))
        for name in jev_arm.REQUIRED_ENV + jev_arm.OPTIONAL_ENV:
            self.assertIn(name, names)


class FinalEnvTest(unittest.TestCase):
    HOST = {"INFERENCE_API_KEY": "host-key", "PATH": "/bin"}

    def test_off_arm_wins_and_other_extra_vars_pass_through(self):
        env = jev_arm.final_env("jev-off", self.HOST, {"FOO": "bar", "JEV_DISABLED": "1"})
        self.assertEqual(env, {"FOO": "bar", "JEV_DISABLED": "1"})

    def test_extra_env_cannot_flip_jev_disabled(self):
        for arm, value in (("jev-off", "0"), ("jev-off", ""), ("jev-on", "1")):
            with self.assertRaises(ValueError) as ctx:
                jev_arm.final_env(arm, self.HOST, {"JEV_DISABLED": value})
            self.assertIn("JEV_DISABLED", str(ctx.exception))

    def test_extra_env_cannot_flip_codex_disabled(self):
        for arm, value in (("jev-on", "0"), ("jev-on", ""), ("jev-off", "1")):
            with self.assertRaises(ValueError) as ctx:
                jev_arm.final_env(arm, self.HOST, {"JEV_CODEX_DISABLED": value})
            self.assertIn("JEV_CODEX_DISABLED", str(ctx.exception))

    def test_extra_env_cannot_set_claude_config_dir_on_either_arm(self):
        self.assertIn("CLAUDE_CONFIG_DIR", jev_arm.WRAPPER_OWNED_ENV)
        for arm in jev_arm.ARMS:
            for value in ("/elsewhere/topsecretvalue", ""):
                with self.assertRaises(ValueError) as ctx:
                    jev_arm.final_env(arm, self.HOST, {"CLAUDE_CONFIG_DIR": value})
                self.assertIn("CLAUDE_CONFIG_DIR", str(ctx.exception))
                self.assertNotIn("topsecretvalue", str(ctx.exception))

    def test_every_wrapper_owned_name_is_rejected(self):
        for name in jev_arm.WRAPPER_OWNED_ENV:
            for arm in jev_arm.ARMS:
                with self.assertRaises(ValueError) as ctx:
                    jev_arm.final_env(arm, self.HOST, {name: "x"})
                self.assertIn(name, str(ctx.exception))

    def test_host_claude_config_dir_is_not_copied(self):
        env = jev_arm.final_env("jev-on", dict(self.HOST, CLAUDE_CONFIG_DIR="/h"), {})
        self.assertNotIn("CLAUDE_CONFIG_DIR", env)

    def test_extra_env_may_repeat_the_arm_value(self):
        env = jev_arm.final_env("jev-on", self.HOST, {"JEV_DISABLED": "0", "JEV_CODEX_DISABLED": "1"})
        self.assertEqual(env["JEV_DISABLED"], "0")
        self.assertEqual(env["JEV_CODEX_DISABLED"], "1")

    def test_on_prefers_non_empty_extra_key(self):
        env = jev_arm.final_env("jev-on", self.HOST, {"INFERENCE_API_KEY": "extra-key"})
        self.assertEqual(env["INFERENCE_API_KEY"], "extra-key")

    def test_on_empty_extra_key_never_replaces_host_key(self):
        env = jev_arm.final_env("jev-on", self.HOST, {"INFERENCE_API_KEY": ""})
        self.assertEqual(env["INFERENCE_API_KEY"], "host-key")

    def test_on_key_only_in_extra_is_enough(self):
        self.assertEqual(jev_arm.final_env("jev-on", {}, {"INFERENCE_API_KEY": "e"})["INFERENCE_API_KEY"], "e")

    def test_on_empty_everywhere_raises_without_values(self):
        with self.assertRaises(ValueError) as ctx:
            jev_arm.final_env("jev-on", {"INFERENCE_API_KEY": ""}, {"INFERENCE_API_KEY": "", "X": "topsecretvalue"})
        self.assertIn("INFERENCE_API_KEY", str(ctx.exception))
        self.assertNotIn("topsecretvalue", str(ctx.exception))

    def test_host_vars_are_not_copied(self):
        env = jev_arm.final_env("jev-on", self.HOST, {})
        self.assertNotIn("PATH", env)
        self.assertEqual(env, jev_arm.arm_env("jev-on", self.HOST))

    def test_inputs_are_not_mutated(self):
        extra = {"INFERENCE_API_KEY": ""}
        jev_arm.final_env("jev-on", self.HOST, extra)
        self.assertEqual(extra, {"INFERENCE_API_KEY": ""})

    def test_unknown_arm_raises(self):
        with self.assertRaises(ValueError):
            jev_arm.final_env("jev-maybe", self.HOST, {})


class MergeSettingsTest(unittest.TestCase):
    def setUp(self):
        self.hooks = jev_arm.hook_settings(ROUTER)

    def test_none_gives_jev_hooks(self):
        self.assertEqual(jev_arm.merge_settings(None, self.hooks), self.hooks)

    def test_user_hooks_for_same_event_are_kept_first_and_jev_appended(self):
        mine = {"hooks": [{"type": "command", "command": "echo mine"}]}
        user = {"model": "x", "hooks": {"UserPromptSubmit": [mine], "Stop": [mine]}}
        merged = jev_arm.merge_settings(user, self.hooks)
        self.assertEqual(merged["model"], "x")
        self.assertEqual(merged["hooks"]["UserPromptSubmit"], [mine] + self.hooks["hooks"]["UserPromptSubmit"])
        self.assertEqual(merged["hooks"]["Stop"], [mine])
        self.assertEqual(merged["hooks"]["PreToolUse"], self.hooks["hooks"]["PreToolUse"])

    def test_inputs_are_not_mutated(self):
        user = {"hooks": {"UserPromptSubmit": []}}
        before = json.loads(json.dumps(user))
        hooks_before = json.loads(json.dumps(self.hooks))
        merged = jev_arm.merge_settings(user, self.hooks)
        merged["hooks"]["UserPromptSubmit"].append("x")
        self.assertEqual(user, before)
        self.assertEqual(self.hooks, hooks_before)

    def test_malformed_user_hooks_raise(self):
        for user in ({"hooks": []}, {"hooks": {"UserPromptSubmit": {}}}, []):
            with self.assertRaises(ValueError):
                jev_arm.merge_settings(user, self.hooks)


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.manifest = jev_arm.upload_manifest(REPO)
        self.remotes = [r for _, r in self.manifest]

    def test_remote_root_constant(self):
        self.assertEqual(jev_arm.REMOTE_ROUTER_DIR, "/opt/jev-harness-router")

    def test_contains_package_files_src_and_bin(self):
        for name in ("package.json", "package-lock.json", "tsconfig.json", "tsconfig.build.json"):
            self.assertIn(jev_arm.REMOTE_ROUTER_DIR + "/" + name, self.remotes)
        self.assertTrue(any(r.startswith(jev_arm.REMOTE_ROUTER_DIR + "/src/") for r in self.remotes))
        self.assertIn(jev_arm.REMOTE_ROUTER_DIR + "/bin/claude-hook.ts", self.remotes)
        self.assertIn(jev_arm.REMOTE_ROUTER_DIR + "/src/catalog/default.ts", self.remotes)

    def test_contains_all_agents_and_rule_in_config_dir(self):
        for name in jev_arm.AGENT_NAMES:
            self.assertIn(jev_arm.REMOTE_CONFIG_DIR + "/agents/%s.md" % name, self.remotes)
        self.assertIn(jev_arm.REMOTE_CONFIG_DIR + "/rules/superpowers.md", self.remotes)

    def test_excludes_secrets_backups_and_non_runtime_dirs(self):
        for local, remote in self.manifest:
            for path in (local, remote):
                self.assertNotIn("node_modules", path)
                self.assertNotIn(".bak", path)
                self.assertNotIn(".before-", path)
            # Every component, the last included (a file named `test` counts too).
            parts = remote.split("/")
            for name in ("test", "fixtures", "docs"):
                self.assertNotIn(name, parts, remote)
            self.assertNotEqual(os.path.basename(local), ".env")
            self.assertTrue(os.path.isfile(local), local)

    def test_unlisted_files_are_filtered_in_a_synthetic_tree(self):
        with tempfile.TemporaryDirectory() as root:
            router = os.path.join(root, "jev-harness-router")
            for rel in ("package.json", "package-lock.json", "tsconfig.json", "tsconfig.build.json", ".env",
                        "src/a.ts", "src/a.ts.before-x", "bin/b.ts", "bin/b.ts.bak", "src/node_modules/x/i.ts",
                        "test/t.ts", ".claude/agents/jev-explorer.md", ".claude/agents/jev-builder.md",
                        ".claude/agents/jev-architect.md", ".claude/agents/jev-researcher.md",
                        ".claude/agents/jev-reviewer.md", "rules/superpowers.md"):
                path = os.path.join(router, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                _write_json(path, {})
            remotes = sorted(r for _, r in jev_arm.upload_manifest(root))
            self.assertIn(jev_arm.REMOTE_ROUTER_DIR + "/src/a.ts", remotes)
            self.assertIn(jev_arm.REMOTE_ROUTER_DIR + "/bin/b.ts", remotes)
            self.assertEqual(len([r for r in remotes if r.endswith(".env")]), 0)
            self.assertEqual(len([r for r in remotes if "before-" in r or ".bak" in r or "node_modules" in r]), 0)
            self.assertEqual(len([r for r in remotes if "/t.ts" in r]), 0)

    def test_nested_excluded_dirs_and_files_are_filtered_at_every_depth(self):
        kept = ("src/a.ts", "src/deep/b.ts", "bin/c.ts", "src/testing/k.ts", "src/x.test.ts")
        dropped = (
            "src/fixtures/sample.json", "src/deep/test/t.ts", "bin/docs/readme.md", "src/a/b/node_modules/m.js",
            "src/deep/fixtures/more/f.json", "src/.env", "src/.env.local", "bin/.env.example",
            "src/deep/c.ts.bak", "src/old.bak", "bin/x.ts.before-fix", "src/docs/nested/d.ts",
        )
        with tempfile.TemporaryDirectory() as root:
            router = os.path.join(root, "jev-harness-router")
            for rel in ("package.json", "package-lock.json", "tsconfig.json", "tsconfig.build.json",
                        ".claude/agents/jev-explorer.md", ".claude/agents/jev-builder.md", ".claude/agents/jev-architect.md",
                        ".claude/agents/jev-researcher.md", ".claude/agents/jev-reviewer.md",
                        "rules/superpowers.md") + kept + dropped:
                path = os.path.join(router, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                _write_json(path, {})
            remotes = set(r for _, r in jev_arm.upload_manifest(root))
            for rel in kept:
                self.assertIn(jev_arm.REMOTE_ROUTER_DIR + "/" + rel, remotes)
            for rel in dropped:
                self.assertNotIn(jev_arm.REMOTE_ROUTER_DIR + "/" + rel, remotes)

    def test_excluded_names_are_excluded_as_last_component_too(self):
        """A file named exactly test/docs/fixtures/node_modules is excluded like a directory is."""
        kept = ("src/testing/k.ts", "src/x.test.ts", "src/docs.md", "bin/testing", "src/fixtures.ts",
                "src/node_modules.d.ts", "bin/docs.md")
        names = ("test", "docs", "fixtures", "node_modules")
        # A path cannot be both a file and a directory, so files and directories get separate trees.
        as_files = [p % n for n in names for p in ("src/%s", "bin/%s", "src/deep/%s", "src/a/b/c/%s")]
        as_dirs = [p % n for n in names for p in ("src/%s/x.ts", "bin/a/%s/b/y.ts", "src/deep/%s/z")]
        for dropped in (as_files, as_dirs):
            with self.subTest(kind="files" if dropped is as_files else "dirs"):
                self._check_tree(kept, dropped)

    def _check_tree(self, kept, dropped):
        with tempfile.TemporaryDirectory() as root:
            router = os.path.join(root, "jev-harness-router")
            for rel in ("package.json", "package-lock.json", "tsconfig.json", "tsconfig.build.json",
                        ".claude/agents/jev-explorer.md", ".claude/agents/jev-builder.md", ".claude/agents/jev-architect.md",
                        ".claude/agents/jev-researcher.md", ".claude/agents/jev-reviewer.md",
                        "rules/superpowers.md") + kept + tuple(dropped):
                path = os.path.join(router, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                _write_json(path, {})
            remotes = set(r for _, r in jev_arm.upload_manifest(root))
            for rel in kept:
                self.assertIn(jev_arm.REMOTE_ROUTER_DIR + "/" + rel, remotes)
            for rel in dropped:
                self.assertNotIn(jev_arm.REMOTE_ROUTER_DIR + "/" + rel, remotes)
            for remote in remotes:
                parts = remote[len(jev_arm.REMOTE_ROUTER_DIR) + 1:].split("/")
                self.assertFalse(set(parts) & {"test", "docs", "fixtures", "node_modules"}, remote)

    def test_remote_dirs_cover_every_target(self):
        dirs = jev_arm.remote_dirs(self.manifest)
        for remote in self.remotes:
            self.assertIn(os.path.dirname(remote), dirs)


class SetupCommandsTest(unittest.TestCase):
    def test_installs_node_22_if_missing_and_runs_npm_ci(self):
        cmds = jev_arm.setup_commands(ROUTER)
        joined = "\n".join(cmds)
        self.assertIn("nodesource", joined)
        self.assertIn("-ge 22", joined)
        self.assertTrue(any("npm ci" in c for c in cmds))

    def test_tsx_is_dev_dependency_so_full_ci(self):
        pkg = json.loads(_read(os.path.join(REPO, "jev-harness-router/package.json")))
        self.assertIn("tsx", pkg["devDependencies"])  # premise of this test
        npm = [c for c in jev_arm.setup_commands(ROUTER) if "npm ci" in c][0]
        self.assertNotIn("--omit=dev", npm)

    def test_dev_dependencies_are_always_included_wherever_tsx_is_listed(self):
        for pkg in ({"dependencies": {"tsx": "1"}}, {"devDependencies": {"tsx": "1"}},
                    {"dependencies": {"tsx": "1"}, "devDependencies": {"vitest": "1"}}):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "package.json")
                _write_json(path, pkg)
                cmds = jev_arm.setup_commands(ROUTER, package_json=path)
                npm = [c for c in cmds if "npm ci" in c]
                self.assertEqual(len(npm), 1, pkg)
                self.assertIn("npm ci --include=dev", npm[0], pkg)
                self.assertNotIn("omit", "\n".join(cmds), pkg)

    def test_missing_tsx_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "package.json")
            _write_json(path, {"dependencies": {}})
            with self.assertRaises(ValueError):
                jev_arm.setup_commands(ROUTER, package_json=path)

    def test_verifies_tsx_binary_and_renders_rule_placeholder(self):
        joined = "\n".join(jev_arm.setup_commands(ROUTER))
        self.assertIn("test -x " + ROUTER + "/node_modules/.bin/tsx", joined)
        self.assertIn("{{CODEX_TASK}}", joined)
        self.assertIn(jev_arm.REMOTE_CONFIG_DIR + "/rules/superpowers.md", joined)

    def test_dev_dependencies_are_forced_even_with_node_env_production(self):
        npm = [c for c in jev_arm.setup_commands(ROUTER) if "npm ci" in c][0]
        self.assertIn("npm ci --include=dev", npm)

    def test_node_and_tsx_are_rechecked_after_installation_in_order(self):
        cmds = jev_arm.setup_commands(ROUTER)

        def index(pred, what):
            found = [i for i, c in enumerate(cmds) if pred(c)]
            self.assertTrue(found, what)
            return found[0]

        install_node = index(lambda c: "nodesource" in c, "node install step")
        npm = index(lambda c: "npm ci" in c, "npm ci step")
        checks = [i for i, c in enumerate(cmds) if c == jev_arm._NODE_RECHECK]
        tsx = index(lambda c: c.startswith("test -x ") and c.endswith("/node_modules/.bin/tsx"), "tsx check")
        # Enforced right after the install step, before npm ci runs on whatever node is first on
        # PATH, and again after npm ci.
        self.assertEqual(len(checks), 2, cmds)
        self.assertEqual(checks[0], install_node + 1)
        self.assertLess(checks[0], npm)
        self.assertLess(npm, checks[1])
        self.assertLess(checks[1], tsx)
        self.assertIn("exit 1", jev_arm._NODE_RECHECK)
        self.assertNotIn("-ge 22", "\n".join(c for i, c in enumerate(cmds) if i not in checks and i != install_node))

    def test_node_recheck_fails_for_old_node_and_passes_for_new(self):
        """Run the re-check with a fake `node` first on PATH (no real node needed)."""
        check = [c for c in jev_arm.setup_commands(ROUTER) if "nodesource" not in c and "-ge 22" in c][0]
        bash = shutil.which("bash")
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "node")
            for major, ok in (("18", False), ("21", False), ("22", True), ("24", True)):
                with open(fake, "w", encoding="utf-8") as stream:
                    stream.write("#!/bin/sh\necho %s\n" % major)
                os.chmod(fake, 0o755)
                env = {"PATH": d + os.pathsep + "/usr/bin:/bin"}
                code = subprocess.run([bash, "-c", check], env=env, capture_output=True).returncode
                self.assertEqual(code == 0, ok, "node %s" % major)
            os.remove(fake)
            code = subprocess.run([bash, "-c", check], env={"PATH": d}, capture_output=True).returncode
            self.assertNotEqual(code, 0, "missing node must fail")


def readme_bash_blocks():
    return re.findall(r"^```bash\n(.*?)^```", _read(os.path.join(os.path.dirname(__file__), "README.md")), re.S | re.M)


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.text = _read(os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.md"))
        self.blocks = readme_bash_blocks()

    def test_every_bash_block_is_valid_bash(self):
        self.assertGreaterEqual(len(self.blocks), 4)
        for block in self.blocks:
            result = subprocess.run(["bash", "-n"], input=block, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, "bash -n failed: %s\n%s" % (result.stderr, block))

    def test_no_angle_bracket_placeholders_in_shell_blocks(self):
        for block in self.blocks:
            self.assertNotRegex(block, r"<[A-Za-z][^>]*>", block)

    def test_scoring_is_not_commented_out_and_pilot_uses_k_1(self):
        scoring = [b for b in self.blocks if "eval:agent" in b]
        self.assertTrue(scoring)
        lines = [l for b in scoring for l in b.splitlines() if "eval:agent" in l]
        self.assertTrue(all(not l.lstrip().startswith("#") for l in lines))
        pilot = [b for b in self.blocks if "pilot-jev-on" in b and "harbor run" in b]
        self.assertTrue(pilot)
        self.assertTrue(any("eval:agent" in l and "--k 1" in l for l in pilot[0].splitlines()), pilot[0])

    def test_harbor_is_pinned_and_source_commit_stated(self):
        self.assertTrue(any("harbor==0.28.0" in b for b in self.blocks))
        self.assertIn("956fcb575dcc0cc21810c18445f68f38a4efb22a", self.text)
        self.assertIn("not verified against the published 0.28.0 package", self.text)

    def test_prerequisites_list_host_node_and_npm_ci(self):
        self.assertIn("Node >= 22", self.text)
        self.assertRegex(self.text, r"npm ci[^\n]*jev-harness-router|jev-harness-router[^\n]*npm ci")

    def test_network_section_names_the_real_router_host(self):
        source = _read(os.path.join(REPO, "jev-harness-router/src/inference.ts"))
        hosts = set(re.findall(r'"https://([A-Za-z0-9.-]+)/', source))
        self.assertTrue(hosts)
        for host in hosts:
            self.assertIn("--allow-agent-host " + host, self.text)

    def test_failed_routing_is_described_as_fallback_instructions(self):
        self.assertNotIn("plain Claude Code with extra latency", self.text)
        self.assertIn("SELF-ROUTING", self.text)

    def test_source_values_match_the_router_and_pilot_needs_the_api_source(self):
        types = _read(os.path.join(REPO, "jev-harness-router/src/types.ts"))
        union = re.search(r"export type DecisionSource =(.*?);", types, re.S)
        self.assertTrue(union)
        sources = re.findall(r'\|\s*"([a-z]+)"', union.group(1))
        self.assertEqual(sorted(sources), ["cache", "fallback", "jev", "shortcut"])
        for source in sources:
            self.assertIn("`Source: %s`" % source, self.text)
        # The success signal is the API classifier's source, not "anything but fallback".
        self.assertNotIn("something other than `fallback`", self.text)
        self.assertNotIn("on every prompt", self.text)
        self.assertIn("at least one `jev-on` trial", self.text)
        # The prompts the hook skips without routing (claude-hook.ts).
        hook = _read(os.path.join(REPO, "jev-harness-router/bin/claude-hook.ts"))
        self.assertIn('if (!prompt || prompt.startsWith("/") || isHarnessPrompt(prompt)) return;', hook)
        for phrase in ("empty prompt", "starts with `/`", "isHarnessPrompt"):
            self.assertIn(phrase, self.text)

    def test_shortcut_and_classifier_failure_are_not_misdescribed(self):
        """claude-routing.ts: a banned prompt gets the read-only `shortcut` route after a classifier answer or
        failure, so `shortcut` does not mean "no API request" and a failure does not always mean `fallback`."""
        flat = " ".join(self.text.split())
        for removed in (
            "`shortcut` and `cache` make no new API request",
            "still injects the `[JEV ORCHESTRATION POLICY]` block with `Source: fallback`",
            "then the classifier may have been asked",
        ):
            self.assertFalse(removed in flat, "README still says: %r" % removed)
        routing = _read(os.path.join(REPO, "jev-harness-router/src/claude-routing.ts"))
        self.assertIn("const ownBan = judged ? (answered ? judged.prohibited : hardBan(message)) : false;", routing)
        self.assertIn("if (!judged) route = shortcut;", routing)
        self.assertIn("hard ban", flat)

    def test_config_dir_is_documented_as_fixed(self):
        self.assertIn("--ae CLAUDE_CONFIG_DIR", self.text)
        self.assertIn("WRAPPER_OWNED_ENV", self.text)

    def test_codex_gate_and_fresh_install_are_documented(self):
        self.assertIn("JEV_CODEX_DISABLED=1", self.text)
        self.assertIn("WITHOUT the Codex gate", self.text)
        self.assertIn("fresh install", self.text)


if __name__ == "__main__":
    unittest.main()


class AptMirrorCommandTest(unittest.TestCase):
    """apt_mirror_command: move the main Debian archive to a mirror (both list formats), keep security."""

    def test_no_mirror_means_no_command(self):
        self.assertIsNone(jev_arm.apt_mirror_command(""))
        self.assertIsNone(jev_arm.apt_mirror_command(None))

    def test_rewrites_main_archive_only(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "sources.list.d"))
            legacy = os.path.join(root, "sources.list")
            deb822 = os.path.join(root, "sources.list.d", "debian.sources")
            with open(legacy, "w") as s:
                s.write("deb http://deb.debian.org/debian bookworm main\n")
            with open(deb822, "w") as s:
                s.write("URIs: http://deb.debian.org/debian\nURIs: http://deb.debian.org/debian-security\n"
                        "URIs: https://security.debian.org/debian-security\n")
            command = jev_arm.apt_mirror_command("http://mirror.example", apt_dir=root, check="true")
            result = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(_read(legacy), "deb http://mirror.example/debian bookworm main\n")
            self.assertEqual(_read(deb822), "URIs: http://mirror.example/debian\n"
                             "URIs: http://deb.debian.org/debian-security\n"
                             "URIs: https://security.debian.org/debian-security\n")

    def _sources(self, root):
        os.makedirs(os.path.join(root, "sources.list.d"))
        path = os.path.join(root, "sources.list.d", "debian.sources")
        with open(path, "w") as s:
            s.write("URIs: http://deb.debian.org/debian\n")
        return path

    def test_restores_sources_when_mirror_check_fails(self):
        with tempfile.TemporaryDirectory() as root:
            path = self._sources(root)
            command = jev_arm.apt_mirror_command("http://mirror.example", apt_dir=root, check="false")
            result = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(_read(path), "URIs: http://deb.debian.org/debian\n")

    def test_keeps_mirror_when_check_passes(self):
        with tempfile.TemporaryDirectory() as root:
            path = self._sources(root)
            command = jev_arm.apt_mirror_command("http://mirror.example", apt_dir=root, check="true")
            subprocess.run(["bash", "-c", command], check=True, timeout=20)
            self.assertEqual(_read(path), "URIs: http://mirror.example/debian\n")

    def test_succeeds_without_debian_sources(self):
        with tempfile.TemporaryDirectory() as root:
            command = jev_arm.apt_mirror_command("http://mirror.example", apt_dir=root, check="true")
            result = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
