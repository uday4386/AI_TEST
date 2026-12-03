"""Local browser test runner (Milestone 4).

A separate process (``python -m app.runner``) that leases work from the
backend API and executes scenarios with Playwright against localhost,
private-network and other authorised targets on the user's own machine.
The lease protocol, browser pool design and Windows notes are specified in
``docs/ARCHITECTURE.md`` (section "Local browser execution").

Package boundary: the runner imports **only** ``app.runner.*`` plus
stdlib/httpx/playwright - never ``app.api``, ``app.db``, ``app.models`` or
``app.services`` - so it can be copy-pasted onto another machine and stay
decoupled from the API release it talks to.

Modules:

* :mod:`app.runner.config`  - environment parsing (``ATP_BACKEND_URL`` etc.)
* :mod:`app.runner.client`  - HTTP client for the runner protocol
* :mod:`app.runner.steps`   - declarative step executor (action language)
* :mod:`app.runner.engine`  - Playwright browser/context lifecycle
* :mod:`app.runner.tasks`   - per-task-kind handlers (verify_login, ...)
* :mod:`app.runner.main`    - heartbeat/lease/execute loop
"""