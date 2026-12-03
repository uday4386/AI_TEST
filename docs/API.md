# REST API Reference (planned surface + current implementation)

Base path: `/api/v1` · Interactive docs: `/docs` · OpenAPI schema:
`/openapi.json`

**Conventions**

- JSON request/response bodies; Pydantic models are the contract.
- Every request/response carries `X-Request-ID` (generated or echoed). The
  same id appears on every backend log line for that request.
- Errors use the envelope (from Milestone 2):
  `{"error": {"code": str, "message": str, "details": object|null, "request_id": str}}`.
- Collection endpoints are paginated: `?limit=50&offset=0` with a
  `{"items": [...], "total": n}` envelope.
- Authentication: optional platform token implemented in Milestone 2
  (`ATP_PLATFORM_TOKEN` → `Authorization: Bearer <token>`); when unset the
  API stays open on loopback (zero-config local default). Health endpoints
  are never guarded. Runner endpoints will require `X-Runner-Token` (M4).
- Secrets are write-only: returned masked (`"********"`) or omitted entirely.

**Milestone column** shows where each endpoint group lands. ✅ = implemented
now.

## Health & metadata

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| GET | `/` | - | ✅ M1 | Service metadata (name, version, links). Not in OpenAPI. |
| GET | `/api/v1/health` | - | ✅ M1 | Liveness: status, app identity, UTC timestamp, uptime seconds. |
| GET | `/api/v1/health/ready` | - | ✅ M2 | Readiness: live database probe (503 `degraded` on failure) + vault/AI/runner configuration state. |

### `GET /api/v1/health` — current response (200)

```json
{
  "status": "ok",
  "app": {
    "name": "AI Autonomous Testing Platform",
    "version": "0.1.0",
    "environment": "development"
  },
  "timestamp": "2026-12-03T10:52:31.884213Z",
  "uptime_seconds": 12.481
}
```

## Applications (module 1)

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| GET | `/api/v1/applications` | platform | ✅ M2 | List registered applications (`limit`/`offset`/`include_archived`; `Page` envelope). |
| POST | `/api/v1/applications` | platform | ✅ M2 | Register app: `name`, `base_url` (URL-policy validated), `scope` (allowed hosts/path patterns). 409 `duplicate_name`; 422 `invalid_target_url`. |
| GET | `/api/v1/applications/{id}` | platform | ✅ M2 | Detail incl. `last_verification`. |
| PATCH | `/api/v1/applications/{id}` | platform | ✅ M2 | Update name/base_url/description/status/scope (base_url revalidated against scope → 422 `scope_violation`). |
| DELETE | `/api/v1/applications/{id}` | platform | ✅ M2 | Archive (soft delete; detail still returns the archived row). |
| POST | `/api/v1/applications/{id}/verify` | platform | ✅ M2 | Real HTTP GET probe from this machine (localhost/LAN reachable); persists result; returns `{url, reachable, status_code, latency_ms, error, checked_at}`. |

## Credentials & auth profiles (module 2)

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| GET | `/api/v1/applications/{id}/credentials` | platform | ✅ M2 | List (secrets masked, never plaintext; revoked included with `revoked_at`). |
| POST | `/api/v1/applications/{id}/credentials` | platform | ✅ M2 | Create: `label`, `username`, `password` (write-only, Fernet-encrypted at rest). 503 `vault_not_configured` without `ATP_MASTER_KEY`. |
| GET | `/api/v1/applications/{id}/credentials/{cid}` | platform | ✅ M2 | Detail (metadata only). |
| PATCH | `/api/v1/applications/{id}/credentials/{cid}` | platform | ✅ M2 | Update label/username/password/auth_type (password re-encrypts). |
| DELETE | `/api/v1/applications/{id}/credentials/{cid}` | platform | ✅ M2 | Revoke (stamps `revoked_at`; ciphertext kept for audit). |
| GET | `/api/v1/applications/{id}/auth-profiles` | platform | ✅ M2 | List login strategies. |
| POST | `/api/v1/applications/{id}/auth-profiles` | platform | ✅ M2 | Create: `login_url` (URL-policy validated), `method` (`form/basic/token`), selector/field `config`, optional `credential_id` (must belong to the app → 422 `invalid_credential`). |
| GET/PATCH/DELETE | `/api/v1/applications/{id}/auth-profiles/{pid}` | platform | ✅ M2 | Detail / update / hard delete. |
| POST | `/api/v1/applications/{id}/auth-profiles/{pid}/test` | platform | ✅ M4 | Queue a `verify_login` task (202); runner attempts a real login and reports success/failure + screenshot artifact. |

