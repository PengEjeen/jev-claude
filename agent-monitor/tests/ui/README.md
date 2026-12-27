# Unified UI smoke test (real browser)

The UI served at `/` and `/dashboard` is one full-screen island map (`#/overview`): one island per project and a 3-hour strip.
Clicking an island opens a side panel (`#/<slug>/chat`); the other tabs (`tab-plan`, `tab-agents`, `tab-activity`, `tab-usage`)
sit behind the panel's `panel-more` control. Usage, health, control key, automation and theme are in the `menu-button` bar, and
warnings behind the `alert-button` mark. The legacy pages stay at `/legacy` and `/dashboard-old`.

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
SECTIONS='^map' PORT_BASE=8820 node tests/ui/smoke.mjs     # only sections matching the regex; parts can run at the same time on ports 20+ apart, except `^control`: its fake agent processes show up in the others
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
page errors, islands (keyboard, open, Escape/close with focus return), workspace tabs (roving tabindex, arrow/Home/End, URL hash
and deep link), the map with 21 projects, very long names and a missing `work` field (rewritten `/api/status`), stable islands
across refreshes, the 3-hour strip, ChatGPT bridge/boat/none/unknown (rewritten `/api/control` state), session expand by keyboard
(aria-expanded, Tab/Enter/Space, focus kept across the 3 s refresh), per-project isolation, health banner, usage bar equal to
`/api/status`, sticky usage bar, control API (404 read-only, 403 no/wrong key/foreign origin, refusal outside registered
projects), control UI (wrong key, inline confirm, cancel, focus, stop only of a registered fake process), Korean glyph
rasterisation (reports NOT VERIFIED when no scalable Korean font is visible).

Not covered: confirming a real "run" (would spawn the runner), Windows bridge, the legacy `/` page in control mode.

## Selectors

Lookups use `data-testid` when present and fall back to ARIA role/name. A redesign should expose:

| data-testid | element |
| --- | --- |
| `project-tab` | each project island (`role=button`, `data-slug`, `data-state`, `aria-label` starting with the project name) |
| `panel-more`, `panel-close` | side panel: show the other tabs, close |
| `menu-button`, `alert-button` | the menu bar and the warning list |
| `timeline-row`, `timeline-bar` | the 3-hour strip |
| `tab-chat`, `tab-plan`, `tab-agents`, `tab-activity`, `tab-usage` | workspace tabs of the selected project |
| `plan-lane-<review-pending\|reviewed\|running\|done\|needs-revision\|failed\|other>` | plan board lanes |
| `composer`, `send-button`, `transcript`, `control-mode`, `health-pill`, `agent-card` | chat and glance elements |
| `usage-bar` | the usage region in the menu bar (must contain today in/out/cache-read and last-5h out/calls) |
| `health-banner` | outage lines inside the warning list (`role=alert`, hidden when healthy) |
| `session-toggle` | the button that expands a session (`aria-expanded`, `aria-controls`); `session-row` for the row |
| `plan-card` | one plan (title, status, verdict); `plan-run` / `plan-log` buttons (control mode only) |
| `process-row` | one process row containing its PID, with a `stop` button |
| `confirm-button`, `cancel-button` | the inline confirmation pair (name 확인/confirm, 취소/cancel) |
| `control-key-input` | the key field (also reachable by label "제어 키"/"control key") |

Numbers are matched as raw, with thousands separators, or abbreviated (`22k`, `1.2M`).
