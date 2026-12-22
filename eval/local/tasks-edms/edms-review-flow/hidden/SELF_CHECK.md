# Self-check status

No correct implementation existed when this was written. Throwaway fakes (outside the repo, scratchpad `ws/`): a ~140-line plain-Django
backend implementing prompt.md/API.md (with migrations 0001 and 0002) and a ~100-line React fake of the list, detail and dashboard screens.

## Verified against the fakes (all green with the fake correct implementation)
* All 5 backend files: 22 + 44 + 41 + 19 + 17 = 143 tests passed; the migration test ran (not skipped).
* All 3 frontend files: 9 + 18 + 7 = 34 tests passed against the real Django server started by the globalSetup (fresh sqlite, seed, cookie jar).
* `python3 hidden/score.py` full run: 100.0, exit 0, no leftover server process; `--only` subsets; a file with an import error scored 0 for that area only
  (status collect_error, exit 1), other areas unaffected.
* Mutation checks on the fake backend: removing the transaction -> the 3 atomicity tests fail; no reviewer check -> 11 tests fail; wrong tie-break -> the tie test fails.
* First frontend run against an App missing the screens: all tests fail cleanly, no crash, vitest json parsed (score 0 for those parts).

## Not verified / known limits
* Never run against a real agent implementation, the real starting repo (not present yet when this was written), its real package.json / vitest version
  (fakes used vitest 5.1.2, jsdom, @testing-library/react + user-event; the real lockfile may differ), or its pytest.ini (`addopts` is overridden to empty).
* Case-insensitive search cannot be mutation-tested on SQLite (LIKE is already case-insensitive for ASCII); the test still protects Python-side filtering.
* Assumptions beyond the letter of prompt.md, kept deliberately weak: whitespace-only `q` = not given (implied by "trimmed, empty = not given");
  `%` and `_` in `q` are literal; `status=` values are case-sensitive; invalid `reviewer_id` bodies (missing, string, null, 0, -1) are 400; the reject reason
  missing is 400; approve with body `{}` is allowed; ids in request bodies are JSON ints.
* Atomicity test relies on a failing INSERT producing a 5xx and a rolled back status; an implementation that swallows the error and answers 4xx would fail it.
* The frontend tests find controls only by the labels and test ids in prompt.md section E; reviewer options are matched by the user's `name` (seeded as first_name / name);
  the unit that logs in is the app's session cookie, so an app that needs a login screen first would fail.
* Frontend tests assume the app reads `window.location.pathname` on render and does not navigate on link clicks (they never click links).
* Frontend failures are injected by the fetch wrapper (network error for matching paths), not by killing the server.
* Time: a completely non-working frontend costs about 10 s per test (waits) so a worst-case run is a few minutes; the default overall budget is 19 min.

## Run against a real reference implementation (reference/ overlay)
Reference scores 100.0 / all_required_passed true twice in a row (177/177: 22+44+41+19+17 backend, 9+18+7 frontend), score.py wall time 66-76 s (npm ci excluded).
Starting repo (untouched workspace): 11.3 / 100 (21/143 backend tests pass: compat 13/17, permissions 8/44 are 401/404 cases that already hold; frontend 0 because
`hidden/backend_support/seed.py` needs `Document.status` / `Document.reviewer`, so the vitest globalSetup fails and all three frontend files report collect_error).

Changes to hidden/ made during this run:
* `frontend_tests/list.test.tsx`, test "has a Reviewer select": added a `waitFor` before reading the select options. The reviewer list comes from a second request
  (`/members`) that may legitimately arrive after the first document page; the test read the options right after the rows appeared (race, failed on the first reference run).
