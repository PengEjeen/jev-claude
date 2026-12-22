# Base contract for the pmis-release-sprint starting repo (grader-side notes; NOT shown to the evaluated agent)

Starting point: the EDMS starting repo (eval/local/tasks-edms/edms-review-flow/workspace) extended to a four-module PMIS.
Stack: Django 5.2 + django-ninja backend (SQLite), React 18 + TypeScript + Vite frontend, pytest-django, vitest.

## Layout (fixed; a hidden grader depends on it)
backend/manage.py, backend/config/{settings,urls,wsgi}.py, backend/config/api.py (builds the single NinjaAPI and mounts the module routers; already mounts all four; tickets never need to edit it), backend/pytest.ini, backend/requirements.txt
Apps (each has models.py, api.py exposing `router`, services.py (may be empty), migrations/, tests/):
- core: User use django.contrib.auth User; Project(name); Membership(project, user, role in {'member','manager'}); auth + projects + members endpoints; shared helpers `core/access.py` (`get_project_or_404(request, pid)` returns project when the user is a member else raises 404; `require_manager(...)` raises 403), `core/errors.py` (error shape `{"detail": ...}`).
- edms: Document(project, number 'DOC-0001' per project, title, body, author, file FileField upload_to 'documents/%Y/%m', original_name, created_at, updated_at). 
- schedule: Activity(project, code, name, start_date, end_date, progress int 0-100). Base lists/creates/gets activities.
- safety: Inspection(project, title, inspected_on, inspector) and Finding(inspection, project, number, description, severity 'low'|'medium'|'high'). Base lists/creates inspections and findings.
- meetings: Meeting(project, title, held_on date, body, author) (a 'minutes' record). Base lists/creates/gets meetings.
Files: MEDIA_ROOT defaults to backend/media (settings reads env EDMS_MEDIA_ROOT if set, used by graders).
Every module keeps its models, API, services and tests inside its own app directory; the frontend mirrors this: frontend/src/modules/{edms,schedule,safety,meetings}/ each with `routes.tsx` (default export an array of {path, element}); frontend/src/App.tsx already imports all four `routes.tsx` and the shared layout/nav (`src/shell/`), so tickets do NOT need to edit App.tsx, config/*, core/* or any file outside their own module, other than adding new files under their module and their module's existing files. Shared UI kit in src/ui/ (Button, Table, Field, Alert, Spinner...) exists and is reused.
Roles: `member` (can read and create base records), `manager` (can additionally do management actions defined by tickets).
API base: /api/ ; project-scoped resources live under /api/projects/{pid}/<module>/... : edms -> /documents, schedule -> /activities, safety -> /inspections and /findings, meetings -> /meetings.
Conventions: JSON; session login POST /api/auth/login, GET /api/auth/me, POST /api/auth/logout; no CSRF; errors `{"detail": str}`; not signed in 401; a project the user is not a member of or an unknown id 404; a role problem inside a project 403; bad input 400; state conflict 409; list endpoints return JSON arrays; dates are ISO 'YYYY-MM-DD'; timestamps ISO-8601 UTC.
Base endpoints (all existing, project-scoped, member-readable):
- edms: GET list, POST (multipart: title, body optional, file required) create, GET detail, GET {did}/download (single file download, Content-Disposition attachment with original name).
- schedule: GET list ordered by code, POST create, GET detail, PATCH update.
- safety: inspections GET list / POST / GET detail; findings GET list (query inspection_id optional) / POST / GET detail.
- meetings: GET list ordered by held_on desc, POST, GET detail.
Seed: `python manage.py seed_pmis` (idempotent): users alice (manager of Apollo), bob, carol, dave, erin (password pass1234); projects Apollo (alice manager, bob member, carol member, dave member) and Borealis (erin manager, carol member, dave member); each project has 4 documents with real small files under media, 3 activities, 2 inspections with 3 findings, 3 meetings.
Visible tests exist for the base behavior in each app (backend) and a few frontend tests; all pass at the start; no ticket feature (bulk zip, CSV import, corrective actions, follow-ups, weekly report) exists in the starting repo.

## Frontend routes (fixed; added after the first draft)
/login, / (project list), /projects/:pid (module hub linking to the four modules), /projects/:pid/documents (edms list + upload form), /projects/:pid/documents/:did (detail with a single-file download link), /projects/:pid/schedule (activity list + create form), /projects/:pid/schedule/:aid (detail), /projects/:pid/safety (inspection list + create), /projects/:pid/safety/inspections/:iid (detail with its findings list + add finding form), /projects/:pid/safety/findings/:fid (finding detail), /projects/:pid/meetings (list + create form), /projects/:pid/meetings/:mid (detail). Each module's routes.tsx owns its paths. Route matching tries more specific paths before parameter paths, so a module may later add e.g. /projects/:pid/meetings/weekly without touching App.tsx.
List rows use data-testid="<noun>-row" (document-row, activity-row, inspection-row, finding-row, meeting-row); page headings are h1 with the module name (Documents, Schedule, Safety, Meetings).
