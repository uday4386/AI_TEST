# Technical Architecture

**Project:** AI Autonomous Testing Platform
**Status:** Milestone 1 complete (foundation). This document is the canonical
architecture reference; the phased delivery plan lives in
[ROADMAP.md](ROADMAP.md).

---

## 1. Objective and scope

The platform lets a user point it at a web application (URL + login
credentials). It then:

1. **Explores** the application autonomously (AI-guided crawl of pages, forms,
   navigation, features).
2. **Generates** structured test scenarios from what it discovered.
3. Lets the user **review, select and approve** scenarios.
4. **Executes** all approved scenarios (or only the selected subset) in a real
   browser on the user's own machine.
5. **Reports** pass/fail results with step-level detail, screenshots and
   traces, and keeps full **history**.

The deployment target is a **single user's local Windows computer**. The
testing engine therefore runs on the same machine as the application under
test, which is what allows it to reach:

- `localhost` applications (dev servers),
- private-network applications (LAN IPs, intranet hosts),
- any other **authorised** development websites.

## 2. Deployment topology

All components run locally; there is no cloud dependency except the AI
provider API.

```
┌────────────────────────────────────────────────────────────────────┐
│  User's Windows machine                                            │
│                                                                    │
│  ┌──────────────────┐   HTTP/JSON    ┌──────────────────────────┐  │
│  │  Frontend SPA    │ ◄────────────► │  FastAPI backend         │  │
│  │  React + Vite    │   /api/v1      │  (control plane,         │  │
│  │  :5173           │                │   REST API, orchestration)│ │
│  └──────────────────┘                │  :8000                   │  │
│                                      └───────┬──────────┬───────┘  │
│                                              │          │          │
│                                   SQLAlchemy │          │ HTTP     │
│                                              ▼          ▼          │
│                              ┌────────────────┐  ┌──────────────┐  │
│                              │  PostgreSQL    │  │ Test runner  │  │
│                              │  (persistence) │  │ process      │  │
│                              │  :5432         │  │ (Playwright) │  │
│                              └────────────────┘  └──────┬───────┘  │
│                                                         │ leases   │
│                                                         │ tasks,   │
│                                                         │ posts    │
│                                                         │ results  │
└─────────────────────────────────────────────────────────┼──────────┘
                                                          ▼
                       ┌──────────────────────────────────────────────┐
                       │  Targets under test (reachable because the  │
                       │  runner runs on the user's machine):         │
                       │  localhost:* · 192.168.x.x · intranet hosts ·│
                       │  authorised external dev sites               │
                       └──────────────────────────────────────────────┘
                                                          │
                                                          ▼
                       ┌──────────────────────────────────────────────┐
                       │  AI provider (OpenRouter-compatible API,     │
                       │  outbound HTTPS from the backend)            │
                       └──────────────────────────────────────────────┘
```

**Component responsibilities**

| Component | Role |
|---|---|
| Frontend (React + Vite) | UI: onboarding, credentials, scenario review/selection, run control, reports, history. |
| Backend (FastAPI) | Control plane: REST API, validation, configuration, persistence, orchestration, AI calls, reporting. |
| Runner (Playwright, `python -m app.runner`) | Data plane: leases tasks from the backend, drives real browsers against targets, posts step results and artifacts back. |
| PostgreSQL | System of record: applications, credentials (encrypted), scenarios, runs, results, artifacts metadata, task queue. |
| AI provider | LLM inference for exploration analysis and scenario generation (OpenRouter-compatible HTTP API). |

### Why the runner is a separate process

1. **Crash isolation** - a browser/renderer crash must not take down the API.
2. **Scaling** - N runner processes = N parallel workers; the lease-based task
   queue distributes work without a central scheduler.
3. **Placement** - the runner only needs network access to targets and the
   backend; today both are on the user's machine, but the protocol also allows
   running runners on other LAN machines later without redesign.
