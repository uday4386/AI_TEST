"""DOM snapshot extraction unit tests (milestone 5)."""

from __future__ import annotations

import json

import pytest

from app.runner.snapshot import (
    MAX_SNAPSHOT_CHARS,
    normalize_snapshot,
    snapshot_to_text,
)


def _raw(**overrides) -> dict:
    base = {
        "url": "http://target.test/dashboard",
        "title": "Dashboard",
        "headings": [{"level": 1, "text": "Dashboard"}],
        "links": [
            {"text": "Profile", "href": "/profile"},
            {"text": "Abs", "href": "http://target.test/abs"},
            {"text": "Out", "href": "http://other.test/x"},
            {"text": "Mail", "href": "mailto:a@b.c"},
            {"text": "Anchor", "href": "#section"},
            {"text": "No href"},
        ],
        "buttons": [
            {
                "tag": "button",
                "id": "logout",
                "name": None,
                "type": "button",
                "label": "Sign out",
            }
        ],
        "inputs": [
            {
                "tag": "input",
                "id": "email",
                "name": "email",
                "type": "email",
                "label": "Email",
            }
        ],
        "selects": [],
    }
    base.update(overrides)
    return base


def test_normalize_absolute_links_and_filters() -> None:
    result = normalize_snapshot(_raw(), "http://target.test/")
    hrefs = [link["href"] for link in result["links"]]
    assert "http://target.test/profile" in hrefs  # relative -> absolute
    assert "http://target.test/abs" in hrefs
    assert all("other.test" not in href for href in hrefs)  # off-host dropped
    assert all(not href.startswith(("mailto:", "#")) for href in hrefs)


def test_normalize_never_includes_values() -> None:
    # The snapshot JS never captures values (the describe() helper has no
    # value branch); normalize strips a stray ``value`` defensively too.
    raw = _raw(
        inputs=[
            {
                "tag": "input",
                "id": "pw",
                "name": "password",
                "type": "password",
                "label": "Password",
                "value": "super-secret",
            }
        ],
        selects=[
            {
                "tag": "select",
                "id": "country",
                "name": "country",
                "type": "select-one",
                "label": "Country",
                "value": "IN",
                "options": [{"value": "IN", "label": "India"}],
            }
        ],
    )
    result = normalize_snapshot(raw, "http://target.test/")
    dumped = json.dumps(result)
    # field is defined, its typed value is not
    assert result["inputs"][0]["type"] == "password"
    assert "value" not in result["inputs"][0]
    assert "super-secret" not in dumped
    # select option values are public structure and survive
    assert result["selects"][0]["options"][0]["value"] == "IN"


def test_normalize_size_cap() -> None:
    huge = {
        "url": "http://target.test/",
        "title": "x",
        "headings": [],
        "links": [],
        "buttons": [],
        "inputs": [],
        "selects": [],
        "padding": "p" * (MAX_SNAPSHOT_CHARS + 10),
    }
    with pytest.raises(ValueError, match="exceeds"):
        normalize_snapshot(huge, "http://target.test/")


def test_snapshot_to_text_renders_key_parts() -> None:
    result = normalize_snapshot(_raw(), "http://target.test/")
    text = snapshot_to_text(result)
    assert "# Dashboard" in text
    assert "[input] Email (type=email)" in text
    assert "[button] Sign out" in text
    assert "[a] Profile -> http://target.test/profile" in text