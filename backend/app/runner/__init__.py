"""Local browser test runner (Milestone 4).

A separate process (``python -m app.runner``) that leases work from the
backend API and executes scenarios with Playwright against localhost,
private-network and other authorised targets on the user's own machine.
The lease protocol, browser pool design and Windows notes are specified in
``docs/ARCHITECTURE.md`` (section "Local browser execution").

Nothing executes yet - the package boundary is declared now so the runner
stays decoupled from the API package from day one.
"""
