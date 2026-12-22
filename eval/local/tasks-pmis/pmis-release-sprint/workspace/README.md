# PMIS (starting repository)

A small project management information system with four business modules: EDMS (documents), Schedule (activities), Safety (inspections and findings) and Meetings (minutes). Users log in, belong to projects with a role (`member` or `manager`), and register and read records of their projects. The API contract is `docs/API.md`.

## Layout
- `backend/` Django 5 + Django Ninja, SQLite
  - `config/` settings, urls, `api.py` (builds the one API and mounts every app's `router`)
  - `core/` users/projects/membership: `Project`, `Membership`, auth + project endpoints, `access.py` (`get_project_or_404`, `require_manager`), `errors.py`, `seed_pmis` command
  - `edms/`, `schedule/`, `safety/`, `meetings/` one Django app per module, each with `models.py`, `api.py` (thin router), `services.py` (logic), `seed.py`, `migrations/`, `tests/`
  - uploaded document files are stored under `MEDIA_ROOT` (`backend/media`, or the env var `EDMS_MEDIA_ROOT`)
- `frontend/` React 18 + TypeScript + Vite
  - `src/shell/` app shell, navigation, router; `src/project/useProject.tsx` project context hook; `src/ui/` shared UI kit; `src/api.ts` fetch helper; `src/styles.css` the one stylesheet
  - `src/modules/{edms,schedule,safety,meetings}/` pages, types, tests and `routes.tsx` (default export: array of `{path, element}`); already wired into `src/App.tsx`
- `docs/API.md` the API

Every module is self-contained: backend code of a module lives in its app directory, frontend code in its module directory. Modules import only from `core` (backend) or the shared `src/` folders (frontend), never from each other.

## Backend
    cd backend
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py seed_pmis      # users alice, bob, carol, dave, erin (password pass1234)
    python manage.py runserver

Seed data: projects Apollo (alice manager; bob, carol, dave members) and Borealis (erin manager; carol, dave members), each with 4 documents (real files), 3 activities, 2 inspections with 3 findings, 3 meetings.

## Frontend
    cd frontend
    npm ci
    npm run dev

The frontend calls the backend through relative `/api/...` URLs; Vite proxies `/api` to `http://127.0.0.1:8000` in development.

## Tests
    cd backend && python3 -m pytest -q
    cd frontend && npx vitest run && npm run build
