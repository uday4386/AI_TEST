# AI Autonomous Testing Platform

Point it at a web application (URL + login credentials). The platform
**explores** the application with AI, **generates** structured test
scenarios, lets you **review and select** them, **executes** the approved set
in a real browser on your own machine, and delivers **step-level results,
reports and history**.

Because the browser engine runs locally, it can test `localhost` dev
servers, private-network/intranet applications, and any other authorised
development website.

> **Status:** Milestone 5 (AI explorer & scenario generation) complete —
> React 19 + Vite + TypeScript control UI with application workspace
> (credentials, auth profiles, **explorations**, **scenarios**), an
> exploration detail page (stats + app map) and a scenario review/editor.
> Backend: PostgreSQL schema + Alembic migrations, encrypted vault (Fernet at
> rest), OpenRouter-compatible AI client with versioned prompts + strict-JSON
> validation + bounded self-healing, scoped DOM-snapshot crawling, and a
> Playwright runner (lease/progress/artifacts protocol). **281 tests green**
> (240 backend on SQLite and PostgreSQL 16 + 41 frontend). See
> [docs/ROADMAP.md](docs/ROADMAP.md).

## Architecture at a glance

```
React + Vite SPA ──HTTP──► FastAPI backend ──SQLAlchemy──► PostgreSQL
 (control UI)      /api/v1      │    │
                                │    └──HTTPS──► AI provider (OpenRouter-compatible)
                                │ REST (lease/progress/artifacts)
                                ▼
                        Test runner process (Playwright)
                                │
                                ▼
                 Targets under test: localhost · LAN · authorised sites
```

Full design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · API catalogue:
[docs/API.md](docs/API.md) · Security & credential storage:
[docs/SECURITY.md](docs/SECURITY.md)

## Repository layout

| Path | Contents |
|---|---|
| [`backend/`](backend/) | FastAPI control plane (app factory, config, logging, API v1, pytest suite) **and** the `app.runner` package (Playwright worker: lease → crawl/test → progress/artifacts). |
| [`frontend/`](frontend/) | React + Vite + TypeScript control UI (dashboard, applications, credentials, auth profiles, explorations, scenarios). |
| [`tests/e2e/`](tests/e2e/) | Demo target app (`tests/e2e/target/app.py`) used by the browser E2E tests and manual exploration runs. |
| [`docs/`](docs/) | Architecture, roadmap, API reference, security design, development guide. |

## Quick start (backend)

Requires Python 3.12+ and (for the data layer) PostgreSQL 16+.

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env        # then set ATP_DATABASE_URL + ATP_MASTER_KEY
createdb atp                       # PostgreSQL
alembic upgrade head               # apply migrations
uvicorn app.main:app --reload      # http://127.0.0.1:8000/docs
```

Then open:

- Health / readiness: <http://127.0.0.1:8000/api/v1/health> ·
  <http://127.0.0.1:8000/api/v1/health/ready>
- Interactive API docs: <http://127.0.0.1:8000/docs>

## Quick start (frontend)

Requires Node.js 20+ and the backend running from the section above.

```powershell
cd frontend
npm install
npm run dev            # http://localhost:5173 — proxies /api to :8000
```

Open <http://localhost:5173>: register an application, store a credential
(write-only secret), and run a connectivity probe — all without touching the
API by hand. Checks: `npm test` (Vitest) and `npm run build` (strict
typecheck + bundle). See [frontend/README.md](frontend/README.md).

Run the checks:

```powershell
pytest        # backend test suite (240 tests; SQLite by default)
ruff check .  # lint
```

To explore and generate scenarios end to end, configure an
OpenRouter-compatible provider (`ATP_AI_BASE_URL` / `ATP_AI_API_KEY` /
`ATP_AI_MODEL` in `backend/.env`), run the API, the UI, and a test runner
(`python -m app.runner` from `backend/`), then start an exploration from an
application's **Explorations** tab. Details: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

The backend also boots with **zero configuration** (no DB → DB endpoints
answer `503 database_not_configured`), and the test suite runs on SQLite
unless `ATP_TEST_DATABASE_URL` points at PostgreSQL. POSIX and detailed
instructions (including troubleshooting):
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Roadmap

| Milestone | Theme | Status |
|---|---|---|
| M1 | Foundation: structure, config, logging, health, docs | ✅ |
| M2 | PostgreSQL, migrations, application registry, credential vault | ✅ |
| M3 | React + Vite frontend foundation | ✅ |
| M4 | Playwright runner, authentication manager, browser engine | ✅ |
| M5 | AI explorer, scenario generation, selection manager | ✅ |
| M6 | Execution engine, results/reporting, test history | planned |
| M7 | Hardening & one-command packaging | planned |

## Tech stack

Python 3.12+ · FastAPI · Playwright · React + Vite + TypeScript ·
PostgreSQL · SQLAlchemy 2.0 · OpenRouter-compatible AI integration

## License

MIT
