# Development Roadmap

Phased delivery plan for the AI Autonomous Testing Platform. Each milestone
ends with runnable, tested software - no milestone ships stubs of its own
deliverables. Module numbers refer to the nine initial modules in
[ARCHITECTURE.md](ARCHITECTURE.md) §5.

| Milestone | Theme | Status |
|---|---|---|
| M1 | Foundation | ✅ complete |
| M2 | Data layer & application registry | ✅ complete |
| M3 | Frontend foundation | next |
| M4 | Browser automation & runner | planned |
| M5 | AI explorer & scenario generation | planned |
| M6 | Execution, reporting & history | planned |
| M7 | Hardening & packaging | planned |

---

## Milestone 1 — Foundation ✅

**Scope:** project structure, FastAPI application, configuration management,
logging, health-check endpoint, initial documentation, verification.

**Deliverables**

- Modular repository layout (`backend/`, `frontend/` placeholder, `docs/`).
- `Settings` (pydantic-settings, `ATP_` env prefix, `.env` support,
  `SecretStr` secrets, log-safe `public_summary()`).
- Logging setup: console + optional rotating file, plain/JSON formats,
  request-id correlation, request-logging middleware with `X-Request-ID`.
- `GET /api/v1/health` (liveness + identity + uptime) and `/` metadata route.
- pytest suite (health, config, logging) + Ruff lint configuration.
- Documentation: ARCHITECTURE / ROADMAP / API / SECURITY / DEVELOPMENT.

**Exit criteria (met):** backend boots with zero configuration; health
endpoint verified live and in tests; lint and tests pass; architecture,
schema, API catalogue, security design and roadmap documented.

## Milestone 2 — Data layer & application registry ✅

**Modules:** Application Connection (1), Authentication Manager vault (2).

**Scope (delivered)**

- PostgreSQL integration: SQLAlchemy 2.0 async engine/session
  (`app/db/`), Alembic baseline migration `0001_baseline` implementing the
  full 13-table schema in ARCHITECTURE.md §6 (JSONB via variant type; also
  runs on SQLite for zero-dependency test environments).
- `applications` CRUD API + real connectivity verification (`GET/POST
  /applications`, `POST /applications/{id}/verify` HTTP probe with latency
  and persisted result) with SSRF-safe URL validation and scope enforcement
  (`app/services/url_policy.py`).
- Credential vault: Fernet encryption at rest (`app/services/vault.py`),
  write-only secret API semantics, ciphertext-only storage, revocation,
  log redaction filter (`SecretRedactionFilter`).
- `auth_profiles` CRUD with credential-ownership validation.
- Optional platform API token (`ATP_PLATFORM_TOKEN`, constant-time compare;
  health endpoints stay open). `X-Runner-Token` config plumbing present;
  enforcement lands with the runner endpoints in M4.
- Error envelope + handlers (domain/HTTP/validation/unhandled), readiness
  endpoint with live DB probe, paginated list envelope.
- Tests: 110 total - unit (vault, URL policy, redaction, config, logging) +
  integration (all M2 endpoints) run green against **both** SQLite and real
  PostgreSQL 16 (`ATP_TEST_DATABASE_URL`).

**Exit criteria (met):** `alembic upgrade head` verified on clean
PostgreSQL databases (+ `alembic check`: no model/schema drift);
application registered, credential stored (ciphertext inspected directly in
PG, vault round-trip verified), connectivity probe succeeded end-to-end
over live HTTP; suite green on both databases.

## Milestone 3 — Frontend foundation

**Modules:** none directly; UI for M2 capabilities.

**Scope**

- Vite + React + TypeScript scaffold (`frontend/`), routing, layout/nav,
  design system basics, dev proxy to `/api/v1`.
- Pages: Dashboard shell, Applications list/detail, credential management
  (write-only secret inputs), connectivity status.
- Error/loading states, request-id surfacing in error toasts.

**Exit criteria:** a user can register an app and credentials entirely in the
UI against a locally running backend; forms validated; E2E smoke test with
Playwright (frontend) optional but welcome.

## Milestone 4 — Browser automation & runner

**Modules:** Browser Automation Engine (3), Authentication Manager execution
(2), Test Execution Engine (7, engine core).

**Scope**

- `app/runner` process: config, heartbeat, lease loop, graceful shutdown.
- Runner REST endpoints (`/api/v1/runner/*`): heartbeat, lease, progress,
  complete/fail, artifact upload (multipart), all token-guarded.
- Playwright engine: browser/context lifecycle, `storageState` auth via
  profiles, step executor for the declarative action language, screenshots +
  traces on failure, DOM snapshot extractor (reused by M5).
- Login verification task type (`verify_login`) end-to-end.
- Demo target application under `tests/e2e/target/` (login + forms + CRUD).
  A minimal session-login fixture already exists there (introduced early as
  a sandbox demo aid); M4 expands it with forms/CRUD flows and wires the
  runner's `verify_login` tasks to its stable selectors.
- Windows notes validated in DEVELOPMENT.md.

**Exit criteria:** runner logs into the demo app using a stored credential,
executes a hand-written scenario, uploads artifacts; results visible via API;
all lease/heartbeat edge cases (expiry, re-lease, cancel) tested.

## Milestone 5 — AI explorer & scenario generation

**Modules:** AI Application Explorer (4), Test Scenario Generator (5),
Scenario Selection Manager (6).

**Scope**

- OpenRouter-compatible AI client (retries, timeouts, JSON mode, usage
  accounting) + versioned prompt library.
- Exploration pipeline: scoped crawl, snapshot → AI feature extraction →
  app map (`pages`, `features`) persisted; budgets and guardrails enforced;
  SSE progress stream for the UI.
- Scenario generation from app map: strict JSON schema validation, bounded
  self-healing retry, dedupe, `draft` scenarios persisted.
- Selection manager API: approve / reject / select / archive; regenerate.
- Frontend: explorer page (live progress + app map), scenarios page
  (review, filters, approve/select, regenerate).

**Exit criteria:** exploring the demo app produces a correct app map;
generated scenarios validate and are reviewable/selectable in the UI; token
budgets stop runaway runs; AI client failure modes handled (timeout, 4xx,
malformed JSON).

## Milestone 6 — Execution, reporting & history

**Modules:** Test Execution Engine (7, orchestration), Results and Reporting
(8), Test History (9).

**Scope**

- Run creation: "all approved" or explicit selected scenario ids (membership
  snapshotted into `run_scenarios`); task queueing to runners.
- Parallel scenario execution with concurrency cap; retries per policy;
  cancellation endpoint honoured by runners.
- Results persistence (`test_results`, `step_results`, `artifacts`),
  artifact serving, HTML/JSON report export.
- SSE live run progress; frontend runs page + results/report page + history
  page with filters and trends; re-run previous selection.

**Exit criteria:** full closed loop on the demo app - explore → generate →
select → run → live progress → report → history; reports exportable;
history survives restarts.

## Milestone 7 — Hardening & packaging

**Scope:** one-command local start (script/compose for PostgreSQL),
installer notes for Windows, performance pass (exploration budgets, runner
concurrency), security review against SECURITY.md checklist, documentation
polish, version tagging.

**Exit criteria:** a fresh Windows machine can go from clone to running
platform (backend + frontend + runner + DB) using only documented commands.
