"""Acme Demo - minimal real web application used as a test target.

Test fixture for the AI Autonomous Testing Platform (``tests/e2e/target``).
It provides a real session-based login so that:

* a human can sign in from the sandbox preview and experience what the
  platform's "application under test" looks like;
* later milestones have a deterministic target with stable selectors:
  M4 (runner login execution), M5 (AI explorer / app map), M6 (runs).

DEMO CREDENTIALS (fake - fixture only, never real secrets):

    username: demo@acme.local
    password: DemoPass!23

Run (from the repository root, backend venv active)::

    uvicorn app:app --host 0.0.0.0 --port 9000   # cwd = this directory

Sessions are in-memory tokens in an httpOnly cookie - deliberately simple;
this is a test target, not an authentication product. The login form posts
url-encoded data parsed without extra dependencies (no python-multipart).
"""

from __future__ import annotations

import secrets
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

DEMO_USERNAME = "demo@acme.local"
DEMO_PASSWORD = "DemoPass!23"

SESSION_COOKIE = "acme_demo_session"

# In-memory session store: token -> username. Fixture-only (no real auth).
_sessions: dict[str, str] = {}

app = FastAPI(
    title="Acme Demo (test target)",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

_STYLE = """
body { font-family: system-ui, sans-serif; max-width: 640px; margin: 3rem auto;
       padding: 0 1rem; color: #222; }
nav { display: flex; gap: 1rem; border-bottom: 1px solid #ddd; padding-bottom: 0.75rem;
      margin-bottom: 1.5rem; }
nav a { color: #2563eb; text-decoration: none; font-weight: 600; }
.card { border: 1px solid #ddd; border-radius: 8px; padding: 1.5rem; margin-bottom: 1rem; }
label { display: block; margin: 0.75rem 0 0.25rem; font-weight: 600; }
input { width: 100%; padding: 0.5rem; border: 1px solid #ccc; border-radius: 4px;
        box-sizing: border-box; }
button { margin-top: 1rem; padding: 0.5rem 1.25rem; background: #2563eb; color: #fff;
         border: 0; border-radius: 4px; cursor: pointer; }
.note { color: #666; font-size: 0.9rem; }
.error { color: #b91c1c; background: #fee2e2; border-radius: 4px; padding: 0.5rem 0.75rem;
         margin-bottom: 0.5rem; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 1px solid #ddd; padding: 0.4rem 0.6rem; text-align: left; }
"""


def _layout(title: str, body: str, *, logged_in: bool) -> str:
    nav = ""
    if logged_in:
        nav = (
            '<nav><a id="nav-dashboard" href="/">Dashboard</a>'
            '<a id="nav-profile" href="/profile">Profile</a>'
            '<a id="nav-logout" href="/logout">Sign out</a></nav>'
        )
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        f"<title>{title}</title><style>{_STYLE}</style></head>"
        f"<body>{nav}{body}</body></html>"
    )


def _current_user(request: Request) -> str | None:
    token = request.cookies.get(SESSION_COOKIE)
    if token is None:
        return None
    return _sessions.get(token)


def _login_form(error: str | None = None) -> str:
    error_html = (
        f'<p class="error" id="login-error">{error}</p>' if error else ""
    )
    return f"""
  <div class="card">
    <h1>Acme Demo</h1>
    <p class="note">Test target for the AI Autonomous Testing Platform sandbox.
       Demo credentials: <code>{DEMO_USERNAME}</code> / <code>{DEMO_PASSWORD}</code></p>
    <h2>Sign in</h2>
    {error_html}
    <form method="post" action="/login">
      <label for="username">Username</label>
      <input id="username" name="username" type="text" autocomplete="off" />
      <label for="password">Password</label>
      <input id="password" name="password" type="password" />
      <button id="login-submit" type="submit">Sign in</button>
    </form>
  </div>
"""


@app.get("/", response_model=None)
async def home(request: Request) -> HTMLResponse | RedirectResponse:
    user = _current_user(request)
    if user is None:
        return RedirectResponse("/login", status_code=307)
    body = f"""
  <div class="card">
    <h1>Dashboard</h1>
    <p>Welcome, <strong id="welcome-user">{user}</strong>. You are signed in.</p>
  </div>
  <div class="card">
    <h2>Recent activity</h2>
    <table>
      <tr><th>When</th><th>What</th></tr>
      <tr><td>just now</td><td>Session created</td></tr>
      <tr><td>earlier</td><td>Account provisioned for platform testing</td></tr>
    </table>
  </div>
"""
    return HTMLResponse(_layout("Acme Demo - Dashboard", body, logged_in=True))


@app.get("/login", response_model=None)
async def login_page(request: Request) -> HTMLResponse | RedirectResponse:
    if _current_user(request) is not None:
        return RedirectResponse("/", status_code=307)
    return HTMLResponse(_layout("Acme Demo - Sign in", _login_form(), logged_in=False))


@app.post("/login", response_model=None)
async def login_submit(request: Request) -> HTMLResponse | RedirectResponse:
    raw = (await request.body()).decode("utf-8")
    fields = parse_qs(raw, keep_blank_values=True)
    username = (fields.get("username") or [""])[0]
    password = (fields.get("password") or [""])[0]

    if username == DEMO_USERNAME and password == DEMO_PASSWORD:
        token = secrets.token_urlsafe(32)
        _sessions[token] = username
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
        return response

    # Constant-time-ish comparison is irrelevant for a fixture; wrong input
    # re-renders the form with an error (no user enumeration nuance needed).
    return HTMLResponse(
        _layout(
            "Acme Demo - Sign in",
            _login_form(error="Invalid username or password."),
            logged_in=False,
        ),
        status_code=401,
    )


@app.get("/profile", response_model=None)
async def profile(request: Request) -> HTMLResponse | RedirectResponse:
    user = _current_user(request)
    if user is None:
        return RedirectResponse("/login", status_code=307)
    body = f"""
  <div class="card">
    <h1>Profile</h1>
    <table>
      <tr><th>Username</th><td id="profile-username">{user}</td></tr>
      <tr><th>Role</th><td>Demo user</td></tr>
      <tr><th>Environment</th><td>Sandbox test target</td></tr>
    </table>
  </div>
"""
    return HTMLResponse(_layout("Acme Demo - Profile", body, logged_in=True))


@app.get("/logout", response_model=None)
async def logout(request: Request) -> RedirectResponse:
    token = request.cookies.get(SESSION_COOKIE)
    if token is not None:
        _sessions.pop(token, None)
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response
