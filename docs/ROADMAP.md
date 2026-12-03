# Development Roadmap

Phased delivery plan for the AI Autonomous Testing Platform. Each milestone
ends with runnable, tested software - no milestone ships stubs of its own
deliverables. Module numbers refer to the nine initial modules in
[ARCHITECTURE.md](ARCHITECTURE.md) §5.

| Milestone | Theme | Status |
|---|---|---|
| M1 | Foundation | ✅ complete |
| M2 | Data layer & application registry | ✅ complete |
| M3 | Frontend foundation | ✅ complete |
| M4 | Browser automation & runner | ✅ complete |
| M5 | AI explorer & scenario generation | ✅ complete |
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

## Milestone 3 — Frontend foundation ✅

**Modules:** none directly; UI for M2 capabilities.

**Scope (delivered)**

- Vite 6 + React 19 + TypeScript (strict) scaffold in `frontend/`; React
  Router 7 routes (Dashboard, Applications, Application detail, Settings,
  404); sidebar layout with live backend-status dot; hand-rolled CSS design
  system (tokens/base/components); dev proxy `/api` → `http://127.0.0.1:8000`
  (relative URLs only — no CORS, no localhost calls from browser code).
- TanStack Query 5 server state: central query keys with `['applications']`
  subtree invalidation, `keepPreviousData` pagination, 30 s readiness
  polling. Typed API client mirroring the M2 schemas; `ApiError` carries
  status/code/details/request-id from the error envelope; readiness 503
  (degraded) parsed as payload, not error.
- Pages: dashboard shell (readiness checks, backend identity/uptime, recent
  applications), applications list (register/edit/archive, live verify probes
  with latency, filter, pagination), detail workspace (connectivity panel,
  credentials vault tab with write-only `SecretInput` + revoke, auth-profiles
  tab with credential binding + JSON config), settings shell (env-var config
  state, token documentation).
- Forms: react-hook-form + Zod mirroring backend Pydantic constraints;
  server 422s mapped back to fields (`duplicate_name`, `invalid_target_url`,
  `scope_violation`).
- Error/loading/empty states throughout; error toasts surface backend `code`
  + `request_id` (docs/API.md envelope).
- Tests: 32 Vitest + Testing Library tests (API contract, validation schemas,
  formatters, app-level smoke incl. client-side validation blocking bad
  POSTs). The optional Playwright browser E2E is deferred to M4, where the
  browser binaries and runner land.

**Exit criteria (met):** an application and its credentials can be registered
end-to-end in the UI against a live backend (verified in the sandbox against
the PostgreSQL-backed API and the demo target app); forms validated; strict
typecheck + production build clean.

## Milestone 4 — Browser automation & runner

**Modules:** Browser Automation Engine (3), Authentication Manager execution
(2), Test Execution Engine (7, engine core).

**Scope**

- `app/runner` process: config, heartbeat, lease loop, graceful shutdown.
- Runner REST endpoints (`/api/v1/runner/*`): heartbeat, lease, progress,
  complete/fail, artifact upload (multipart), all token-guarded.
- Playwright engine: browser/context lifecycle, `storageState` auth via
  profiles, step executor for the declarative action language, screenshots +
  traces on failure. *(Scope note: the DOM snapshot extractor moved to M5 -
  the explorer is its first consumer, and shipping it here would mean dead
  code in the runner until then.)*
- Login verification task type (`verify_login`) end-to-end.
- Demo target application under `tests/e2e/target/` (login + forms + CRUD).
  A minimal session-login fixture already exists there (introduced early as
  a sandbox demo aid); M4 expands it with forms/CRUD flows and wires the
  runner's `verify_login` tasks to its stable selectors.
- Windows notes validated in DEVELOPMENT.md.

**Exit criteria (met):** runner logs into the demo app using a stored
credential (verified live in the sandbox with a real Chromium against the
demo target), executes a hand-written scenario, uploads artifacts; results
visible via API; all lease/heartbeat edge cases tested (expiry re-queue,
attempt exhaustion, re-lease by another runner, ownership 409s, cancel at
queue level - the HTTP cancel endpoint lands with M6 run cancellation).

**Scope adjustment (reported):** the DOM snapshot extractor listed above is
deferred to M5 where the explorer consumes it; everything else in the M4
scope shipped, including the gated real-browser E2E suite
(`ATP_E2E_BROWSER=1`).

## Milestone 5 — AI explorer & scenario generation ✅

**Modules:** AI Application Explorer (4), Test Scenario Generator (5),
Scenario Selection Manager (6).

**Scope (as built)**

- OpenRouter-compatible AI client (`app/services/ai/client.py`): configurable
  base URL / `SecretStr` key / model / timeout, bounded retries with
  exponential backoff, JSON mode with one fallback when the provider rejects
  `response_format`, per-call token-usage accounting, interruptible backoff
  for cancellation. Versioned prompt library under `app/services/ai/prompts/`
  (explorer, scenario-generation few-shot, self-healing repair) with the
  model + prompt-version pair persisted on exploration stats.
- DOM snapshot extractor (`app/runner/snapshot.py`, deferred from M4):
  compact structural page summaries (headings, nav links, buttons, form field
  *definitions*, select options). Input values are never captured and a stray
  `value` key is stripped defensively (SECURITY §5). Drives the `explore`
  task handler (`run_explore`): BFS within app scope + optional path filters,
  one `snapshot` artifact uploaded per page, page/token budgets enforced.
- Exploration pipeline: `POST …/explorations` validates config (URL policy +
  scope + bounded budgets) and queues an `explore` task; on completion the
  backend synthesizes the app map (AI feature extraction per snapshot, strict
  Pydantic validation, bounded self-healing) into `pages` + `features`;
  SSE progress stream (`GET …/explorations/{id}/events`); cancel stops both
  the queued task and an in-flight synthesis.
- Scenario generation from app map: `generate_scenarios` platform task
  (runner-executed, never platform-guarded-leased); strict-JSON batch
  validated against the shared step schema, bounded self-healing, dedupe
  (intra-batch + against existing), survivors persisted as `draft`,
  invalid specs quarantined with their errors (never executed).
- Selection manager API: approve / reject / archive (soft delete) / bulk
  select (deselects the rest) / PATCH edit (steps re-validated); lifecycle
  transitions enforced (`draft ↔ approved/rejected → archived`).
- Frontend: Explorations + Scenarios tabs on the application page, an
  exploration detail page (stats + app map + generate button) and a scenario
  detail page (step review, JSON editing, lifecycle actions).

**Exit criteria — met**

- Exploring the demo app produces a correct app map: proven by
  `test_synthesize_builds_app_map` (mock provider) and the live runner crawl
  (snapshot artifacts uploaded, completion reported). The AI synthesis step
  requires a reachable provider; in the sandbox it degrades gracefully to
  `failed` + `ai_not_configured` (egress to OpenRouter is firewalled - the
  live AI run happens on the user's machine).
- Generated scenarios validate and are reviewable/selectable in the UI:
  `test_generate_end_to_end_with_mock_provider` + the Scenarios tab tests.
- Token budgets stop runaway runs: `test_synthesize_token_budget_stops_ai_calls`.
- AI client failure modes handled (timeout, 4xx, malformed JSON):
  `test_ai_client.py` (17 tests) covers each, plus self-healing and
  quarantine paths.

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
