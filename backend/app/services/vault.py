"""Encrypted credential vault (module 2: Authentication Manager).

Fernet (AES-128-CBC + HMAC-SHA256) authenticated encryption keyed by the
master key in ``ATP_MASTER_KEY``. See docs/SECURITY.md §1. This module is
the only code path that decrypts credential material; ciphertext never
leaves the service and plaintext never reaches the logs or API responses.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

_MASTER_KEY_HELP = (
    'Generate one with: python -c "from cryptography.fernet import Fernet; '
    'print(Fernet.generate_key().decode())"'
)


class VaultError(RuntimeError):
    """Raised when a vault operation fails (bad key, undecryptable data)."""


def generate_master_key() -> str:
    """Generate a fresh Fernet master key (url-safe base64, 44 characters)."""
    return Fernet.generate_key().decode("ascii")


class CredentialVault:
    """Encrypts/decrypts credential secrets with a single master key.

    Roadmap hardening (docs/SECURITY.md): per-credential data keys wrapped
    by this master key, and a Windows DPAPI key provider for the master key
    itself.
    """

    def __init__(self, master_key: str) -> None:
        try:
            self._fernet = Fernet(master_key.encode("ascii"))
        except (ValueError, TypeError) as exc:
            raise VaultError(
                f"ATP_MASTER_KEY is not a valid Fernet key. {_MASTER_KEY_HELP}"
            ) from exc

    def encrypt(self, plaintext: str) -> bytes:
        """Return authenticated ciphertext for ``plaintext``."""
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, token: bytes) -> str:
        """Return the plaintext for ``token``.

        Raises:
            VaultError: When the token was produced by a different master
                key or has been tampered with / corrupted.
        """
        try:
            return self._fernet.decrypt(token).decode("utf-8")
        except InvalidToken as exc:
            raise VaultError(
                "Credential data could not be decrypted (wrong ATP_MASTER_KEY or corrupted data)."
            ) from exc