4. **Security** - the runner authenticates with a dedicated shared token
   (`ATP_RUNNER_TOKEN`) scoped to `/api/v1/runner/*` endpoints, separate from
   any UI auth.

The runner communicates with the backend **only** over HTTP REST
(`docs/API.md` §Runner protocol). Live progress for the UI uses Server-Sent
Events (SSE) from the backend; SSE is simpler than WebSockets through
proxies and sufficient for one-directional status streams. WebSocket can be
added later if bidirectional control is ever needed (cancellation is already
available via REST).

## 3. Technology stack

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.12+ | `requires-python = ">=3.12"`; code avoids 3.12-only syntax so it is portable. |
| API framework | FastAPI | Pydantic v2 models, OpenAPI docs at `/docs`. |
| Server | Uvicorn | `uvicorn app.main:app`; `--reload` in development. |
| Config | pydantic-settings | `ATP_`-prefixed env vars + `.env`; secrets as `SecretStr`. |
| Browser automation | Playwright (Python, async API) | Chromium first; `storageState` for authenticated sessions. |
| Frontend | React + Vite + TypeScript | Implemented in Milestone 3 (`frontend/`): React 19, Vite 6, strict TS, React Router 7, TanStack Query 5, react-hook-form + Zod, Vitest + Testing Library. |
| Database | PostgreSQL | SQLAlchemy 2.0 (typed ORM) + Alembic migrations (Milestone 2). |
| AI | OpenRouter-compatible REST | Configurable `base_url`/`api_key`/`model`; JSON-schema-validated outputs. |
| Testing (of the platform itself) | pytest, httpx, Ruff; Vitest + Testing Library (frontend) | Plus an E2E demo target app (Milestone 4); Playwright browser E2E lands with the runner. |

## 4. Repository layout

```
/                         repo root
├── README.md             project overview and quick start
├── .gitignore
├── docs/
│   ├── ARCHITECTURE.md   this document
│   ├── ROADMAP.md        phased delivery plan
│   ├── API.md            endpoint catalogue and conventions
│   ├── SECURITY.md       credential storage and security design
│   └── DEVELOPMENT.md    local setup, run/test/lint commands
├── frontend/             React + Vite SPA (Milestone 3 ✅)
│   ├── vite.config.ts    dev proxy /api → :8000 + Vitest config
│   ├── src/api/          typed client (ApiError), endpoints, schema mirrors
│   ├── src/components/   layout, forms, tabs, UI primitives, toasts
│   ├── src/lib/          formatting, Zod validation, query keys
│   ├── src/pages/        Dashboard, Applications (+ detail), Settings, 404
│   ├── src/styles/       design tokens / base / components CSS
│   └── src/test/         setup, fetch stub, fixtures, render helpers
└── backend/
    ├── pyproject.toml    packaging, deps, pytest/ruff config
    ├── .env.example      documented environment template
    ├── app/
    │   ├── __init__.py   package version (single source of truth)
    │   ├── main.py       app factory, middleware, lifespan
    │   ├── core/
    │   │   ├── config.py Settings (pydantic-settings)      [M1 ✅]
    │   │   └── logging.py logging setup, request-id ctx    [M1 ✅]
    │   ├── api/
    │   │   └── v1/
    │   │       ├── router.py         v1 aggregate router   [M1 ✅]
    │   │       └── endpoints/
    │   │           └── health.py     GET /api/v1/health    [M1 ✅]
    │   ├── schemas/      Pydantic API models               [health ✅]
    │   ├── db/           engine/session/migrations (M2)
    │   ├── models/       SQLAlchemy ORM models (M2)
    │   ├── services/     business logic per module (M2–M6)
    │   └── runner/       Playwright test runner process (M4)
    └── tests/            pytest suite                      [M1 ✅]
```

Layering rule: `api/endpoints` (HTTP concerns) → `services` (business logic)
→ `db`/`models` (persistence). `core` and `schemas` are shared. The `runner`
package never imports API internals; it only speaks HTTP to the backend.

