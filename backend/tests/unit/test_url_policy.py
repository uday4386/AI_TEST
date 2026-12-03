"""Unit tests for the target URL policy and scope enforcement."""

from __future__ import annotations

import pytest

from app.services.url_policy import (
    UrlPolicyError,
    default_scope,
    host_of,
    is_in_scope,
    validate_target_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/app",
        "https://example.com",
        "http://127.0.0.1:5173/",
        "http://192.168.1.50:3000",
        "http://10.0.0.7/admin",
        "https://myapp.internal/path",
        "http://[::1]:8080/",
    ],
)
def test_allowed_urls_pass(url: str) -> None:
    assert validate_target_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,x",
        "http://",
        "not a url",
        "",
    ],
)
def test_disallowed_urls_rejected(url: str) -> None:
    with pytest.raises(UrlPolicyError):
        validate_target_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://[fd00:ec2::254]/",
        "http://metadata.google.internal/",
        "http://[fe80::1]/",
        "http://0.0.0.0/",
    ],
)
def test_blocked_addresses_rejected(url: str) -> None:
    with pytest.raises(UrlPolicyError):
        validate_target_url(url)


def test_host_of_normalises_case() -> None:
    assert host_of("http://MyApp.LOCAL:8080/x") == "myapp.local"


def test_default_scope_uses_base_url_host() -> None:
    assert default_scope("http://Demo.App:8080/x") == {
        "allowed_hosts": ["demo.app"],
        "path_prefixes": [],
    }


def test_is_in_scope_exact_host() -> None:
    scope = {"allowed_hosts": ["localhost"], "path_prefixes": []}
    assert is_in_scope("http://localhost:3000/x", scope) is True
    assert is_in_scope("http://other.com/x", scope) is False


def test_is_in_scope_wildcard_host() -> None:
    scope = {"allowed_hosts": ["*.example.com"], "path_prefixes": []}
    assert is_in_scope("https://app.example.com/dashboard", scope) is True
    assert is_in_scope("https://example.com/", scope) is True
    assert is_in_scope("https://example.com.evil.com/", scope) is False


def test_is_in_scope_path_prefix_boundary() -> None:
    scope = {"allowed_hosts": ["h.test"], "path_prefixes": ["/admin"]}
    assert is_in_scope("http://h.test/admin/users", scope) is True
    assert is_in_scope("http://h.test/admin", scope) is True
    assert is_in_scope("http://h.test/administrator", scope) is False
    assert is_in_scope("http://h.test/other", scope) is False


def test_is_in_scope_falls_back_to_base_url_host() -> None:
    assert is_in_scope("http://app.com/x", None, base_url="http://app.com") is True
    assert is_in_scope("http://evil.com/x", None, base_url="http://app.com") is False


def test_is_in_scope_rejects_malformed_url() -> None:
    assert is_in_scope("http://[oops", {"allowed_hosts": ["h.test"]}) is False
