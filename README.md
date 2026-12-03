# AI Autonomous Testing Platform

Point it at a web application (URL + login credentials). The platform
**explores** the application with AI, **generates** structured test
scenarios, lets you **review and select** them, **executes** the approved set
in a real browser on your own machine, and delivers **step-level results,
reports and history**.

Because the browser engine runs locally, it can test `localhost` dev
servers, private-network/intranet applications, and any other authorised
development website.

> **Status:** Milestone 2 (data layer & application registry) complete —
> PostgreSQL schema + Alembic migrations, application CRUD with live
> connectivity verification, encrypted credential vault (Fernet at rest),
> auth profiles, error envelope, readiness probe. 110 tests green on
> SQLite **and** PostgreSQL 16. See [docs/ROADMAP.md](docs/ROADMAP.md).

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
| [`backend/`](backend/) | FastAPI control plane (app factory, config, logging, API v1, pytest suite). Runner package lands here in M4. |
| [`frontend/`](frontend/) | React + Vite SPA — scaffolded in Milestone 3. |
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

Run the checks:

```powershell
pytest        # backend test suite (110 tests; SQLite by default)
ruff check .  # lint
```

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
| M3 | React + Vite frontend foundation | next |
| M4 | Playwright runner, authentication manager, browser engine | planned |
| M5 | AI explorer, scenario generation, selection manager | planned |
| M6 | Execution engine, results/reporting, test history | planned |
| M7 | Hardening & one-command packaging | planned |

## Tech stack

Python 3.12+ · FastAPI · Playwright · React + Vite + TypeScript ·
PostgreSQL · SQLAlchemy 2.0 · OpenRouter-compatible AI integration

## License

MIT
