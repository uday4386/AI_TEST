# Development Guide

How to set up, run, test and lint the project locally. Commands are given for
**Windows (PowerShell)** first, since the platform targets the user's local
Windows machine; POSIX equivalents follow where they differ.

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.12+ | `py -3.12 --version` to check on Windows. |
| Git | any recent | for cloning. |
| Node.js | 20+ (sandbox verified on 22 LTS) | frontend UI (M3+): `npm install`, dev server on :5173, Vitest. |
| PostgreSQL | 16+ | needed for the data layer (M2+). Native install or Docker Desktop. |

> Note: the backend **boots** without PostgreSQL (zero-config behaviour),
> but DB-backed endpoints answer `503 database_not_configured` until
> `ATP_DATABASE_URL` is set and migrations are applied (next section).

## Backend setup (Milestone 1)

```powershell
cd backend

# 1. Virtual environment
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
# If script execution is blocked:
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install -U pip

# 2. Install the package with dev dependencies
pip install -e ".[dev]"

# 3. Environment file
Copy-Item .env.example .env
# (edit .env: set ATP_DATABASE_URL and ATP_MASTER_KEY for the data layer)

# 4. Database: create it, generate a vault key, apply migrations
createdb atp
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
#   -> paste the key as ATP_MASTER_KEY in .env
alembic upgrade head

# 5. Run the API
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Linux/macOS equivalent:

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -U pip && pip install -e ".[dev]"
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify:

- Swagger UI: http://127.0.0.1:8000/docs
- Liveness: http://127.0.0.1:8000/api/v1/health
- Readiness (live DB probe): http://127.0.0.1:8000/api/v1/health/ready
- Metadata: http://127.0.0.1:8000/

## Database & migrations

```powershell
# Apply all migrations (reads ATP_DATABASE_URL from the environment or .env)
alembic upgrade head

# Inspect state
alembic current
alembic history

# After changing models in app/models/, generate a new migration
alembic revision --autogenerate -m "describe the change"

# Guard against model/schema drift (fails if the DB is behind the models)
alembic check
```

The connection URL is never stored in `alembic.ini`; it comes from
`ATP_DATABASE_URL` at runtime (see `backend/alembic/env.py`).

## Backend checks

```powershell
# Tests (from the backend/ directory)
pytest

# Run the integration suite against a dedicated PostgreSQL database instead
# of the default per-test SQLite files:
$env:ATP_TEST_DATABASE_URL = "postgresql+asyncpg://atp:atp@localhost:5432/atp_test"
pytest

# Lint
ruff check .
ruff format --check .   # optional; formatting enforcement lands with M3
```

Expected on a clean checkout (Milestone 2): all 110 tests pass and
`ruff check` reports no findings. The suite is hermetic - it creates and
drops its own schema and never reads your `.env`.

## Frontend (Milestone 3)

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173 — proxies /api to http://127.0.0.1:8000
```

The dev server binds `0.0.0.0:5173` with `allowedHosts` enabled, so it also
works behind LAN hosts, tunnels or preview proxies. The backend must be
running on `:8000` (previous section) for data to appear.

Checks (from `frontend/`):

```bash
npm test             # Vitest + Testing Library (32 tests, jsdom)
npm run build        # tsc --noEmit (strict) + production bundle into dist/
```

Notes:

- Browser code only ever calls the relative `/api/v1` — the Vite proxy
  forwards it, so no CORS configuration is needed anywhere.
- Override the API origin only when the backend lives on a different host:
  copy `frontend/.env.example` to `frontend/.env` and set
  `VITE_API_BASE_URL`.
- `npm run preview` serves the production bundle (same port) for a final
  check before deploying.

## Configuration reference

All settings live in `app/core/config.py` (`Settings`) and are set via
`ATP_`-prefixed environment variables or `backend/.env`. See
`.env.example` for the fully commented list. Highlights:

| Variable | Default | Purpose |
|---|---|---|
| `ATP_ENVIRONMENT` | `development` | `development` / `staging` / `production`. |
| `ATP_DEBUG` | `false` | FastAPI debug mode. |
| `ATP_HOST` / `ATP_PORT` | `127.0.0.1` / `8000` | Bind address (loopback default is deliberate - see docs/SECURITY.md §3). |
| `ATP_CORS_ORIGINS` | Vite dev/preview origins | Comma-separated or JSON list. |
| `ATP_LOG_LEVEL` | `INFO` | Console/file log level. |
| `ATP_LOG_FILE` | unset | Optional rotating log file path. |
| `ATP_LOG_JSON` | `false` | Single-line JSON log records. |
| `ATP_DATABASE_URL` | unset | PostgreSQL DSN (`postgresql+asyncpg://...`); also used by Alembic. |
| `ATP_CONNECTIVITY_TIMEOUT_SECONDS` | `10` | Timeout for target connectivity probes. |
| `ATP_AI_BASE_URL` / `ATP_AI_API_KEY` / `ATP_AI_MODEL` | OpenRouter base / unset | AI provider (used from M5). |
| `ATP_MASTER_KEY` | unset | Fernet key for the credential vault (required by credential endpoints). |
| `ATP_PLATFORM_TOKEN` | unset | Optional Bearer token guarding UI-facing endpoints. |
| `ATP_RUNNER_TOKEN` | unset | Runner ↔ backend shared secret (used from M4). |

## Project conventions

- **Layering:** endpoints → services → db/models; `core` and `schemas`
  shared; runner talks HTTP only (ARCHITECTURE.md §4).
- **No fake implementations:** modules are scaffolded with docstrings only
  until their milestone; anything committed is real, tested code.
- **Tests:** pytest; app instances are built per test via `create_app` with
  explicit `Settings(_env_file=None, ...)` so the suite is hermetic.
- **Migrations:** Alembic from M2; every schema change is a migration.
- **Style:** Ruff (line length 100, rules E/F/I/UP/B); type hints everywhere.
- **Version:** single source of truth `backend/app/__init__.py::__version__`
  (also used by the FastAPI app and health payload).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Activate.ps1` blocked on Windows | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or use `py -3.12 -m venv` + explicit `.venv\Scripts\python.exe -m ...`. |
| Port 8000 in use | `uvicorn app.main:app --port 8010` (or change `ATP_PORT`). |
| `pip install -e .` says requires Python >= 3.12 | Install Python 3.12+ and recreate the venv (`py -3.12 -m venv .venv --clear`). |
| Tests fail with import errors | Run `pytest` from the `backend/` directory (rootdir holds the pytest config). |
| Playwright browser missing (M4+) | `playwright install chromium`. |
| uvloop warnings on Windows | Expected; uvicorn falls back to the standard loop automatically. |
| Connectivity probe reports unreachable for a public site | Probes run **from the backend machine**. Restricted sandbox networks firewall public egress (TLS handshake fails); the same probe succeeds when the backend runs on your own machine. Check DNS/firewall on the backend host, not the URL. |
