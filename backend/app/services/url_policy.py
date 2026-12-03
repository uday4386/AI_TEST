"""Target URL validation and exploration scope enforcement.

Policy (docs/SECURITY.md §2):

* only ``http``/``https`` schemes are accepted;
* cloud instance-metadata endpoints, link-local and unspecified addresses
  are blocked;
* loopback and private ranges are explicitly **allowed** - testing
  localhost/LAN applications is the whole point of the platform;
* exploration and execution stay inside the application's ``scope``
  document (``allowed_hosts`` with optional ``*.wildcard`` patterns, plus
  optional ``path_prefixes``). This module enforces scope in code; prompts
  given to the AI are advisory only.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

_ALLOWED_SCHEMES = frozenset({"http", "https"})

# Cloud instance-metadata endpoints and similar (docs/SECURITY.md §2).
_BLOCKED_HOSTNAMES = frozenset(
    {
        "metadata.google.internal",
        "169.254.169.254",  # AWS/GCP/Azure metadata (IPv4 link-local)
        "fd00:ec2::254",  # AWS metadata over IPv6 ULA
    }
)


class UrlPolicyError(ValueError):
    """Raised when a URL violates the target policy."""


def _check_hostname(hostname: str) -> None:
    lowered = hostname.strip("[]").lower()
    if lowered in _BLOCKED_HOSTNAMES:
        raise UrlPolicyError(
            f"host {hostname!r} is blocked by the target URL policy (metadata endpoint)"
        )
    try:
        ip = ipaddress.ip_address(lowered)
    except ValueError:
        return  # a plain hostname: allowed at validation time
    if ip.is_link_local:
        raise UrlPolicyError(f"address {ip} is link-local and blocked by the target URL policy")
    if ip.is_unspecified:
        raise UrlPolicyError(f"address {ip} is unspecified and blocked by the target URL policy")


def validate_target_url(url: str) -> str:
    """Validate a user-supplied target URL; returns the trimmed URL.

    Raises:
        UrlPolicyError: With a human-readable reason on any violation.
    """
    if not isinstance(url, str) or not url.strip():
        raise UrlPolicyError("URL must be a non-empty string")
    trimmed = url.strip()
    try:
        parts = urlsplit(trimmed)
        _ = parts.port  # touch to surface invalid-port errors early
    except ValueError as exc:
        raise UrlPolicyError(f"URL is malformed: {exc}") from exc
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        raise UrlPolicyError(f"scheme {parts.scheme!r} is not allowed; use http or https")
    if not parts.hostname:
        raise UrlPolicyError("URL must include a host")
    _check_hostname(parts.hostname)
    return trimmed


def host_of(url: str) -> str:
    """Return the lower-cased hostname of ``url``."""
    parts = urlsplit(url.strip())
    if not parts.hostname:
        raise UrlPolicyError("URL must include a host")
    return parts.hostname.lower()


def default_scope(base_url: str) -> dict[str, object]:
    """Scope restricting an application to its own registered host."""
    return {"allowed_hosts": [host_of(base_url)], "path_prefixes": []}


def _host_matches(hostname: str, pattern: str) -> bool:
    pattern = pattern.strip().lower().lstrip(".")
    if not pattern:
        return False
    if pattern.startswith("*."):
        bare = pattern[2:]
        return hostname == bare or hostname.endswith(f".{bare}")
    return hostname == pattern


def _path_in_prefixes(path: str, prefixes: list[str]) -> bool:
    for prefix in prefixes:
        prefix = prefix.strip()
        if not prefix:
            continue
        normalized = prefix if prefix.endswith("/") else prefix.rstrip("/") + "/"
        if path == prefix.rstrip("/") or path.startswith(normalized):
            return True
    return False


def is_in_scope(url: str, scope: dict | None, *, base_url: str | None = None) -> bool:
    """Check whether ``url`` stays inside the application's scope.

    ``scope`` is the stored JSON document (``allowed_hosts`` /
    ``path_prefixes``). When no scope is stored, the application's
    ``base_url`` host is used as the implicit constraint.

    This is the programmatic boundary the AI explorer and test executor
    must respect (prompts are advisory only).
    """
    try:
        parts = urlsplit(url.strip())
        hostname = (parts.hostname or "").lower()
    except ValueError:
        return False
    if not hostname:
        return False

    allowed_hosts: list[str] = []
    path_prefixes: list[str] = []
    if scope:
        allowed_hosts = [str(h) for h in scope.get("allowed_hosts") or []]
        path_prefixes = [str(p) for p in scope.get("path_prefixes") or []]
    if not allowed_hosts and base_url:
        allowed_hosts = [host_of(base_url)]
    if allowed_hosts and not any(_host_matches(hostname, p) for p in allowed_hosts):
        return False
    if path_prefixes:
        if not _path_in_prefixes(parts.path or "/", path_prefixes):
            return False
    return True
