"""Business-logic services (Milestones 2-6).

Planned service modules, each owning one platform module:

* ``applications`` - application registry and connectivity verification (M2)
* ``vault``        - encrypted credential storage (M2, see docs/SECURITY.md)
* ``explorer``     - AI-driven application exploration (M5)
* ``generator``    - AI test-scenario generation (M5)
* ``execution``    - test-run orchestration and the runner task queue (M4/M6)
* ``reporting``    - results aggregation and exports (M6)
* ``ai``           - OpenRouter-compatible LLM client and prompt library (M5)

Implemented in the milestones indicated; no service code exists yet.
"""
