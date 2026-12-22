# Ticket B hidden tests: notes

Run (workspace root, hidden dir at <root>/hidden): `env -u PYTHONPATH python3 -m pytest -c backend/pytest.ini --rootdir backend -p no:cacheprovider -o addopts= hidden/backend_tests/b_schedule/<file>`
Frontend: hidden/frontend_tests/b_schedule.test.tsx (shared support/globalSetup, real backend).

## Cases
- test_core.py (80 pytest cases, 10 pts): preview create / update / mixed rows (line, fields, action, errors) and summary; valid boundaries
  (code 30, name 200, progress 0/100/57, leap day, same-day dates); 24 invalid cell cases (empty/blank/31/201 chars, bad dates incl. 2024-02-30,
  2023-02-29, other formats, end before start, progress 101/-1/abc/empty/5.5/1000) each needing an error row naming the column;
  one message per problem (2 and 3 faults); existing code with invalid values is error; duplicate rule (first valid, later errors,
  duplicate of an existing code, duplicate after trimming, duplicate plus other fault); header 400 matrix (9 variants x preview/import);
  empty and header-only file 400; BOM; trimming (preview + stored); CRLF / no trailing newline; quoted comma + Korean name;
  import created/updated counts and stored values; matches preview; list endpoint shows result; import 400 body equals preview rows.
- test_perms.py (19 cases, 5 pts): 401 (also for unknown project), non-member 404, unknown project 404, member 403 (nothing saved),
  manager of one project but member/outsider of another, manager allowed, order 401>404>403>400, other project's codes irrelevant,
  URL project decides.
- test_integrity.py (11 cases, 5 pts): one bad row among 52 (middle) and last-row-bad roll back including updates; duplicate error
  blocks import; preview writes nothing (3 file kinds); isolation with the same codes in two projects; update keeps ids and untouched rows;
  re-import idempotent; list endpoint matches; 500-row file (preview, import, re-import); 500 rows with 1 error rolls back; a failed import
  does not block the next.
- frontend b_schedule.test.tsx (7 cases, 5 pts): panel opens, label `CSV file`, Preview, Confirm disabled before preview; New/Update rows and summary
  `N new, M updates, K errors`, nothing saved; Confirm saves, `Imported N created, M updated`, list reloads, preview closed; Error rows show
  the server messages and Confirm stays disabled; replacing the file re-enables Confirm; wrong header shows the server detail in role=alert;
  member (bob) sees the server 403 detail and nothing is saved.

## Assumptions beyond the written spec (weak spots, mind when scoring)
- Row values of error rows are not asserted (only line, action, errors). Valid rows must return `progress` as an int and trimmed strings.
- A blank/empty `progress` and `5.5` count as "not an integer" errors; non-ISO dates (2024/03/01, 01-03-2024, with time) are errors; header match is case-sensitive.
- CRLF line endings, no trailing newline and quoted fields with commas are expected to parse (standard CSV).
- Duplicate check compares trimmed codes, case-sensitively (case variants are not tested).
- A project member's panel still shows the Import CSV button (the spec does not hide it); the member test needs it. Confirm may be absent or disabled before a preview.
- Frontend: status words New/Update/Error are matched as substrings of the row text (test data never contains them); summary and `Imported ...` text are
  matched per element as whole word sequences (support `seeText`).
- Rows missing cells, a missing `file` field and non-UTF-8 files are deliberately untested (unspecified).

## Self-check done
- Backend: against a throwaway implementation in a scratch Django project (copy of the workspace backend + import views): 110 passed.
  Mutations: no rollback (partial save before 400) -> 6 failed; duplicate flagged on the first occurrence -> 5 failed; member allowed -> 7 failed.
- Frontend: tsc --noEmit clean and all 7 tests green with a stub schedule page and the shared support/globalSetup/config against the same fake backend.
  Not run against the real agent solution or the real frontend (not written yet).
