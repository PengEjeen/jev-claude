# Ticket C (safety corrective actions) hidden tests

Counts (parametrized cases counted): test_core.py 36, test_perms.py 17, test_integrity.py 8, frontend/c_safety.test.tsx 25.
Data is built with the Django ORM from base models only (conftest.py `World`: Apollo alice manager + bob/carol/dave, Borealis erin manager + carol/dave, frank in no project; 6 Apollo findings, 3 Borealis findings). Login goes through POST /api/auth/login. Dates are relative to UTC today; tests skip within ~1 minute of UTC midnight.

## test_core.py (10 pts)
Object shape on create; reassign keeps id; reassign while in_progress keeps status; invalid PUT bodies 400; allowed transitions (open>in_progress, in_progress>done, open>done); forbidden matrix (repeat, backwards, leaving done) 409 and unchanged state and history; done needs non-blank note (empty, spaces, missing, bogus status 400); completion_note/completed_at only after done; reassign after done 409; history content per rule (create, status change, reassignment text, actors, id order); overdue (past, today, future, done never, reassign clears); list shape/empty/order (due_date then id); each filter, combinations, invalid status/assignee_id 400, q case-insensitive and trimmed; summary empty, counts, by_assignee (ordered by username, not id; per-assignee overdue), summary after changes.

## test_perms.py (5 pts)
401 on all five endpoints (also unknown project); non-member and other-project manager 404 on all; unknown project/finding 404; finding of another project 404; member PUT 403 (and nothing changes); manager PUT ok; assignee, other member, manager on status; old assignee loses and new gains rights; no action -> 404 on status (before role check); every member reads; assignee must be member (other project, no project, unknown) 400; check order 404>403>400>409.

## test_integrity.py (5 pts)
Summary equals list/filters for the same data; history count equals accepted changes (rejected attempts add none); two-project isolation including a user in both; per-project by_assignee for a shared user; foreign assignee rejected without side effects; reassign after done leaves list/history/summary identical; actions of finding A never leak into B; 12-step mixed operation sequence checked against a model.

## Frontend (5 pts)
Needs the shared globalSetup/support (apiAs, openAs, baseData, seed, pick, optionTexts, seeText, hasText). Creates 9 findings through the API and assigns them with apiAs('alice'). Covers panel controls per role, Assign through the UI (request body checked), reassignment in history, Start / Complete availability per role and state, "Note is required" with no request sent, completing with a note, done state, stale-state 409 shown in role=alert, board counts vs server summary, rows content and Overdue marker, ordering, Status/Assignee/Overdue only/Search filters and a combination, empty state (Borealis), Loading text, failure text with Retry.

## Assumptions beyond the spec (weak)
1. PUT accepts a due_date in the past (needed to produce an overdue action deterministically); an implementation that rejects past dates would fail many tests.
2. A member sending a well-formed but semantically invalid PUT (unknown assignee) must get 403 not 400. A schema-malformed body (bad date type) is NOT asserted to be 403, because many frameworks validate first.
3. Status endpoint response body is not checked (spec silent); state is read through the list endpoint.
4. Posting status `open` (not an allowed request value) may be 400 or 409; both accepted.
5. in_progress with a note: note goes to the history entry and completion_note stays "".
6. Reassignment with unchanged values is not tested (history rule ambiguous). `status=` empty string is not asserted.
7. done note is compared without surrounding whitespace (tests send trimmed notes).
8. by_assignee.total counts all of the assignee's actions (including done).
9. Frontend: option values of the Assignee select are user ids (or option text contains the username); status text matched as whole words (Open / In progress / Done); the board's filters may be server or client side (only resulting rows are compared with the API); rows of the board contain the finding number, description, assignee username or name, ISO due date. The Assign button is only checked disabled for a plain member; an action in done state is not checked for Assign.

## Self-check
Throwaway fake ticket C in a scratch Django project (copy of the workspace backend plus minimal action endpoints): 61/61 backend tests green. Mutations: assignee may reassign -> test_member_cannot_put fails; done->in_progress allowed -> 4 tests fail; overdue counts done -> 5 tests fail. Each backend file also collects and passes alone.
Frontend: tsc --noEmit clean and vitest collects 25 tests against the shared support.tsx with a stub App; NOT run against a real UI/backend (no finished frontend existed), so selectors and timing are unverified.

## Reference run changes (by the reference implementation worker)
1. frontend_tests/c_safety.test.tsx: row text is now taken cell by cell joined with a space (`rtext`). Reason (real test defect): a plain `<table>` row's `textContent` concatenates the cells without separators ("bobOpenOverdue"), so the whole-word checks for Open / Done / Overdue failed against the stock `Table` component of the starting UI kit, i.e. against the most natural implementation. 3 tests (rows content, Status filter, Overdue only) were affected.
2. Backend: no change. `GET .../action/history` for a finding without an action returns `200 []` in the reference (test_history_empty_for_finding_without_action requires it; the spec only says "no action is 404" for the status endpoint).
