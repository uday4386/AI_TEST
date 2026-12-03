# Development Roadmap

Phased delivery plan for the AI Autonomous Testing Platform. Each milestone
ends with runnable, tested software - no milestone ships stubs of its own
deliverables. Module numbers refer to the nine initial modules in
[ARCHITECTURE.md](ARCHITECTURE.md) §5.

| Milestone | Theme | Status |
|---|---|---|
| M1 | Foundation | ✅ complete |
| M2 | Data layer & application registry | next |
| M3 | Frontend foundation | planned |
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

## Milestone 2 — Data layer & application registry

**Modules:** Application Connection (1), Authentication Manager vault (2).

**Scope**

- PostgreSQL integration: SQLAlchemy 2.0 engine/session, Alembic baseline
  migration implementing the full schema in ARCHITECTURE.md §6.
- `applications` CRUD API + real connectivity verification (HTTP probe with
  scope/SSRF-safe URL validation, incl. loopback/private-range policy).
- Credential vault: Fernet encryption at rest, master-key management,
  write-only secret API semantics, log redaction filter.
- `auth_profiles` CRUD (login strategy definitions).
- Optional platform API token for UI calls; `X-Runner-Token` plumbing.
- Tests: unit (vault, URL validator, redaction) + integration (all M2
  endpoints against a disposable database).

**Exit criteria:** `alembic upgrade head` on a clean database; register an
application, store a credential (ciphertext verified in DB), verify
connectivity end-to-end; suite green in CI-like local runs.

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