## Exploration (module 4) ✅ M5

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| POST | `/api/v1/applications/{id}/explorations` | platform | ✅ M5 | Start exploration (202): `config` = `start_url` (defaults to base_url), `max_pages` (1–200), `depth` (0–6), `max_tokens` (1k–5M), `path_filters` (absolute prefixes), `auth_profile_id`. Unknown keys / out-of-scope URLs / bad budgets → 422 `invalid_exploration_config` (schema-level violations → `validation_error`). Queues an `explore` runner task. |
| GET | `/api/v1/applications/{id}/explorations` | platform | ✅ M5 | List with status/stats (filter `status`, `limit`, `offset`). |
| GET | `/api/v1/explorations/{id}` | platform | ✅ M5 | Detail incl. stats (pages, features, tokens, per-page errors, prompt versions, AI model). |
| GET | `/api/v1/explorations/{id}/app-map` | platform | ✅ M5 | Pages + features discovered (empty until the exploration completes). |
| GET | `/api/v1/explorations/{id}/events` | platform | ✅ M5 | **SSE** (`text/event-stream`) progress: `progress` events (status, pages, features, total_tokens) on every change, then `done`/`timeout`. Polls the DB (single-instance tool). |
| POST | `/api/v1/explorations/{id}/cancel` | platform | ✅ M5 | Cancel a queued/running exploration: cancels the runner task **and** signals any in-flight AI synthesis. Idempotent on terminal states. |

> **Exploration lifecycle.** `POST` queues an `explore` task (202). A runner
> leases it, crawls within the app scope, uploads one `snapshot` artifact per
> page (DOM summary, **never input values**) and completes. The backend then
> runs AI synthesis as a background task: each snapshot is analysed with the
> versioned explorer prompt, validated against a strict schema (bounded
> self-healing retry), and persisted as `pages` + `features`. Statuses:
> `queued → running → completed | failed | cancelled`. If no AI provider is
> configured, synthesis fails the exploration with `ai_not_configured` in
> `stats.error` (the crawl artifacts are still kept).

## Scenarios (modules 5 & 6) ✅ M5

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| POST | `/api/v1/applications/{id}/scenarios/generate` | platform | ✅ M5 | Queue AI generation (202) from a **completed** exploration: `{exploration_id, category?}`. Not-completed → 409 `exploration_not_completed`. Queues a `generate_scenarios` task (runner-executed). |
| GET | `/api/v1/applications/{id}/scenarios` | platform | ✅ M5 | List/filter by `status`, `category`, `selected`, `exploration_id` (bad filter → 422 `invalid_status`/`invalid_category`). |
| GET | `/api/v1/scenarios/{id}` | platform | ✅ M5 | Detail incl. structured steps + rationale. |
| PATCH | `/api/v1/scenarios/{id}` | platform | ✅ M5 | Edit `title`/`category`/`priority`/`rationale`/`selected`/`steps`/`status`. Step lists are re-validated against the runner action language (422 `validation_error`); illegal status transitions → 409 `invalid_transition`. |
| POST | `/api/v1/scenarios/{id}/approve` | platform | ✅ M5 | status → approved. |
| POST | `/api/v1/scenarios/{id}/reject` | platform | ✅ M5 | status → rejected. |
| POST | `/api/v1/applications/{id}/scenarios/select` | platform | ✅ M5 | Bulk-select by `scenario_ids` for the next run; deselects the rest of the app's selection set. Archived scenarios are skipped. Unknown ids → 404. |
| DELETE | `/api/v1/scenarios/{id}` | platform | ✅ M5 | Archive (soft delete; restorable to `draft`). |
| GET | `/api/v1/scenarios/tasks/{task_id}` | platform | ✅ M5 | Generation-task status + result summary (created ids, quarantined specs, token usage, model, prompt version). |
| POST | `/api/v1/scenarios/tasks/{task_id}/cancel` | platform | ✅ M5 | Cancel a pending/leased generation task (never touches the exploration). |