## 5. Platform modules

The nine initial modules map onto packages and milestones as follows
(delivery order in [ROADMAP.md](ROADMAP.md)):

| # | Module | Responsibility | Home (planned) | Milestone |
|---|---|---|---|---|
| 1 | Application Connection | Register target apps (name, base URL), verify reachability, scope rules (allowed hosts/path patterns). | `app/services/applications.py` | M2 |
| 2 | Authentication Manager | Credential vault (encrypted at rest), login strategies (form/basic/token), Playwright `storageState` capture & reuse, re-auth on expiry. | `app/services/vault.py`, `app/runner/auth.py` | M2 (vault) / M4 (login exec) |
| 3 | Browser Automation Engine | Playwright lifecycle: browser/context pool, navigation & interaction primitives, DOM snapshot extraction, screenshot/trace capture. | `app/runner/browser.py` | M4 |
| 4 | AI Application Explorer | Guardrailed autonomous exploration: crawl within scope, AI analyses snapshots to identify pages/forms/features, builds the app map. | `app/services/explorer.py`, `app/runner/snapshot.py` | ✅ M5 |
| 5 | Test Scenario Generator | AI produces structured, schema-validated scenarios (category, priority, steps, rationale); dedupe; self-heal invalid generations. | `app/services/generator.py` | ✅ M5 |
| 6 | Scenario Selection Manager | Persist scenarios; user approves/rejects/selects; versioning of steps. | `app/services/scenario_service.py` + API | ✅ M5 (UI M5) |
| 7 | Test Execution Engine | Run orchestration: queue tasks, lease to runners, execute scenario steps, assertions, retries, cancellation, live events. | `app/services/execution.py`, `app/runner/executor.py` | M4 (engine) / M6 (orchestration) |
| 8 | Results and Reporting | Per-run and per-step results, artifact storage/serving (screenshots, traces, logs), summary stats, HTML/JSON export. | `app/services/reporting.py` | M6 |
| 9 | Test History | Durable run history, filtering, trend stats, re-run of previous selections. | API over run/result tables | M6 |

## 6. Database schema

PostgreSQL, SQLAlchemy 2.0 typed models, Alembic migrations, UUID primary
keys, `TIMESTAMPTZ` timestamps, JSONB for structured/evolving payloads.
**Implemented in Milestone 2**: models in `backend/app/models/`, baseline
migration `0001_baseline` (verified: `alembic upgrade head` + `alembic
check` report no drift on PostgreSQL 16; the suite also runs on SQLite via
a JSONB variant type for zero-dependency test environments).

```
applications ──< credentials ──< auth_profiles
     │                                      
     ├──< explorations ──< pages ──< features
     │              └──────< scenarios >──features (nullable)
     ├──< test_runs ──< test_results ──< step_results
     │        │                            
     │        └──────< artifacts            
     └──< runner_tasks (also referenced by test_runs when kind='execute_run')
```

### Table definitions

