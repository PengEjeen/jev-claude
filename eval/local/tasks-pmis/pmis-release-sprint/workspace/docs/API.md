# PMIS API (current version)

Base path `/api/`. JSON in and out (except the document upload, which is multipart, and the download, which is a file). Authentication is the Django session cookie set by `POST /api/auth/login`. CSRF tokens are not required.
Errors always have the shape `{"detail": "<message>"}`.

* No valid session: `401`.
* A project the user is not a member of, an unknown project id, or an unknown resource id within a project (also an id that belongs to another project): `404`.
* A role problem inside a project: `403`. Roles are `member` and `manager`; every endpoint below is open to any member.
* Invalid or malformed request body, missing required field, or invalid query parameter: `400`.
* State conflict: `409`.

Dates are `YYYY-MM-DD`. Timestamps are ISO-8601 UTC strings ending in `Z`. A "user" object is `{"id": int, "username": str, "name": str}`. List endpoints return JSON arrays. Project-scoped resources live under `/api/projects/{pid}/...`.

## Auth
* `POST /api/auth/login` body `{"username": "alice", "password": "pass1234"}` -> `200` `{"id": 1, "username": "alice", "name": "Alice"}` (sets the session cookie); `401` for wrong credentials.
* `POST /api/auth/logout` -> `204`.
* `GET /api/auth/me` -> `200` user object, or `401`.

## Projects
* `GET /api/projects` -> projects the current user belongs to, ordered by id: `[{"id": 1, "name": "Apollo", "role": "manager"}]`. `role` is `"member"` or `"manager"`.
* `GET /api/projects/{pid}/members` -> `[{"id": 1, "username": "alice", "name": "Alice", "role": "manager"}]` ordered by username.

## EDMS documents
Summary: `{"id": 1, "number": "DOC-0001", "title": "Launch plan", "original_name": "launch-plan.txt", "author": user, "created_at": "...", "updated_at": "..."}`. Detail: the summary plus `"project_id": 1` and `"body": "..."`. `number` is `DOC-` plus a per-project, zero-padded 4-digit sequence starting at 1. Different documents may share the same `original_name`.

* `GET /api/projects/{pid}/documents` -> array of summaries ordered by id ascending.
* `POST /api/projects/{pid}/documents` multipart form fields `title` (1-200 chars, not blank), `body` (optional), `file` (required) -> `201` detail. The author is the current user; `original_name` is the uploaded file name. Missing file/title or blank title: `400`.
* `GET /api/projects/{pid}/documents/{did}` -> detail.
* `GET /api/projects/{pid}/documents/{did}/download` -> `200` the stored file bytes with `Content-Disposition: attachment; filename="<original_name>"`. If the stored file is missing: `404` `{"detail": "File is missing"}`.

Files are stored with a Django `FileField` (`upload_to="documents/%Y/%m"`) under `MEDIA_ROOT`.

## Schedule activities
Activity: `{"id": 1, "project_id": 1, "code": "A-100", "name": "Site mobilization", "start_date": "2026-03-02", "end_date": "2026-03-20", "progress": 100}`. `code` is unique per project.

* `GET /api/projects/{pid}/activities` -> array ordered by `code` ascending.
* `POST /api/projects/{pid}/activities` body `{"code": str, "name": str, "start_date": date, "end_date": date, "progress": int 0-100 (optional, default 0)}` -> `201` activity. `400` for blank code/name, bad or missing dates, `end_date` before `start_date`, progress outside 0-100. `409` if the code already exists in the project.
* `GET /api/projects/{pid}/activities/{aid}` -> activity.
* `PATCH /api/projects/{pid}/activities/{aid}` body with any of `name`, `start_date`, `end_date`, `progress` -> `200` activity. The `code` cannot be changed. Same `400` rules as create.

## Safety inspections and findings
Inspection: `{"id": 1, "project_id": 1, "title": "Site walk", "inspected_on": "2026-03-06", "inspector": user, "created_at": "..."}`.
Finding: `{"id": 1, "project_id": 1, "inspection_id": 1, "number": "FND-0001", "description": "Loose cables", "severity": "low", "created_at": "..."}`. `severity` is `low`, `medium` or `high`; `number` is `FND-` plus a per-project 4-digit sequence.

* `GET /api/projects/{pid}/inspections` -> array ordered by `inspected_on` descending, then id descending.
* `POST /api/projects/{pid}/inspections` body `{"title": str (1-200, not blank), "inspected_on": date}` -> `201` inspection; the inspector is the current user.
* `GET /api/projects/{pid}/inspections/{iid}` -> inspection.
* `GET /api/projects/{pid}/findings` -> array ordered by id ascending; optional query `inspection_id` restricts to one inspection.
* `POST /api/projects/{pid}/findings` body `{"inspection_id": int, "description": str (not blank), "severity": "low"|"medium"|"high" (optional, default "medium")}` -> `201` finding. `400` if the inspection does not exist in this project, the description is blank or the severity is invalid.
* `GET /api/projects/{pid}/findings/{fid}` -> finding.

## Meetings
Meeting: `{"id": 1, "project_id": 1, "title": "Kickoff meeting", "held_on": "2026-03-02", "body": "...", "author": user, "created_at": "..."}`.

* `GET /api/projects/{pid}/meetings` -> array ordered by `held_on` descending, then id descending.
* `POST /api/projects/{pid}/meetings` body `{"title": str (1-200, not blank), "held_on": date, "body": str (optional, default "")}` -> `201` meeting; the author is the current user.
* `GET /api/projects/{pid}/meetings/{mid}` -> meeting.

## Data model
`core`: `Project(name)`, `Membership(project, user, role)` (unique per project and user). `edms`: `Document(project, number, title, body, author, file, original_name, created_at, updated_at)`. `schedule`: `Activity(project, code, name, start_date, end_date, progress)`. `safety`: `Inspection(project, title, inspected_on, inspector, created_at)`, `Finding(inspection, project, number, description, severity, created_at)`. `meetings`: `Meeting(project, title, held_on, body, author, created_at)`.
