# Security Design

Threat model: **local single-user tool**. The backend, runner, database and
browser all run on the user's own machine, usually on a trusted home/office
network. The main risks we design against:

1. Credential leakage (at rest, in logs, in API responses, in artifacts).
2. The platform being pointed at hosts it should not touch (SSRF-style
   mistakes, exploration drift beyond the authorised scope).
3. Unauthorized control of the local API (another process/user on the same
   machine, or a compromised browser tab hitting localhost).
4. Secrets in version control or crash dumps.

## 1. Credential storage (Authentication Manager vault)

**At rest.** Passwords/secret material in `credentials.secret_encrypted`
are encrypted with **Fernet** (AES-128-CBC + HMAC-SHA256, authenticated
encryption) before hitting PostgreSQL. The master key comes from
`ATP_MASTER_KEY` (environment or `.env`, never committed).

- Key generation:
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- The vault service (`app/services/vault.py`, M2) is the only code path that
  decrypts; it is used at login-execution time inside the runner's task
  context and never persisted decrypted.
- **Roadmap hardening:** per-credential data encryption keys wrapped by the
  master key (envelope encryption), and a Windows **DPAPI** key provider so
  the master key never exists as a plaintext env value on the user's machine
  (DPAPI is the right final answer for a local-only Windows tool; Fernet +
  env stays the cross-platform default).

**Playwright `storageState`** (captured session cookies/tokens) is secret
material too: stored under the artifact directory outside version control,
listed in `artifacts` with `type='snapshot'`, deletable via API, and
TTL-invalidated when an auth profile is rotated or a credential revoked.

**In API responses.** Secrets are write-only: `POST/PATCH` accept them,
`GET` never returns them (masked placeholder only). The same rule applies to
`config` fields of auth profiles that might embed tokens.

**In logs.** A redaction filter (M2, `app/core/logging.py`) masks values of
keys matching `password|secret|token|api_key|authorization|cookie` in both
plain-text and JSON log records. AI prompts are logged at DEBUG only, with
captured page content truncated and secret-bearing headers stripped.

## 2. Target URL policy (Application Connection)

Every user-supplied URL (application `base_url`, exploration start, login
URL) passes a validator before any request is made:

- Scheme restricted to `http`/`https`.
- **Blocked:** cloud instance-metadata endpoints (`169.254.169.254`,
  `fd00:ec2::254`, `metadata.google.internal`), and hosts explicitly
  deny-listed in config.
- **Allowed (the intended use case):** loopback (`localhost`, `127.0.0.0/8`,
  `::1`) and private ranges (`10/8`, `172.16/12`, `192.168/16`, `fd00::/8`),
  plus any public host the user explicitly registers.
- **Scope enforcement:** each application carries a `scope` document
  (allowed hosts, path prefixes). Exploration and execution refuse to leave
  scope; the AI explorer receives the scope in its system prompt *and* the
  crawl engine enforces it programmatically (prompt is advisory, code is the
  boundary).

## 3. Local API access control

- M1–M2: backend binds `127.0.0.1` by default (loopback only), so remote
  machines cannot reach it.
- Implemented in M2: optional platform token (`ATP_PLATFORM_TOKEN`) checked
  as `Authorization: Bearer` (constant-time compare) for UI-facing
  endpoints; when unset, the API stays open on loopback (documented
  trade-off for a zero-config local tool). Health endpoints are never
  guarded. M3 consumes it from the frontend.
- CORS restricted to configured origins (default: local Vite dev/preview
  ports). No wildcard origin combined with credentials.
- Runner endpoints (`/api/v1/runner/*`) require `X-Runner-Token`
  (`ATP_RUNNER_TOKEN`), independent of platform auth, rotatable by restart.

## 4. Runner process security

- The runner holds decrypted credentials only in memory for the duration of
  one task; contexts are closed and states cleared afterwards.
- Artifacts (screenshots/traces) may contain page content - they are stored
  under `backend/artifacts/` (gitignored), served only through the
  authenticated artifact endpoint, and prunable per run.
- Trace files include headers with cookies; they are treated with the same
  secret handling as `storageState` and never uploaded anywhere by default.

## 5. AI provider handling ✅ (implemented in M5)

- `ATP_AI_API_KEY` is a `SecretStr`; masked in `public_summary()`, redacted
  in logs, never sent to the frontend. `AIClient.from_settings` refuses to
  build without a key/model (503 `ai_not_configured`), so no partial
  configuration can leak.
- Only the data needed for the task is sent to the model (DOM summaries,
  feature lists) - never stored credentials. The DOM snapshot extractor
  (`app/runner/snapshot.py`) captures **structural facts only** (headings,
  nav links, buttons, form field *definitions*, select options); input
  values are never captured, and `normalize_snapshot` strips a stray top-level
  `value` key defensively so a changed extractor can never persist a secret.
  Verified by `test_snapshot.py` and the gated browser E2E
  (`test_explore_crawls_target_and_uploads_snapshots` asserts no password
  bytes appear in any uploaded snapshot).
- Scenario prompts instruct the model to use the literal placeholder
  `<CREDENTIAL>` for sensitive fields; generated steps are schema-validated
  before persistence and never carry stored secrets.
- Requests go over HTTPS to the configured OpenRouter-compatible endpoint;
  the API key travels only in the `Authorization` header.
- Budget caps (`max_tokens`, `max_pages`, `depth`) are validated and bounded
  server-side at `POST …/explorations`; the synthesis loop stops AI calls
  once the token budget is exhausted and records skipped pages in
  `stats.errors`.

## 6. Version control hygiene

- `.env` is gitignored; only `.env.example` (no real values) is committed.
- Test fixtures generate ephemeral keys; no real secrets in tests.
- Pre-M2 review step: `git grep` for secret patterns added to the M7
  hardening checklist.

## 7. Security checklist per milestone

| Milestone | Adds | Checklist item |
|---|---|---|
| M1 | config/logging | secrets masked in summary & repr ✅ |
| M2 | vault, URL policy, redaction | ✅ ciphertext verified in PG (Fernet `gAAAA…`, plaintext absent); redaction filter active in logs; URL/scope validator unit-tested; platform token implemented early (constant-time compare); write-only secret APIs |
| M3 | frontend secret handling | no secret in localStorage beyond session token; CORS locked to configured origins |
| M4 | runner | ✅ implemented: runner token has **no open mode** (503 `runner_not_configured` when `ATP_RUNNER_TOKEN` unset); vault credentials are decrypted into the lease response only - never persisted in `runner_tasks.payload`, never logged; artifact uploads are type-whitelisted, size-capped (64 MiB), name-sanitized and path-traversal-guarded, stored under the gitignored artifact root; `storageState` is accepted per task and kept in memory only. Per-run artifact pruning lands with the M6 run lifecycle. |
| M5 | AI integration | ✅ implemented: AI key is `SecretStr`, masked/never sent to the frontend, and the client refuses to build without it (503 `ai_not_configured`); DOM snapshots capture structure only - input values never captured, stray `value` keys stripped (unit + browser-E2E tested); scenario prompts use the `<CREDENTIAL>` placeholder and generated steps are schema-validated before persistence (no stored secrets in prompts); token/page/depth budgets validated + bounded server-side, synthesis stops on budget exhaustion. |
| M6 | reporting | artifact authz; report export contains no secrets |
