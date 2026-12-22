# edms-review-flow hidden grading tests

Not shown to the agent. Copy this `hidden/` folder onto the finished workspace (so it sits at `<workspace>/hidden/`),
then from the workspace root:

    python3 hidden/score.py                 # all areas, exit 0 only if every test passed
    python3 hidden/score.py --only workflow,frontend_list   # subset (areas: workflow permissions list_query history_dashboard compat frontend_list frontend_detail frontend_dashboard)
    options: --timeout 240 (per backend file) --fe-timeout 300 (per frontend file) --budget 1140 (overall seconds)

It prints a table and one line `EDMS_SCORE {json}` (per-area points, `total` 0-100 with one decimal, passed/tests,
`all_required_passed`, log directory). Exit 0 = every test of every area passed; the 100-point score is read from the line.
With `--only`, `all_required_passed` refers to the selected areas only.

## How it runs
* Backend: per area one `python3 -m pytest -c pytest.ini --rootdir . -o addopts= <hidden/backend_tests/test_area_X.py>` in
  `backend/` (`env -u PYTHONPATH`, junit xml parsed). `hidden/backend_tests` is not `tests/`, so the agent's own tests are not
  replaced. Skipped tests are excluded from the total. A collection error / timeout scores 0 for that area only.
* Frontend: `npm ci --prefer-offline --no-audit --no-fund` if `frontend/node_modules` is missing (failure = frontend 0, no crash),
  `hidden/frontend_tests` is copied to `frontend/__hidden_fe__/` (removed afterwards) and each file runs in its own
  `vitest run --config __hidden_fe__/vitest.hidden.config.ts` process (json reporter). The vitest globalSetup runs
  `manage.py migrate`, `hidden/backend_support/seed.py` and `manage.py runserver 127.0.0.1:<free port> --noreload` against a
  fresh temp SQLite file (settings module `hidden_settings`, which imports `config.settings` and overrides the DB name and
  ALLOWED_HOSTS) in its own process group, killed at teardown. The tests replace `fetch` with a wrapper that maps `/api/...` to
  that server, keeps a cookie jar per simulated browser and logs requests.
  The standalone vitest config sets jsdom, the setup file (jest-dom, cleanup) and `esbuild.jsx: automatic`; it does not use the
  agent's vite config. Needs `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`,
  `@testing-library/user-event` in the starting package.json.

## Areas, weights and cases (counts are test IDs, parametrized cases count one each)
| Area | Pts | Tests | Mandatory cases covered |
|---|---|---|---|
| workflow | 25 | 22 | request / approve (with and without comment) / reject / re-request (same and other reviewer) / full cycle; duplicate request 409; second approve 409; reject after approve 409; request on approved 409; approve/reject on rejected 409; reject twice 409; blank / whitespace / missing reason 400; reviewer kept after decision; updated_at changes on each change; failed requests change nothing |
| permissions | 20 | 44 | non-author 403 (member, reviewer, other reviewer); reviewer role / membership / self / unknown id / malformed 400; only assigned reviewer approves/rejects (author, member, other reviewer, reviewer-role author 403); previous reviewer loses rights; outsider and no-membership 404 on list, detail, history, dashboard, request, approve, reject; 404 over 403; document of another project 404 via own project; unknown project/document 404; 401 on everything, 401 before 404 |
| list_query | 15 | 41 | order updated_at desc, equal-timestamp id desc (forced with queryset update), status change moves to top; q on title/number, case-insensitive, trimmed, empty, substring, literal % and _, no match; status filter x4, invalid status 400; reviewer_id filter, non-integer 400; awaiting_my_review; combined filters; pagination, page past end, defaults (20), 100 max, invalid page/page_size 400; X-Total-Count on every 200 response and with filters; project isolation |
| history_dashboard | 15 | 19 | empty history; row shape; actor / from / to / reason for request, approve (comment or empty), reject (trimmed); ordering and consistency over a full cycle; failed requests leave no rows; per-document and per-project isolation; atomicity (history INSERT forced to fail via `connection.execute_wrapper`, status must not change) x3; dashboard zero state, all counts, awaiting per user, updates after transitions, cross-project isolation, agreement with list totals |
| compat | 10 | 17 | login / me / logout, projects, members shapes; ORM-created legacy document reads as draft/null; list and detail old keys present; create document 201 / numbering / validation; created document enters the review flow; `makemigrations --check`; real data migration test (rows created at `0001_initial`, migrated forward, read as draft/null through the API) |
| frontend | 15 | 34 | list (9 tests, 5 pts), detail (18 tests incl. the 10-row button matrix, 5 pts), dashboard (7 tests, 5 pts) |

Frontend cases: list columns/rows/link/dash/Dashboard link, page_size=10 + Previous/Next + `Page N of M` + `N documents`, search,
status select values, reviewer select, Assigned to me, combined filters, `No documents found`, `Loading…`, `Failed to load documents` + Retry;
detail buttons by user/status, reviewer options, history items, request-review flow (real POST body), `Reason is required` with no request,
reject and approve flows refreshing status and history, `role="alert"` with the real 409 detail; dashboard counts, per-user awaiting count,
project isolation, loading, failure, change visible after reload.

Seed users (password `pw`): alice (author, member), bob and carol (reviewers), dave (member), erin (other project). Projects Alpha (25 docs, list),
Beta (7 docs, dashboard), Gamma (detail actions), Delta.
