# Frontend — AI Autonomous Testing Platform

React + Vite + TypeScript single-page app. **Scaffolded in Milestone 3**
(see [../docs/ROADMAP.md](../docs/ROADMAP.md)); this README fixes the planned
scope so the backend API contract is designed against it now.

## Planned stack

| Concern | Choice |
|---|---|
| Build | Vite + React + TypeScript |
| Routing | React Router |
| Server state | TanStack Query (cache, polling/SSE integration) |
| Forms | react-hook-form + Zod |
| Styling | Plain CSS modules or a light component library (decided at M3 kickoff) |
| API access | Relative `/api/v1` base URL with Vite dev-server proxy to the backend |

## Planned pages

| Page | Route | Purpose | Milestone |
|---|---|---|---|
| Dashboard | `/` | Application overview, recent runs, runner status | M3 |
| Applications | `/applications`, `/applications/:id` | Register/edit apps, connectivity verify, credentials & auth profiles (write-only secrets) | M3 |
| Explorer | `/applications/:id/explore` | Start exploration, live progress (SSE), app-map viewer (pages/features) | M5 |
| Scenarios | `/applications/:id/scenarios` | Review generated scenarios, filters, approve/reject, select/deselect, regenerate | M5 |
| Runs | `/applications/:id/runs`, `/runs/:id` | Create run (all approved / selected), live progress, cancel | M6 |
| Results & Reports | `/runs/:id/results` | Step timeline, screenshots/traces, HTML/JSON export | M6 |
| History | `/history` | Past runs, filters, pass-rate trends, re-run | M6 |
| Settings | `/settings` | AI provider status, runner fleet, platform token | M3 (shell) / M5 (AI) |

## Planned shared components

`AppLayout` + nav sidebar · `AppCard` · `StatusBadge` · `ScenarioTable` ·
`ScenarioEditorDrawer` · `RunProgressStream` (SSE consumer) · `StepTimeline` ·
`ArtifactViewer` (screenshot/trace) · `SecretInput` (write-only) ·
`ConfirmDialog` · `ErrorState`/`LoadingState` · paginated `DataTable`.

## Scaffold commands (executed at Milestone 3)

```bash
npm create vite@latest . -- --template react-ts
npm install
npm install react-router-dom @tanstack/react-query react-hook-form zod
```

Dev server runs on `http://localhost:5173` (already in the backend's default
CORS allowlist) with a proxy entry for `/api` → `http://127.0.0.1:8000`.
