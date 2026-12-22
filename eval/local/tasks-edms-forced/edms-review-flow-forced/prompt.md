This repository is a small document management web app (Django 5 + Django Ninja backend in `backend/`, React + TypeScript + Vite frontend in `frontend/`). Users log in, belong to projects with a role, and register and read documents. `docs/API.md` describes the existing API; `README.md` says how to run the backend, the frontend and the existing tests. Add a document review and approval flow, covering the backend and the frontend. Everything below is an exact contract (paths, JSON keys, status codes, labels); anything not listed is your choice. Keep the existing tests passing and keep the existing public API responses compatible (new fields may be added). Do not use hard-coded responses or mock data in the frontend: it must call the real backend API. Add tests of your own if you like.

Frontend dependencies are installed with `npm ci` in `frontend/` (the lockfile is provided). Backend tests run with `cd backend && python3 -m pytest -q`.

## A. Review workflow (backend)
`Document` gets a `status` field (`draft`, `in_review`, `approved`, `rejected`; existing documents become `draft`) and a nullable `reviewer` (a user). Write the database migration (the existing initial migration is `0001_initial`).

* `POST /api/projects/{pid}/documents/{did}/request-review` body `{"reviewer_id": int}` -> `200` document detail. Allowed from `draft` or `rejected`; the document becomes `in_review` with that reviewer. Only the author may call it.
* `POST /api/projects/{pid}/documents/{did}/approve` body `{"comment": str}` (optional) -> `200` detail with status `approved`. Only the assigned reviewer, only while `in_review`.
* `POST /api/projects/{pid}/documents/{did}/reject` body `{"reason": str}` (required, not blank after trimming) -> `200` detail with status `rejected`. Only the assigned reviewer, only while `in_review`.
* A rejected document can be sent to review again by its author (possibly with another reviewer). An approved document can never be approved or rejected again, and a document that is already `in_review` cannot be requested again.
* A status change that is not allowed from the current status (including a duplicate request) is `409`.
* Every status change and its history row (see D) are written atomically: both or neither.

Document summaries and details gain `"status"` and `"reviewer"` (a user object, or `null` when there is none). The reviewer stays on the document after approval or rejection.

## B. Permissions
* Only members of a project can see its documents, history and dashboard; anyone else gets `404` (also for unknown ids).
* Only the author can request a review. A member who is not the author gets `403`.
* The reviewer must be a member of the project with role `reviewer`, and cannot be the author. An invalid reviewer (not a member, wrong role, the author, unknown id) is `400`.
* Only the assigned reviewer can approve or reject; any other member (including the author) gets `403`.
* Order of checks when a request has several faults: `401`, then `404`, then `403`. Requests that combine other faults are not graded.

## C. Document list (`GET /api/projects/{pid}/documents`)
The response stays a JSON array of document summaries. New optional query parameters, all combinable (AND):
* `q`: case-insensitive substring match against the document number or the title; leading and trailing whitespace of `q` is ignored; an empty value means "not given".
* `status`: one of the four statuses; anything else is `400`.
* `reviewer_id`: integer; documents assigned to that reviewer. Not an integer is `400`.
* `awaiting_my_review`: `true` returns only `in_review` documents whose reviewer is the current user.
* `page` (default 1) and `page_size` (default 20): both positive integers, otherwise `400`; a `page_size` above 100 is also `400`. A page past the last one is an empty array.
* Order (also without any parameter): `updated_at` descending, ties by `id` descending. `updated_at` changes whenever a document changes, including every status change.
* The response header `X-Total-Count` holds the number of documents matching the filters (not only the page). It is sent on every response of this endpoint.

## D. History and dashboard
* `GET /api/projects/{pid}/documents/{did}/history` -> array ordered by `id` ascending: `{"id", "document_id", "actor": user, "from_status", "to_status", "reason", "created_at"}`. Request: `reason` is `""`. Approve: `reason` is the comment (or `""`). Reject: `reason` is the rejection reason (trimmed). A newly created document has no history.
* `GET /api/projects/{pid}/dashboard` -> `{"total", "draft", "in_review", "approved", "rejected", "awaiting_my_review"}`, all integers, counting only that project's documents; `awaiting_my_review` counts `in_review` documents whose reviewer is the current user.

## E. Frontend
Routes: `/projects/:pid` (document list, exists), `/projects/:pid/documents/:did` (detail, exists), new `/projects/:pid/dashboard`. The app is `src/App.tsx` (default export, uses the browser URL). Use accessible labels exactly as written. Status labels: `Draft`, `In review`, `Approved`, `Rejected`.

Document list:
* A table with column headers `Number`, `Title`, `Status`, `Author`, `Reviewer`; each document is a row with `data-testid="document-row"`; the title is a link to the detail page; a document without reviewer shows `—` in the Reviewer column.
* A text input labelled `Search`; a select labelled `Status` (first option `All` with value `""`, then the four statuses with values `draft`, `in_review`, `approved`, `rejected`); a select labelled `Reviewer` (first option `All`, then the project's reviewers); a checkbox labelled `Assigned to me`. Changing a control reloads the list from the API with the matching query parameters (typing may be debounced).
* The list requests `page_size=10`. Buttons `Previous` and `Next` (disabled at the first and last page), the text `Page N of M` and the text `N documents` (from `X-Total-Count`).
* While loading: the text `Loading…`. No result: `No documents found`. Request failure: `Failed to load documents` and a button `Retry`.
* A link `Dashboard` to the dashboard route.

Document detail:
* The status label in an element with `data-testid="doc-status"`; the review history, one element with `data-testid="history-item"` per entry, each showing the actor's name, the from and to status labels and the reason.
* Buttons `Request review`, `Approve`, `Reject`. They are always rendered; `Request review` is enabled only for the author while the status is `draft` or `rejected`; `Approve` and `Reject` only for the assigned reviewer while `in_review`.
* A select labelled `Reviewer` (the project's members with role `reviewer`, except the current user) used by `Request review`; a textarea labelled `Reason` used by `Reject` (and as the optional comment of `Approve`). `Reject` with an empty reason shows `Reason is required` and sends no request.
* After a successful action the detail and the history are reloaded and shown. A failed action shows its server `detail` message in an element with `role="alert"`.

Dashboard:
* Elements `data-testid="count-total"`, `count-draft`, `count-in_review`, `count-approved`, `count-rejected`, `count-awaiting_my_review`, each containing only the number; a heading `Dashboard`; `Loading…` while loading and `Failed to load dashboard` on failure.

## F. Compatibility
Existing users, projects, memberships and documents must survive the migration, with existing documents in status `draft` and no reviewer. The existing endpoints keep their response shapes (with the added fields) and the existing screens keep working.

## How to work (required)
Split this job into independent pieces and run the pieces in parallel with several workers started in the same message (use your subagent or workflow tools for this; at least 3 pieces running at the same time). Choose the pieces yourself, for example the backend core (models, migration, transitions, permissions), the list query, the history and dashboard endpoints, and the three frontend screens. Give every piece its own files so that no two workers ever edit the same file; put anything shared (route registration, exports, shared types) in one place that you write yourself after the workers finish. Where a piece needs another piece's result, run it after that piece. Finish with one check of the whole result.