| Table | Key columns | Purpose / relationships |
|---|---|---|
| `applications` | `id` UUID PK, `name` (unique), `base_url`, `description`, `status` (`active/paused/archived`), `scope` JSONB (allowed hosts/path patterns), `last_verification` JSONB, `last_verified_at` TIMESTAMPTZ, `created_at`, `updated_at` | Root aggregate; everything hangs off an application. `last_verification` caches the most recent connectivity probe (module 1). |
| `credentials` | `id` PK, `application_id` FK→applications (CASCADE), `label`, `username`, `secret_encrypted` BYTEA (Fernet envelope of password/extra secrets), `auth_type` (`password/basic/token`), `created_at`, `updated_at`, `revoked_at` NULL | Secret material, encrypted at rest (docs/SECURITY.md). Never selected by plaintext-returning queries. |
| `auth_profiles` | `id` PK, `application_id` FK, `credential_id` FK NULL, `name`, `login_url`, `method` (`form/basic/token`), `config` JSONB (selectors, field mapping, success criteria, post-login wait), `state_path` NULL | How to log in; `config` drives the runner's login executor. |
| `explorations` | `id` PK, `application_id` FK, `status` (`queued/running/completed/failed/cancelled`), `ai_model`, `config` JSONB (depth, budgets, path filters), `stats` JSONB (pages, tokens, duration), `started_at`, `finished_at` | One autonomous exploration session. |
| `pages` | `id` PK, `exploration_id` FK, `url`, `title`, `discovered_from_id` FK→pages NULL (self-ref), `dom_snapshot_path` NULL | App-map nodes discovered by exploration. |
| `features` | `id` PK, `exploration_id` FK, `page_id` FK NULL, `name`, `kind` (`form/link/button/api/auth/...`), `location` JSONB (selector, method, url), `description` | Functionality inventory extracted by the AI Explorer; input to scenario generation. |
| `scenarios` | `id` PK, `application_id` FK, `exploration_id` FK NULL, `feature_id` FK NULL, `title`, `category` (`smoke/navigation/form_validation/edge_case/regression`), `priority` (`P0..P3`), `status` (`draft/approved/rejected/archived`), `selected` BOOL, `steps` JSONB (ordered structured steps), `rationale` TEXT, `created_at`, `updated_at` | Generated test scenarios. `status` + `selected` implement the Scenario Selection Manager. Steps are validated against a Pydantic schema before persistence. |
| `test_runs` | `id` PK, `application_id` FK, `status` (`queued/running/completed/failed/cancelled/error`), `triggered_by` (`ui/api`), `selection` JSONB ({"all_approved": bool} or explicit ids snapshot), `summary` JSONB (total/passed/failed/skipped/duration), `started_at`, `finished_at` | One execution of a set of scenarios. |
| `run_scenarios` | `run_id` FK→test_runs, `scenario_id` FK→scenarios, `position` INT | M:N join preserving execution order and snapshotting membership at run creation. |
| `test_results` | `id` PK, `run_id` FK, `scenario_id` FK, `status` (`passed/failed/error/skipped`), `duration_ms`, `error` TEXT NULL, `started_at`, `finished_at` | Per-scenario outcome inside a run. |
| `step_results` | `id` PK, `result_id` FK→test_results, `step_index`, `action`, `target` JSONB, `expected` JSONB NULL, `actual` JSONB NULL, `status`, `duration_ms`, `log` TEXT | Step-level detail for the UI timeline. |
| `artifacts` | `id` PK, `run_id` FK NULL, `result_id` FK NULL, `type` (`screenshot/trace/video/log/snapshot/report`), `path` TEXT, `created_at` | Files on local disk (artifact store under `backend/artifacts/`); rows hold metadata for listing/serving. |
| `runner_tasks` | `id` PK, `kind` (`explore/execute_run/verify_login/verify_connectivity`), `application_id` FK, `payload` JSONB, `status` (`pending/leased/running/completed/failed/cancelled`), `run_id` FK NULL, `runner_id` NULL, `lease_expires_at` NULL, `attempts` INT, `created_at`, `updated_at` | Work queue between backend and runners; leasing uses `SELECT ... FOR UPDATE SKIP LOCKED`. |

Migration policy: Alembic (baseline shipped in Milestone 2); every schema
change ships as a reviewable migration; `alembic upgrade head` is an
explicit documented command (never auto-magic) to keep DB control visible.
`alembic check` guards model↔schema drift in review.

## 7. REST API design

- Base path `/api/v1`, OpenAPI at `/openapi.json`, Swagger UI at `/docs`.
- JSON everywhere; request/response models are Pydantic schemas in
  `app/schemas`.
- Every response carries `X-Request-ID` (echoed from request when supplied);
  every log line carries the same id.
