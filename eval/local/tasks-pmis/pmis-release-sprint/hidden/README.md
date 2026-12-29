# pmis-release-sprint hidden grading

Not shown to the agent. Copy the contents of this `hidden/` folder onto the root of the finished workspace (so
`<root>/score.py`, `<root>/backend_tests/`, `<root>/frontend_tests/`, `<root>/backend_support/` exist), then from the root:

    python3 score.py                 # all tickets; exit 0 only if every scored test passed and regression (if present) passed
    python3 score.py --only a,c      # ticket subset (a edms, b schedule, c safety, d meetings)
    options: --timeout 240 (per backend file) --fe-timeout 240 (per frontend file) --budget 1440 (overall seconds)

If the hidden folder is not at the root, set `PMIS_HIDDEN_DIR` to it (score.py and the vitest global setup read it).

Output: a table and one line `PMIS_SCORE {json}` (per-ticket and per-file points, `total` 0-100 with one decimal,
`passed`/`tests`, `all_required_passed`, `regression`, `own_tests`, `seconds`, `logs`).

## Areas and weights (25 per ticket, 100 total)
| File | Pts | Content |
|---|---|---|
| backend_tests/<ticket>/test_core.py | 10 | core backend logic |
| backend_tests/<ticket>/test_perms.py | 5 | permissions and error handling |
| backend_tests/<ticket>/test_integrity.py | 5 | API integration and data integrity |
| frontend_tests/<ticket>.test.tsx | 5 | UI behaviour against the real backend |

Tickets: a_edms, b_schedule, c_safety, d_meetings. Points of a file = weight * passed/total of its tests (skipped tests are
not counted). A file that fails to collect, is missing or times out scores 0 for that file only.

## How it runs
* Backend: per file `env -u PYTHONPATH python3 -m pytest -c backend/pytest.ini --rootdir backend -o addopts= --junitxml=... <file>`
  in `backend/`, with `EDMS_MEDIA_ROOT` set to a temp dir. Each file in its own process group with a timeout.
* Frontend: `npm ci --prefer-offline --no-audit --no-fund` if `frontend/node_modules` is missing (failure = frontend files 0);
  `frontend_tests/` is copied to `frontend/__hidden_fe__/` (removed afterwards); each file runs via `vitest run`. The global setup
  migrates a fresh temp SQLite DB through `backend_support/hidden_settings.py` (DB name, media root and ALLOWED_HOSTS overridden),
  runs `manage.py seed_pmis`, dumps ids (`seed_facts.py`), starts `runserver 127.0.0.1:<free port> --noreload` in its own process
  group and kills the group at teardown. `support.tsx` exports `Session`, `openAs`, `settle(session)` (wait until requests are done), `apiAs(username)` (cookie-jar client:
  get/post/patch/put/delete(path, body | FormData) -> {status, headers, json, text, bytes}), `baseData` (seed facts: users
  alice/bob/carol/dave/erin, password pass1234; Apollo id 1: alice manager, bob/carol/dave members; Borealis id 2: erin manager,
  carol/dave members) and the EDMS helpers (`seeText`, `waitRows`, `pick`, ...). The fetch wrapper maps `/api/...` to the server,
  keeps cookies, converts FormData to multipart, strips AbortSignal.

## Non-scored checks
* `regression_backend/` (optional, next to score.py): the starting repo's original visible backend tests (copy `backend/conftest.py` with them, they need its fixtures); run as one pytest
  process; reported as `regression` (ok/failed/timeout/absent). A failing regression makes the exit code 1 but never changes points.
* The agent's own tests (`backend/*/tests`) are run once and reported as `own_tests` (information only).
