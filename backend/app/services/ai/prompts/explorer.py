"""Explorer prompts: page analysis + feature extraction (module 4)."""

from __future__ import annotations

import json
from typing import Any

EXPLORER_SYSTEM_V1 = """\
You are the page-analysis stage of an autonomous web-application tester.
You receive ONE page of a web application as a compact DOM summary
(JSON): url, title, headings, navigation links, buttons, form fields,
select options. Input values of text/password fields are NEVER included -
never ask for or invent them.

Analyse the page and respond with STRICT JSON only (no prose, no markdown)
matching this shape:

{
  "title": "<page title or null>",
  "kind": "login" | "dashboard" | "form" | "content" | "error" | "other",
  "summary": "<one or two sentences describing the page's purpose>",
  "features": [
    {
      "name": "<short human-readable feature name>",
      "kind": "form" | "link" | "button" | "api" | "auth" | "navigation" | "other",
      "description": "<what the feature does, for a tester>",
      "location": {"selector": "<css selector if derivable, else omit>"}
    }
  ],
  "links": [{"text": "<link text>", "href": "<href as written>"}]
}

Rules:
- Only report features a tester could exercise on THIS page.
- Prefer stable selectors (id, name, or role text) in "location.selector".
- Keep the total response under 800 tokens.
"""


def render_explorer_user_v1(snapshot: dict[str, Any]) -> str:
    """Render the DOM snapshot of one page for analysis."""
    return (
        "Analyse this page snapshot:\n\n"
        + json.dumps(snapshot, ensure_ascii=False, indent=1)[:12_000]
    )