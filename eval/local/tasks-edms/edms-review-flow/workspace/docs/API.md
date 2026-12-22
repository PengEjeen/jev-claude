# EDMS API (current version)

Base path `/api/`. JSON in and out. Authentication is the Django session cookie set by `POST /api/auth/login`.
CSRF tokens are not required. Errors always have the shape `{"detail": "<message>"}`.

* No valid session: `401`.
* A project resource whose project the current user is not a member of (or an unknown id): `404`.
* Invalid or malformed request body, or invalid query parameter: `400`.

Timestamps are ISO-8601 UTC strings. A "user" object is `{"id": int, "username": str, "name": str}`.

## Auth
* `POST /api/auth/login` body `{"username", "password"}` -> `200` user object (sets the session cookie); `401` for wrong credentials.
* `POST /api/auth/logout` -> `204`.
* `GET /api/auth/me` -> `200` user object, or `401`.

## Projects
* `GET /api/projects` -> projects the current user belongs to: `[{"id", "name", "role"}]`, ordered by id. `role` is `"member"` or `"reviewer"`.
* `GET /api/projects/{pid}/members` -> `[{"id", "username", "name", "role"}]` ordered by username.

## Documents
A document summary is `{"id", "number", "title", "author": user, "created_at", "updated_at"}`.
A document detail is a summary plus `"project_id"` and `"body"`.
`number` is `DOC-` followed by a 4-digit, zero-padded per-project sequence starting at 1 (`DOC-0001`).

* `GET /api/projects/{pid}/documents` -> array of summaries, ordered by id ascending.
* `POST /api/projects/{pid}/documents` body `{"title": str (1-200 chars, not blank), "body": str (optional, default "")}` -> `201` detail. Any member may create. The author is the current user.
* `GET /api/projects/{pid}/documents/{did}` -> detail. A document that belongs to another project is `404`.

## Data model (backend/edms/models.py)
`Project(name)`, `Membership(project, user, role)` (unique per project and user), `Document(project, number, title, body, author, created_at, updated_at)`; `updated_at` is set automatically on every save.
