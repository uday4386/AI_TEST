# Demo Target App (test fixture)

A minimal **real** web application used as the target under test for the AI
Autonomous Testing Platform's own end-to-end testing. Introduced early as a
sandbox demo aid; Milestone 4 expands it (more pages, forms with validation,
CRUD flows) per [docs/ROADMAP.md](../../../docs/ROADMAP.md).

It is **not** part of the platform - it is test infrastructure, kept
dependency-light (FastAPI + stdlib form parsing only).

## Demo credentials (fake, fixture-only)

| Field | Value |
|---|---|
| Username | `demo@acme.local` |
| Password | `DemoPass!23` |

These exist so a human (or the future runner, M4) can perform a real login
against a known target. Never use real credentials here.

## Run

```bash
# from this directory, with the backend venv active (fastapi + uvicorn)
uvicorn app:app --host 0.0.0.0 --port 9000
```

## Routes & stable selectors (contract for M4-M6)

| Route | Behaviour | Key selectors |
|---|---|---|
| `GET /` | Dashboard when signed in; else 307 → `/login` | `#welcome-user`, `#nav-dashboard` |
| `GET /login` | Sign-in form | `#username`, `#password`, `#login-submit`, `#login-error` (on failure) |
| `POST /login` | Validates demo credentials; sets httpOnly session cookie (303 → `/`); 401 + error on bad input | - |
| `GET /profile` | Profile table when signed in | `#profile-username` |
| `GET /logout` | Clears session; 303 → `/login` | `#nav-logout` |

Sessions are in-memory tokens (`acme_demo_session` cookie) - intentionally
simple; this fixture models "an application with a login", not real auth.

## Role in the roadmap

- **Now**: sandbox demo + manual browser testing of the platform's
  connectivity probe and credential vault against a real login page.
- **M4**: runner login execution (`verify_login` tasks) drives this form via
  auth-profile selectors; failure screenshots captured here.
- **M5**: AI explorer builds the app map from these pages.
- **M6**: demo runs execute generated scenarios (login → dashboard →
  profile) end-to-end deterministically.