> **Generation validation.** Generated scenarios are validated **before**
> persistence: the strict-JSON batch is checked against the shared step
> schema (`app/schemas/steps.py`, the same action language the runner
> executes). Invalid output triggers a bounded self-healing retry (the
> validation error is fed back to the model); survivors are deduped
> (intra-batch + against existing scenarios) and persisted as `draft`. Specs
> that still fail are **quarantined** with their errors and never executed.

## Test runs, results, history (modules 7–9)

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| POST | `/api/v1/applications/{id}/test-runs` | platform | M6 | Create run: `{"all_approved": true}` or `{"scenario_ids": [...]}`. Membership snapshotted; tasks queued to runners. |
| GET | `/api/v1/applications/{id}/test-runs` | platform | M6 | Run history with summaries (filters: status, date). |
| GET | `/api/v1/test-runs/{rid}` | platform | M6 | Detail: status, summary, scenario list. |
| GET | `/api/v1/test-runs/{rid}/events` | platform | M6 | SSE live progress (run + per-scenario status changes). |
| POST | `/api/v1/test-runs/{rid}/cancel` | platform | M6 | Cancel queued/running work. |
| POST | `/api/v1/test-runs/{rid}/rerun` | platform | M6 | New run from the same scenario membership. |
| GET | `/api/v1/test-runs/{rid}/results` | platform | M6 | Per-scenario results with step detail + artifacts. |
| GET | `/api/v1/artifacts/{aid}/content` | platform | M6 | Serve stored screenshot/trace/log file. |
| GET | `/api/v1/test-runs/{rid}/report` | platform | M6 | Export: `?format=html|json` self-contained report. |
| GET | `/api/v1/history/stats` | platform | M6 | Aggregates for trend views (pass rate over time, durations). |

## Runner protocol (internal, module 3/7)

All require `X-Runner-Token` (✅ M4). There is **no open mode**: with
`ATP_RUNNER_TOKEN` unset these endpoints answer 503 `runner_not_configured`
(the protocol can hand out decrypted credentials in lease responses, so it
is never left unguarded - docs/SECURITY.md §3).

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/runner/heartbeat` | ✅ M4 `{runner_id, capabilities}`; extends leases of owned tasks; returns `{runner_id, refreshed, server_time}`. |
| POST | `/api/v1/runner/tasks/lease` | ✅ M4 Claim next `pending` task (`FOR UPDATE SKIP LOCKED` on PostgreSQL); 204 when none. Increments `attempts` per claim. |
| POST | `/api/v1/runner/tasks/{tid}/progress` | ✅ M4 Stream step results (`step_results` upserted by `step_index`); first call flips `leased` → `running`. |
| POST | `/api/v1/runner/tasks/{tid}/complete` | ✅ M4 Final status + `summary` JSON (e.g. `{"success": true, "steps_passed": 6}`). |
| POST | `/api/v1/runner/tasks/{tid}/fail` | ✅ M4 Failure with error detail; `retryable: true` re-queues while attempts remain. |
| POST | `/api/v1/runner/artifacts` | ✅ M4 Multipart (`task_id`, `type`, `file`); 64 MiB cap; returns `{id, type, size_bytes}`. |

### Task queue reads (platform-facing)

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/v1/runner-tasks` | platform | ✅ M4 List tasks (filters: `application_id`, `status`, `limit`, `offset`); returns `{items, total}`. |
| GET | `/api/v1/runner-tasks/{tid}` | platform | ✅ M4 Task detail: kind, status, attempts, `summary`, `error`, timestamps. |

Lease semantics (docs/ARCHITECTURE.md §8): leases last
`ATP_TASK_LEASE_SECONDS` (default 120) and are extended by heartbeats; a
lapsed lease returns the task to `pending`, and tasks past
`ATP_TASK_MAX_ATTEMPTS` (default 3) are marked `failed`. Reporting on a
task you do not own answers 409 `task_not_owned`. When a task payload
references `credential_id`, the lease response additionally carries the
decrypted `credential` (`username`/`secret`/`auth_type`) - **in memory only,
never persisted** into `runner_tasks.payload` or logs (docs/SECURITY.md §4).
