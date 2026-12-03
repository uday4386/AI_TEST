"""Unit tests for the credential vault (Fernet encryption at rest)."""

from __future__ import annotations

import pytest

from app.services.vault import CredentialVault, VaultError, generate_master_key


def test_roundtrip() -> None:
    vault = CredentialVault(generate_master_key())

    token = vault.encrypt("hunter2")

    assert isinstance(token, bytes)
    assert b"hunter2" not in token
    assert vault.decrypt(token) == "hunter2"


def test_unicode_roundtrip() -> None:
    vault = CredentialVault(generate_master_key())
    secret = "pässwörd-🔒-日本語"

    assert vault.decrypt(vault.encrypt(secret)) == secret


def test_each_encryption_is_unique() -> None:
    vault = CredentialVault(generate_master_key())

    first = vault.encrypt("same-password")
    second = vault.encrypt("same-password")

    assert first != second  # Fernet randomises the IV per encryption


def test_wrong_master_key_fails() -> None:
    ciphertext = CredentialVault(generate_master_key()).encrypt("secret-value")
    other_vault = CredentialVault(generate_master_key())

    with pytest.raises(VaultError, match="could not be decrypted"):
        other_vault.decrypt(ciphertext)


def test_tampered_ciphertext_fails() -> None:
    vault = CredentialVault(generate_master_key())
    token = bytearray(vault.encrypt("secret-value"))
    token[-1] ^= 0xFF  # flip a byte -> HMAC verification must fail

    with pytest.raises(VaultError):
        vault.decrypt(bytes(token))


def test_invalid_master_key_rejected() -> None:
    with pytest.raises(VaultError, match="not a valid Fernet key"):
        CredentialVault("this-is-not-a-fernet-key")


def test_generated_key_is_usable() -> None:
    key = generate_master_key()

    assert len(key) == 44  # url-safe base64 Fernet key
    CredentialVault(key)  # must not raise
