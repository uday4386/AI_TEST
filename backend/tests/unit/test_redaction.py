"""Unit tests for log secret redaction (docs/SECURITY.md §1)."""

from __future__ import annotations

import logging

import pytest

from app.core.logging import SecretRedactionFilter, redact_secrets


@pytest.mark.parametrize(
    ("text", "forbidden"),
    [
        ("creating credential password=hunter2", "hunter2"),
        ('payload {"api_key": "sk-or-v1-abc123"}', "sk-or-v1-abc123"),
        ("Authorization: Bearer eyJhbGciOiJIUzI1", "eyJhbGciOiJIUzI1"),
        ("master_key: s3cr3tvalue", "s3cr3tvalue"),
        ("cookie=sessionabc999", "sessionabc999"),
        ("token='quoted-secret'", "quoted-secret"),
    ],
)
def test_secret_values_are_masked(text: str, forbidden: str) -> None:
    redacted = redact_secrets(text)

    assert forbidden not in redacted
    assert "***" in redacted


def test_non_secret_text_is_untouched() -> None:
    text = "GET /api/v1/health -> 200 (2.0 ms) request_id=abc123"

    assert redact_secrets(text) == text


def test_words_containing_keys_are_not_over_matched() -> None:
    # 'tokenisation' has no key=value separator -> must not be touched.
    text = "tokenisation of scenarios completed"

    assert redact_secrets(text) == text


def test_filter_rewrites_record_message() -> None:
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="password=%s",
        args=("hunter2",),
        exc_info=None,
    )

    assert SecretRedactionFilter().filter(record) is True
    assert record.getMessage() == "password=***"
