"""Business-logic services.

Implemented (Milestone 2):

* ``applications``  - application registry, scope handling, connectivity probe
* ``vault``         - encrypted credential storage (Fernet, docs/SECURITY.md)
* ``url_policy``    - target URL validation and scope enforcement
* ``credentials``   - credential CRUD over the vault
* ``auth_profiles`` - login strategy definitions

Planned (later milestones):

* ``explorer``    - AI-driven application exploration (M5)
* ``generator``   - AI test-scenario generation (M5)
* ``execution``   - test-run orchestration and the runner task queue (M4/M6)
* ``reporting``   - results aggregation and exports (M6)
* ``ai``          - OpenRouter-compatible LLM client + prompt library (M5)
"""