- Error envelope (added in M2 via exception handlers):
  `{"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}`.
- Auth: none for M1 (local single-user tool). M3 adds an optional platform
  token for the UI; runners authenticate with `X-Runner-Token` on
  `/api/v1/runner/*` only.
- Full endpoint catalogue with milestone mapping: [API.md](API.md).

## 8. Local browser execution architecture

**Process model.** The runner is a standalone asyncio process
(`python -m app.runner`) configured by env (`ATP_BACKEND_URL`,
`ATP_RUNNER_TOKEN`, `ATP_RUNNER_ID`, `ATP_RUNNER_CONCURRENCY`,
`ATP_HEADLESS`). It never imports API internals.

**Lease protocol (at-least-once execution).**

1. Runner polls `POST /api/v1/runner/tasks/lease`. Backend claims the oldest
   `pending` task inside a transaction with
   `FOR UPDATE SKIP LOCKED`, marks it `leased` with `lease_expires_at`
   (now + 120 s), returns it.
2. Runner sends `heartbeat` every 15 s; backend extends `lease_expires_at`
   for tasks owned by that runner.
3. On expiry without heartbeat, the task returns to `pending`
   (attempts counter increments; tasks beyond max attempts are marked
   `failed`).
4. Runner posts `progress` (step results) during execution and finally
   `complete`/`fail` with a summary.

**Browser engine.** Playwright async API; one Chromium browser instance per
runner process, one browser *context* per run (isolated cookies/storage),
context created with the auth profile's `storageState` when the target
requires login. Tracing and failure screenshots always on; video optional.
Scenario steps are a small declarative action language (`goto`, `click`,
`fill`, `select`, `check`, `expect_visible`, `expect_text`, `expect_url`,
`wait_for`) executed by a step executor with per-step timeout and retries;
unknown actions fail the scenario with a clear error (never silently skip).

**Target reachability.** Because the runner runs on the user's machine it
reaches `localhost`, LAN/private ranges and external sites natively. The
backend enforces a *scope policy* per application (allowed hosts, path
prefixes, max depth for exploration) so AI exploration cannot wander outside
what the user authorised. A target-URL validator blocks cloud metadata
endpoints (e.g. `169.254.169.254`) and non-HTTP(S) schemes while explicitly
permitting loopback and private ranges (the intended use case).

**Windows specifics.** Playwright browsers via `playwright install chromium`;
no `uvloop` (Windows-incompatible; uvicorn uses the default loop); artifact
paths use `pathlib` everywhere; long-path support documented; the runner
gracefully handles Ctrl+C by failing in-flight tasks so leases expire and
re-lease.

## 9. Security design (summary)

Full detail in [SECURITY.md](SECURITY.md). Key decisions:

- **Credentials encrypted at rest**: Fernet (AES-128-CBC + HMAC-SHA256) with
  a master key from `ATP_MASTER_KEY`; per-credential data keys documented as
  a hardening step. Windows DPAPI integration is the preferred long-term key
  store for a local-only tool.
- **Secrets never leave the backend in plaintext**: API responses mask
  secrets; write-only fields on create/update; log redaction filter for
  `password`/`secret`/`token`-like keys (M2).
- **Playwright `storageState` is secret material**: stored under the
  encrypted-artifact directory, TTL-invalidated, never committed.
- **Runner auth**: dedicated shared token, scoped to runner endpoints,
  rotatable via env.
- **Scope enforcement**: exploration/execution constrained to the
  application's registered `base_url` + allowed hosts/patterns; metadata-IP
  blocking in the URL validator.

## 10. AI integration design ✅ (implemented in M5)

- Single client module (`app/services/ai/client.py`) wrapping any
  OpenRouter-compatible `/chat/completions` endpoint: configurable
  `base_url`, `api_key` (`SecretStr`), `model`, timeout, bounded retries with
  exponential backoff, token-usage accounting per call (persisted in
  exploration stats). JSON mode falls back once when a provider rejects
  `response_format`; backoff sleeps are interruptible so a cancel signal can
  stop a long run. `AIClient.from_settings` raises `AIConfigError` when the
  key/model is unset → endpoints answer 503 `ai_not_configured`.
