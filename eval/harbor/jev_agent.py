"""Harbor agent: Claude Code with or without the JEV hooks, agent definitions and rule file.

UNTESTED: written against the Harbor main branch at commit 956fcb575dcc0cc21810c18445f68f38a4efb22a
(pyproject version 0.28.0); not verified against the published 0.28.0 package. First run is the pilot.
This module imports harbor, which needs Python >= 3.12, so it could not even be imported on the
machine it was written on (it is only byte-compiled there). Every Harbor name used below was
read in the source, none was executed. See README.md for the file:line citations.

Use:  harbor run ... -a eval.harbor.jev_agent:JevClaudeCode --ak arm=jev-on
(run from the repository root with PYTHONPATH=. so that `eval.harbor.jev_agent` is importable).

All decisions live in jev_arm.py; this class only wires them into Harbor.
"""
import json
import os
import posixpath
import shlex
from pathlib import Path

from typing import Literal

from pydantic import Field

from harbor.agents.installed.claude_code import ClaudeCode, ClaudeCodeOptions

from .jev_arm import (
    ARMS,
    REMOTE_CONFIG_DIR,
    REMOTE_ROUTER_DIR,
    apt_mirror_command,
    final_env,
    hook_settings,
    merge_settings,
    remote_dirs,
    setup_commands,
    upload_manifest,
)

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _load_config(config):
    """The user's `config` (None, dict, or path to a JSON file) as a dict or None."""
    if config is None or isinstance(config, dict):
        return config
    return json.loads(Path(config).read_text())


class JevClaudeCodeOptions(ClaudeCodeOptions):
    """Claude Code's options plus the arm, so `--ak arm=...` passes Harbor's kwargs validation."""
    arm: Literal["jev-off", "jev-on"] = Field(default="jev-on", description="JEV arm to run.")


class JevClaudeCode(ClaudeCode):
    options_model = JevClaudeCodeOptions

    def __init__(self, logs_dir, *args, arm: str = "jev-on", **kwargs):
        if arm not in ARMS:
            raise ValueError("arm must be one of %s, got %r" % (", ".join(ARMS), arm))
        if len(args) >= 3:
            # Positional order is (prompt_template_path, version, extra_env)
            # (agents/installed/base.py:656-662); a positional extra_env would bypass final_env.
            raise TypeError("pass extra_env as a keyword")
        self._arm = arm
        # Agent environment. The arm's variables win over --ae (final_env raises if --ae tries to
        # change JEV_DISABLED / JEV_CODEX_DISABLED, or sets CLAUDE_CONFIG_DIR at all, because run()
        # stages the agents and rule in the directory ClaudeCode.run() assigns to it). Why the arm's values are what the agent
        # process sees, as read in Harbor commit 956fcb5 (not executed):
        #   --ae KEY=VALUE -> AgentConfig.env (cli/jobs.py:851-858, 1874) -> AgentFactory passes
        #   it as the keyword extra_env (agents/factory.py:297, 318-335) -> BaseAgent._extra_env
        #   (agents/base.py:172). Harbor never applies --ae separately: Trial wraps agent setup and
        #   run in environment.scoped_exec_env(agent.extra_env) (trial/trial.py:1929, 733), and
        #   BaseEnvironment._merge_env gives that scoped overlay the highest precedence over the
        #   persistent env and the per-exec env that ClaudeCode.run() passes
        #   (environments/base.py:649-665). So the dict built here is the final word, except that
        #   the extra_env property (agents/base.py:361-368) replaces values of names the model
        #   connection projects (credential names; Harbor's source never names JEV_* or
        #   INFERENCE_API_KEY, so those are not projected).
        kwargs["extra_env"] = final_env(arm, os.environ, kwargs.get("extra_env") or {})
        if arm == "jev-on":
            # ClaudeCode uploads `config` to /tmp/claude-code-settings/settings.json and starts
            # claude with --settings <that file> (claude_code.py run()); hooks given there are
            # added to those from other settings layers. Merge policy: jev_arm.merge_settings.
            kwargs["config"] = merge_settings(_load_config(kwargs.get("config")), hook_settings(REMOTE_ROUTER_DIR))
        super().__init__(logs_dir, *args, **kwargs)

    async def install(self, environment) -> None:
        # ClaudeCode.install() returns early when the requested Claude version is already
        # present, so JEV setup must run after it, unconditionally.
        # Both arms: optional apt mirror before Claude Code's own apt install (JEV_APT_MIRROR).
        mirror = apt_mirror_command(os.environ.get("JEV_APT_MIRROR"))
        if mirror:
            await self.exec_as_root(environment, command=mirror)
        await super().install(environment)
        if self._arm != "jev-on":
            return
        manifest = upload_manifest(_REPO_ROOT)
        mkdirs = " ".join(shlex.quote(d) for d in remote_dirs(manifest))
        await self.exec_as_root(environment, command="mkdir -p " + mkdirs)
        for local, remote in manifest:
            await environment.upload_file(local, remote)
        for command in setup_commands(REMOTE_ROUTER_DIR):
            await self.exec_as_root(environment, command=command)

    async def run(self, instruction, environment, context) -> None:
        if self._arm == "jev-on":
            # ClaudeCode.run() sets CLAUDE_CONFIG_DIR=<environment_logs_dir>/sessions, a directory
            # that does not exist at install() time and that replaces ~/.claude for the run. Claude
            # Code reads user agents from $CLAUDE_CONFIG_DIR/agents and user rules from
            # $CLAUDE_CONFIG_DIR/rules (assumption, not verified here), so copy the staged files
            # in first, the same way run() copies ~/.claude/skills into that directory.
            sessions = shlex.quote((self.environment_logs_dir / "sessions").as_posix())
            stage = shlex.quote(REMOTE_CONFIG_DIR)
            await self.exec_as_agent(
                environment,
                command=(
                    "mkdir -p {s}/agents {s}/rules && "
                    "cp -r {g}/agents/. {s}/agents/ && cp -r {g}/rules/. {s}/rules/"
                ).format(s=sessions, g=stage),
            )
        await super().run(instruction, environment, context)
