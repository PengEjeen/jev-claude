# jev-claude

Workspace for the JEV routing hooks for Claude Code (`jev-harness-router/`) and the local Agent Monitor
(`agent-monitor/`). Nothing in it is tied to one machine: the scripts locate the repository from their own
path, and the Claude configuration directory comes from `CLAUDE_CONFIG_DIR` or `~/.claude`.

## Requirements

Linux or WSL2, with bash and util-linux (`flock` and `setsid` are used by `agent-monitor/start-monitor.sh`).

| Tool | Version | Needed for |
|---|---|---|
| Node.js | 22 or newer (`jev-harness-router` `engines`; `install.sh` uses `node --env-file`, which needs at least 20.6) | `install.sh`, the Claude Code hooks |
| npm | the one bundled with Node.js | `install.sh` (`npm ci`) |
| `python3` | 3.7 or newer | `install.sh`, the Agent Monitor server and daemon, `codex-task.sh` |
| Python | 3.10 or newer | only the planning MCP server (`agent-monitor/requirements-planning.txt`), see `agent-monitor/PLANNING.md` |
| `claude` CLI | any current | installing the Superpowers plugin from `install.sh` (skipped with a notice when missing), planning runs in the monitor (`JEV_CLAUDE_BIN` overrides the path) |
| `codex` CLI, signed in | any current | optional: the QA gate `jev-harness-router/bin/codex-task.sh` |
| `curl`, `sha256sum` | | `agent-monitor/start-planning-tunnel.sh` when it downloads `tunnel-client` |

## Install

```bash
cd jev-harness-router && cp .env.example .env   # then fill in the keys (install.sh requires INFERENCE_API_KEY)
cd .. && bash install.sh                        # status | update | sync-agents | uninstall
```

## Agent Monitor

```bash
cd agent-monitor
npm run up        # or: bash start-monitor.sh up|down|status
```

### Desktop control from WSL

`agent-monitor/start-desktop-control.sh` starts the Windows launcher `start-desktop-control.ps1` through
WSL interop. It needs `wslpath` (part of WSL), Windows PowerShell (`powershell.exe`, reached through WSL interop
from `PATH` or `/mnt/c/Windows/System32/WindowsPowerShell/v1.0/`). By default it also starts the ChatGPT desktop app and
the bridge that operates it on a separate Windows desktop that is never shown, so the dashboard chat is sent and
answered automatically while no ChatGPT window appears. Press Ctrl+C in the launcher to end them and use ChatGPT
yourself. If ChatGPT is already open, the launcher asks before closing it. `-NoBridge` leaves the app alone; the chat
then works by copy and paste. See `agent-monitor/DESKTOP-CONTROL.md`.

The launcher works out the WSL distribution and the repository from where it was started. Parameters given
explicitly win; next comes the launcher's own `\\wsl.localhost\<distro>\...\agent-monitor` path, and last the
values the shell script passes, which cover a checkout under `/mnt/c`: its own repository path, and the
distribution from `$JEV_WSL_DISTRO` when you export it, otherwise `$WSL_DISTRO_NAME`:

```bash
bash agent-monitor/start-desktop-control.sh                                   # this distribution and checkout
bash agent-monitor/start-desktop-control.sh -Distribution Debian -Repo /srv/jev-claude
bash agent-monitor/start-desktop-control.sh -Projects 'alpha=/home/you/alpha;beta=/home/you/beta'
bash agent-monitor/start-desktop-control.sh -NoDashboard -Port 8766            # do not open the dashboard tab
bash agent-monitor/start-desktop-control.sh -NoBridge                          # do not start ChatGPT or the bridge
```

Only this repository is registered by default. Add any other projects with `-Projects`.