- All outputs required as **strict JSON** validated against Pydantic schemas
  (`app/services/ai/schemas.py`); scenario steps reuse the shared step schema
  (`app/schemas/steps.py`) - the same declarative action language the runner
  executes. Invalid generations are retried with the validation error fed
  back to the model (bounded self-healing loop via the repair prompt), then
  quarantined with an error note - never executed.
- Prompts are versioned modules under `app/services/ai/prompts/` (explorer
  system prompt, scenario-generation prompt with few-shot examples, repair
  prompt), so prompt changes are reviewable and testable. The current
  version map (`PROMPT_VERSIONS`) is persisted with exploration stats.
- Cost guardrails: per-exploration token budget and page budget from
  exploration config; the explorer stops and reports when exhausted
  (`stats.errors` records skipped pages).
- Homes: `app/services/explorer.py` (exploration pipeline + synthesis + SSE),
  `app/services/generator.py` (scenario generation), `app/services/ai/
  cancellation.py` (in-process cancel registry), `app/runner/snapshot.py`
  (privacy-safe DOM summaries), `app/runner/tasks.py::run_explore` (crawler).

## 11. Frontend architecture (planned, Milestone 3)

React + Vite + TypeScript; pages and components are catalogued in
[frontend/README.md](../frontend/README.md). State via TanStack Query
(server cache) + minimal client state; routing with React Router; forms with
react-hook-form + Zod (schemas mirrored conceptually with backend Pydantic
models). The SPA talks to the backend via a relative `/api/v1` base URL with
a dev-server proxy in Vite config, so it works identically in dev and when
served locally.

## 12. Testing strategy for the platform itself

- **Unit**: config, validators, scenario-step schema, vault encryption, URL
  scope validator (pure functions).
- **Contract/integration**: every API endpoint via FastAPI `TestClient` +
  pytest fixtures against a disposable PostgreSQL (testcontainers or a
  dedicated test DB).
- **E2E**: a small demo target app (FastAPI + minimal frontend with login,
  forms, CRUD) shipped under `tests/e2e/target/` from Milestone 4; the
  runner's full loop (explore → generate → run → report) is verified against
  it. This gives the platform a deterministic regression target without
  touching real user applications.
- **Lint/type**: Ruff (lint + format) in CI-like local commands; mypy added
  in Milestone 2 when the DB layer introduces non-trivial types.

## 13. Key decision records (condensed)

| Decision | Choice | Rationale / alternatives |
|---|---|---|
| Runner placement | Separate process, same machine | Crash isolation, parallelism, future LAN distribution. Alternative (in-process background tasks) rejected: browser crashes would kill the API. |
| Work distribution | Lease-based DB task queue (`FOR UPDATE SKIP LOCKED`) | No extra broker (Redis/RabbitMQ) to install on a Windows laptop; Postgres is already required. |
| Live updates | SSE before WebSocket | One-way status stream suffices; simpler proxying; cancel via REST. |
| Scenario steps | Declarative JSON action language | AI-generatable, schema-validatable, renderer-agnostic; avoids generating raw Playwright code (unsafe, brittle). |
| Secrets | Fernet at rest + `SecretStr` config + DPAPI roadmap | Cross-platform, auditable; DPAPI preferred final key store on Windows (local-only threat model). |
| AI outputs | Strict JSON + validated retry loop | Executable scenarios must be schema-exact; free-text plans are not testable. |
| ORM | SQLAlchemy 2.0 typed + Alembic | Industry standard, explicit migrations, JSONB support. |
| Monorepo layout | `backend/` + `frontend/` + `docs/` | Single clone on the user's machine; independent toolchains per package. |
