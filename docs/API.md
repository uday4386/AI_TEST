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
- Authentication: none in M1 (local single-user). M3 adds an optional
  platform token (`Authorization: Bearer <token>`). Runner endpoints always
  require `X-Runner-Token`.
- Secrets are write-only: returned masked (`"********"`) or omitted entirely.

**Milestone column** shows where each endpoint group lands. ✅ = implemented
now.

## Health & metadata

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| GET | `/` | - | ✅ M1 | Service metadata (name, version, links). Not in OpenAPI. |
| GET | `/api/v1/health` | - | ✅ M1 | Liveness: status, app identity, UTC timestamp, uptime seconds. |
| GET | `/api/v1/health/ready` | - | M2 | Readiness: database connectivity, AI provider configured, runner fleet status. |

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
| GET | `/api/v1/applications` | platform | M2 | List registered applications. |
| POST | `/api/v1/applications` | platform | M2 | Register app: `name`, `base_url`, `scope` (allowed hosts/path patterns). |
| GET | `/api/v1/applications/{id}` | platform | M2 | Detail. |
| PATCH | `/api/v1/applications/{id}` | platform | M2 | Update name/scope/status. |
| DELETE | `/api/v1/applications/{id}` | platform | M2 | Archive (soft delete). |
| POST | `/api/v1/applications/{id}/verify` | platform | M2 | Real connectivity probe (HTTP HEAD/GET, latency, TLS info); result persisted. |

## Credentials & auth profiles (module 2)

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| GET | `/api/v1/applications/{id}/credentials` | platform | M2 | List (secrets masked, never plaintext). |
| POST | `/api/v1/applications/{id}/credentials` | platform | M2 | Create: `label`, `username`, `password` (write-only, Fernet-encrypted at rest). |
| PATCH | `/api/v1/applications/{id}/credentials/{cid}` | platform | M2 | Update label/username/password. |
| DELETE | `/api/v1/applications/{id}/credentials/{cid}` | platform | M2 | Revoke. |
| GET | `/api/v1/applications/{id}/auth-profiles` | platform | M2 | List login strategies. |
| POST | `/api/v1/applications/{id}/auth-profiles` | platform | M2 | Create: `login_url`, `method` (`form/basic/token`), selector/field `config`, optional `credential_id`. |
| PATCH | `/api/v1/applications/{id}/auth-profiles/{pid}` | platform | M2 | Update. |
| DELETE | `/api/v1/applications/{id}/auth-profiles/{pid}` | platform | M2 | Delete. |
| POST | `/api/v1/applications/{id}/auth-profiles/{pid}/test` | platform | M4 | Queue a `verify_login` task; runner attempts a real login and reports success/failure + screenshot. |

## Exploration (module 4)

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| POST | `/api/v1/applications/{id}/explorations` | platform | M5 | Start exploration (`config`: depth, page/token budgets, path filters). |
| GET | `/api/v1/applications/{id}/explorations` | platform | M5 | List with status/stats. |
| GET | `/api/v1/explorations/{id}` | platform | M5 | Detail incl. stats (pages, tokens, duration). |
| GET | `/api/v1/explorations/{id}/app-map` | platform | M5 | Pages + features graph discovered. |
| GET | `/api/v1/explorations/{id}/events` | platform | M5 | SSE stream: progress events (page visited, features found, done). |
| POST | `/api/v1/explorations/{id}/cancel` | platform | M5 | Cancel running exploration. |

## Scenarios (modules 5 & 6)

| Method | Path | Auth | Milestone | Description |
|---|---|---|---|---|
| POST | `/api/v1/applications/{id}/scenarios/generate` | platform | M5 | AI-generate scenarios from an exploration/app map (or all features); validated before persistence. |
| GET | `/api/v1/applications/{id}/scenarios` | platform | M5 | List/filter by `status`, `category`, `selected`. |
| GET | `/api/v1/scenarios/{id}` | platform | M5 | Detail incl. structured steps + rationale. |
| PATCH | `/api/v1/scenarios/{id}` | platform | M5 | Edit title/steps/status/`selected` (approve, reject, archive, select/deselect). |
| POST | `/api/v1/scenarios/{id}/approve` | platform | M5 | status → approved. |
| POST | `/api/v1/scenarios/{id}/reject` | platform | M5 | status → rejected. |
| POST | `/api/v1/applications/{id}/scenarios/select` | platform | M5 | Bulk select/deselect by ids. |
| DELETE | `/api/v1/scenarios/{id}` | platform | M5 | Archive. |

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

All require `X-Runner-Token`. Implemented from Milestone 4.

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/runner/heartbeat` | `{runner_id, capabilities}`; extends leases of owned tasks. |
| POST | `/api/v1/runner/tasks/lease` | Claim next `pending` task (`FOR UPDATE SKIP LOCKED`); 204 when none. |
| POST | `/api/v1/runner/tasks/{tid}/progress` | Stream step results during execution. |
| POST | `/api/v1/runner/tasks/{tid}/complete` | Final status + summary. |
| POST | `/api/v1/runner/tasks/{tid}/fail` | Failure with error detail. |
| POST | `/api/v1/runner/artifacts` | Multipart upload (screenshot/trace/log); returns artifact id. |
