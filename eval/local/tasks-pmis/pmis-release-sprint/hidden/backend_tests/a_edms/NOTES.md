# Ticket A hidden tests (EDMS bulk download)

Files: conftest.py (self-contained helpers, base models only), test_core.py (14 tests, 10 pts), test_perms.py (32 incl. 15 parametrized 400 cases, 5 pts),
test_integrity.py (11, 5 pts); frontend: ../../frontend_tests/a_edms.test.tsx (11 tests, 5 pts).

## Cases
- core: selected ids -> zip names+bytes; headers (type, `documents-<pid>.zip` per project); entries at root; non-ASCII name; all:true (only own project);
  collision renaming in id order regardless of request order; 3 and 4 duplicates; name without extension; mixed groups; unselected same-name doc does not
  force rename; renamed name already taken stays unique; single download, list and detail unchanged.
- perms: 401 (also over 404/400); non-member 404 (ids and all); unknown project 404; member and manager both 200; unknown id 404; foreign-project id 404 (user in
  both projects, no zip bytes); missing file 409 naming DOC number (ids and all); other project's missing file irrelevant; 400 matrix (both keys, {}, [], dups,
  201 ids, string/float/null/list elements, ids not list, ids null, all:false, all:"yes", unrelated key, top-level list, invalid JSON, empty body); exactly 200 ids
  pass validation; order 404>400, 400>404, 400>409, 404>409.
- integrity: db rows and media tree unchanged after success and after 401/404/400/409; entries byte-equal to stored files (empty, binary, 300 KB random, CRLF);
  duplicates keep own bytes; isolation between two projects with same names/numbers; missing file in one project does not leak; repeated calls identical, errors in
  between harmless; restored file works again; 50 selected; 50 same-name -> `same.txt`..`same (50).txt`; 200 selected.
- frontend: labels/checkboxes, `0 selected` + disabled button, select/deselect counts, Select all on/off and after partial selection, success path (ids in body,
  `Preparing…` disabled while pending, `role=status` text, ZIP blob read from createObjectURL, no extra GET /download), Select all download, member (bob),
  server error detail in `role=alert` with selection kept and retry, network failure, single download link on document page.

## Assumptions beyond the letter (weak)
- 400 for: `{"all": false}`, `{"all": "yes"}`, unrelated key, top-level JSON list, invalid JSON, empty body (spec: "anything else is 400").
- Unique names after renaming: only uniqueness, byte set, and that the lowest id keeps the plain name are asserted when `a (2).txt` pre-exists.
- Success DB/media check assumes the implementation writes no leftover files under MEDIA_ROOT.
- Frontend: file hand-off is a Blob through URL.createObjectURL (+ anchor click); header at 0 selection reads `0 selected` and `Download selected (0)`;
  success test uses N=2 and 4 only (no pluralisation assumption); Select all with all:true or the full id list are both accepted.
- A route declared after `/documents/{did}` is shadowed (405) in this router: implementers must register bulk-download before the detail route.
- Server error in the UI test is injected by wrapping the session fetch (409 + detail once); real error paths are backend tests.

## Self-check (done)
Throwaway fake backend (workspace backend + bulk view) in scratchpad/pmis-a-check: 14/32/11 green. Mutations: reversed collision order -> 4+1 fail, no 409 -> 2+3 fail,
foreign docs not rejected -> 3+2 fail. Frontend: run for real (npm ci, real runserver via the shared globalSetup, tiny fake bulk UI in DocumentList): 11/11 green;
mutation "selection cleared on error" -> 2 fail. Not run: against a real candidate implementation.
