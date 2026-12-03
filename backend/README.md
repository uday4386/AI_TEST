# Backend — AI Autonomous Testing Platform

FastAPI control plane for the platform: REST API, configuration, logging, and
(milestone 2+) persistence. The Playwright-based local test runner lives in
[`app/runner`](app/runner) and is executed as a separate process
(`python -m app.runner`) from milestone 4 onwards.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # Linux/macOS
pip install -e ".[dev]"
copy .env.example .env            # Windows  (cp on Linux/macOS)
uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000/docs and http://127.0.0.1:8000/api/v1/health.

Full setup instructions, conventions and troubleshooting:
[docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md).
