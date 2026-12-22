# EDMS (starting repository)

Small document management app: users log in, belong to projects with a role (`member` or `reviewer`), and register and read documents. API contract: `docs/API.md`.

## Layout
- `backend/` Django 5 + Django Ninja (`config/` settings and urls, `edms/` models, API, `seed_demo` command, tests in `tests/`)
- `frontend/` React 18 + TypeScript + Vite (`src/pages/`, `src/api.ts`, shared styles in `src/styles.css`, tests in `src/__tests__/`)
- `docs/API.md` current API

## Backend
    cd backend
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py seed_demo      # users alice, bob, carol, dave, erin (password pass1234)
    python manage.py runserver

## Frontend
    cd frontend
    npm ci
    npm run dev

The frontend must call the backend through relative `/api/...` URLs; Vite proxies `/api` to `http://127.0.0.1:8000` in development.

## Tests
    cd backend && python3 -m pytest -q
    cd frontend && npx vitest run
