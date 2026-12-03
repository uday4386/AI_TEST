# Frontend — AI Autonomous Testing Platform

React + Vite + TypeScript single-page app: the control-plane UI for
registering applications, storing credentials, and (from M4–M6) exploring,
generating, running and reporting tests. **Milestone 3 delivered.**

## Stack (delivered)

| Concern | Choice |
|---|---|
| Build | Vite 6 + TypeScript (strict, `noEmit` typecheck gate) |
| UI | React 19 |
| Routing | React Router 7 |
| Server state | TanStack Query 5 (cache, polling, mutations, `keepPreviousData` pagination) |
| Forms | react-hook-form + Zod via `@hookform/resolvers` |
| Styling | Hand-rolled design system: CSS custom properties (`src/styles/`), no component library |
| API access | Relative `/api/v1`; Vite dev-server proxy → `http://127.0.0.1:8000` |
| Tests | Vitest 3 + Testing Library (jsdom) — 32 tests |

## Run it

Requires Node 20+ and the backend running on `:8000`
(see [../docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md)).

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173  (proxies /api → :8000)
```

Other scripts:

```bash
npm test             # Vitest run (jsdom)
npm run test:watch   # watch mode
npm run build        # tsc --noEmit + production bundle into dist/
npm run preview      # serve the production bundle locally
```

The dev server binds `0.0.0.0:5173` with `allowedHosts` enabled, so it also
works behind LAN hosts, tunnels or preview proxies.

Optional override: `VITE_API_BASE_URL` (see [.env.example](.env.example)) —
the default relative `/api/v1` needs no configuration.

## Pages (M3)

| Route | Page | Contents |
|---|---|---|
| `/` | Dashboard | Live readiness checks (database, credential vault, AI provider, runner auth), backend identity + uptime, recently updated applications |
| `/applications` | Applications | Register / edit / archive, live connectivity probes (status + latency), client-side filter, server-side pagination, include-archived toggle |
| `/applications/:id` | Application detail | Overview + scope, connectivity panel with re-probe, **Credentials** tab (vault, write-only secret inputs, revoke), **Auth profiles** tab (method, login URL, credential binding, JSON config) |
| `/settings` | Settings | Configuration state and the env-var token/key story (secrets are never typed into the UI) |
| `*` | 404 | Route not found |

M5 adds the explorer + scenarios pages; M6 adds runs, results/reports and
history ([../docs/ROADMAP.md](../docs/ROADMAP.md)).

## Design rules

- **Secrets are write-only.** `SecretInput` never displays stored values;
  editing a credential with a blank password keeps the stored secret. The API
  never returns secret material (docs/SECURITY.md §1).
- **Errors are actionable.** Every failure surfaces the backend error `code`
  and `request_id` (toast for mutations, `ErrorState` panel for queries), and
  422s are mapped back onto the offending form field (`duplicate_name` →
  name, `invalid_target_url` / `scope_violation` → base URL).
- **Client validation mirrors the backend.** Zod schemas in `src/lib/validation.ts`
  track the Pydantic constraints; the server stays the source of truth.
- **Relative URLs only.** Browser code never calls `localhost` directly — the
  dev proxy (or any same-origin deployment) forwards `/api/v1`. No CORS config
  needed, and the readiness endpoint's 503 "degraded" payload is parsed as
  data, not an error.
- **Central query keys.** `src/lib/queryKeys.ts`; invalidating `['applications']`
  refreshes list, detail, credentials and auth profiles together.

## Structure

```
src/
├── api/          client.ts (fetch wrapper + ApiError), endpoints.ts,
│                 types.ts (TypeScript mirrors of the backend schemas)
├── components/   AppLayout, PageHeader, forms (Application / Credential /
│                 AuthProfile), CredentialsTab, AuthProfilesTab, Modal,
│                 ConfirmDialog, SecretInput, Field, badges, states,
│                 Pagination, toasts
├── lib/          format.ts, validation.ts (Zod), queryKeys.ts
├── pages/        Dashboard, Applications, ApplicationDetail, Settings, NotFound
├── styles/       tokens.css, base.css, components.css
└── test/         setup.ts, fetchStub.ts (duck-typed fetch stub), fixtures.ts,
                  render.tsx (providers + router)
```

Tests are colocated as `src/**/*.test.ts(x)`.

## Testing status

32 Vitest + Testing Library tests cover the API-client contract (error
envelope parsing, param encoding, 204s, allowed error statuses), Zod schemas,
formatters, and app-level smoke flows: list rendering from the real `Page`
envelope, client-side filtering, invalid submit blocked before any POST,
error code + request-id surfacing, and the readiness dashboard.

The roadmap's optional Playwright browser E2E lands with M4, where the
browser binaries and the runner do too (it needs a real browser download,
which the restricted sandbox network cannot provide).
