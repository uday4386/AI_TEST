"""DOM snapshot extraction for AI exploration (module 4, milestone 5).

Produces the compact, privacy-safe page summaries the AI explorer feeds to
the model (docs/ARCHITECTURE.md §10, docs/SECURITY.md §5):

* structural facts only - url, title, headings, nav links, buttons, form
  field *definitions* (id/name/type/label) and select options;
* input **values are never captured** (password fields included): the
  snapshot describes fields, never what a user typed;
* capped counts + sizes so a huge page cannot blow the token budget.

Used by the runner's ``explore`` task; the backend persists the JSON as a
``snapshot`` artifact and reads it back during AI synthesis.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

#: Hard caps (defence in depth against pathological pages).
MAX_HEADINGS = 30
MAX_LINKS = 60
MAX_BUTTONS = 40
MAX_INPUTS = 40
MAX_SELECT_OPTIONS = 12
MAX_SNAPSHOT_CHARS = 20_000

_SNAPSHOT_JS = """
() => {
  const cap = (n) => Array.from(document.querySelectorAll(n));
  const text = (el) => (el.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 160);
  const attr = (el, name) => {
    const value = el.getAttribute(name);
    return value ? value.slice(0, 300) : null;
  };
  const describe = (el) => {
    const id = el.id || null;
    const name = el.getAttribute('name') || null;
    const type = (el.getAttribute('type') || el.tagName.toLowerCase()).toLowerCase();
    let label = null;
    if (id) {
      const lab = document.querySelector(`label[for="${CSS.escape(id)}"]`);
      if (lab) label = text(lab).slice(0, 120);
    }
    if (!label) {
      const wrap = el.closest('label');
      if (wrap) label = text(wrap).slice(0, 120);
    }
    if (!label) label = attr(el, 'aria-label') || attr(el, 'placeholder');
    // SECURITY: values are deliberately NOT captured (docs/SECURITY.md §5).
    return { tag: el.tagName.toLowerCase(), id, name, type, label };
  };
  const headings = cap('h1,h2,h3').slice(0, 30).map((el) => ({
    level: Number(el.tagName[1]) || 1,
    text: text(el),
  }));
  const links = cap('a[href]').slice(0, 60).map((el) => ({
    text: text(el),
    href: attr(el, 'href'),
  }));
  const buttons = cap('button, [role="button"], input[type="submit"]').slice(0, 40).map(describe);
  const inputs = cap('input, textarea').slice(0, 40).map(describe);
  const selects = cap('select').slice(0, 15).map((el) => ({
    ...describe(el),
    options: Array.from(el.options).slice(0, 12).map((opt) => ({
      value: (opt.value || '').slice(0, 120),
      label: text(opt),
    })),
  }));
  return {
    url: location.href,
    title: (document.title || '').slice(0, 300),
    headings,
    links,
    buttons,
    inputs,
    selects,
  };
}
"""


def normalize_snapshot(snapshot: dict[str, Any], base_url: str) -> dict[str, Any]:
    """Post-process a raw browser snapshot: absolute hrefs + size cap.

    Raises:
        ValueError: when the snapshot exceeds the size cap (the caller
            records the error and skips AI analysis for that page).
    """
    import json

    base_host = base_url.split("/")[2] if "://" in base_url else ""
    links = []
    for link in snapshot.get("links") or []:
        href = link.get("href")
        if not href:
            continue
        if href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absolute = urljoin(snapshot.get("url") or base_url, href)
        if base_host and absolute.split("/")[2] != base_host:
            continue  # off-host links are out of scope for crawling
        links.append({"text": link.get("text"), "href": absolute[:2048]})
    # SECURITY (docs/SECURITY.md §5): input values are never persisted.
    # The extraction JS does not capture them; strip a top-level ``value``
    # key defensively so a changed/buggy extractor can never leak secrets
    # into artifacts. (``select`` options keep ``value``: option values are
    # part of the page's public structure, not user input.)
    def _scrub(fields: Any) -> list[dict[str, Any]]:
        cleaned = []
        for entry in fields or []:
            if isinstance(entry, dict):
                entry = {key: value for key, value in entry.items() if key != "value"}
            cleaned.append(entry)
        return cleaned

    def _scrub_select(select: Any) -> Any:
        if not isinstance(select, dict):
            return select
        scrubbed = {
            key: value for key, value in select.items() if key != "value"
        }
        scrubbed["options"] = list(select.get("options") or [])[:MAX_SELECT_OPTIONS]
        return scrubbed

    normalized = {
        **snapshot,
        "links": links[:MAX_LINKS],
        "inputs": _scrub(snapshot.get("inputs")),
        "buttons": _scrub(snapshot.get("buttons")),
        "selects": [_scrub_select(select) for select in snapshot.get("selects") or []],
    }
    payload = json.dumps(normalized, ensure_ascii=False)
    if len(payload) > MAX_SNAPSHOT_CHARS:
        raise ValueError(
            f"snapshot exceeds {MAX_SNAPSHOT_CHARS} chars ({len(payload)})"
        )
    return normalized


async def capture_snapshot(page: Any) -> dict[str, Any]:
    """Run the snapshot JS in a Playwright page and normalize the result."""
    raw = await page.evaluate(_SNAPSHOT_JS)
    return normalize_snapshot(dict(raw), page.url)


def snapshot_to_text(snapshot: dict[str, Any]) -> str:
    """Compact human-readable rendering (logs, debugging)."""
    lines = [f"# {snapshot.get('title') or ''} ({snapshot.get('url') or ''})"]
    for heading in snapshot.get("headings") or []:
        lines.append(f"{'#' * heading.get('level', 1)} {heading.get('text')}")
    for field in (snapshot.get("inputs") or []) + (snapshot.get("selects") or []):
        label = field.get("label") or field.get("id") or field.get("name") or field.get("type")
        lines.append(f"[{field.get('tag')}] {label} (type={field.get('type')})")
    for button in snapshot.get("buttons") or []:
        lines.append(f"[button] {button.get('label') or button.get('id') or ''}")
    for link in snapshot.get("links") or []:
        lines.append(f"[a] {link.get('text')} -> {link.get('href')}")
    return "\n".join(lines)