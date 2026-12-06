# Unified UI smoke test (real browser)

The UI served at `/` and `/dashboard` is one app with a project rail and per-project tabs (`tab-chat`, `tab-plan`, `tab-agents`,
`tab-activity`, `tab-usage`). The legacy pages stay at `/legacy` and `/dashboard-old`.

Files: `smoke.mjs` (the test), `lib.mjs` (helpers), `seed.py` (fake HOME with two projects). No dependency is added to the
repo; `playwright-core` is installed outside it.

## Setup (once)

```bash
mkdir -p /some/scratch/pw && cd /some/scratch/pw && npm init -y && npm install playwright-core
export NODE_PATH=/some/scratch/pw/node_modules        # or PLAYWRIGHT_CORE=/abs/path/to/playwright-core
export CHROME_PATH=~/.cache/ms-playwright/chromium-1208/chrome-linux64/chrome   # launched with --no-sandbox
```

## Run

```bash
node tests/ui/smoke.mjs                      # seeds a fake HOME, starts its own servers from PORT_BASE (default 8780)
BASE_URL=http://localhost:8765 node tests/ui/smoke.mjs   # data-independent checks against a running server (read-only GETs only)
```

Env: `CHROME_PATH` (required), `BASE_URL`, `PORT_BASE`, `OUT_DIR` (screenshots), `SEED_BASE` (default `/var/tmp`; must not be
under `/tmp/` because server.py ignores `/tmp/` projects), `FONT_DIR` (an already-installed font directory, for example
`/mnt/c/Windows/Fonts` on WSL, which holds `malgun.ttf`; exposed to Chromium through a private fontconfig file, nothing is installed).
Exit code is non-zero when any check fails. It never touches ports other than its own and only stops processes it spawned.
Seed directories are left behind in `SEED_BASE/jev-ui-seed-*`; delete them yourself.

## What it covers

Seeded mode: projects `alpha` and `beta` (different agents, skills, MCP servers), plans in every status, failed and
fallback routing events (beta has an outage), a usage transcript, a `--control --control-key-stdin` server with the known key
`CONTROL_KEY` from `lib.mjs`, and fake agent processes (a copy of `sleep` named `claude`) inside and outside a registered
project. Checks: 1440/390/360 viewports (no horizontal page scroll, targets >= 36px, nothing past the right edge), console and
page errors, project tabs (roving tabindex, arrow/Home/End, URL hash and deep link), session expand by keyboard
(aria-expanded, Tab/Enter/Space, focus kept across the 3 s refresh), per-project isolation, health banner, usage bar equal to
`/api/status`, sticky usage bar, control API (404 read-only, 403 no/wrong key/foreign origin, refusal outside registered
projects), control UI (wrong key, inline confirm, cancel, focus, stop only of a registered fake process), Korean glyph
rasterisation (reports NOT VERIFIED when no scalable Korean font is visible).

Not covered: confirming a real "run" (would spawn the runner), Windows bridge, the legacy `/` page in control mode.

## Selectors

Lookups use `data-testid` when present and fall back to ARIA role/name. A redesign should expose:

| data-testid | element |
| --- | --- |
| `project-tab` | each project rail tab (`role=tab`, `aria-selected`, roving tabindex); the overview is also one |
| `tab-chat`, `tab-plan`, `tab-agents`, `tab-activity`, `tab-usage` | workspace tabs of the selected project |
| `plan-lane-<review-pending\|reviewed\|running\|done\|needs-revision\|failed\|other>` | plan board lanes |
| `composer`, `send-button`, `transcript`, `control-mode`, `health-pill`, `now-strip`, `agent-card` | chat and glance elements |
| `usage-bar` | the always-visible usage region (must contain today in/out/cache-read and last-5h out/calls) |
| `health-banner` | outage banner (`role=alert`, absent or hidden when healthy) |
| `session-toggle` | the button that expands a session (`aria-expanded`, `aria-controls`); `session-row` for the row |
| `plan-card` | one plan (title, status, verdict); `plan-run` / `plan-log` buttons (control mode only) |
| `process-row` | one process row containing its PID, with a `stop` button |
| `confirm-button`, `cancel-button` | the inline confirmation pair (name 확인/confirm, 취소/cancel) |
| `control-key-input` | the key field (also reachable by label "제어 키"/"control key") |

Numbers are matched as raw, with thousands separators, or abbreviated (`22k`, `1.2M`).
