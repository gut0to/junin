"""Authenticated envelope encryption (AES-256-GCM) and keyed lookups.

Ciphertext format: ``v{key_version}:{base64url(nonce || ciphertext+tag)}``.
The associated data binds a value to its workspace and purpose so that a
ciphertext copied to another row/workspace fails to decrypt.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from functools import lru_cache

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from junin.config import get_settings


class DecryptionError(Exception):
    pass


def _b64d(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _b64e(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


@lru_cache(maxsize=1)
def _keys() -> tuple[int, dict[int, bytes]]:
    s = get_settings()
    keys: dict[int, bytes] = {}
    if s.data_encryption_key:
        keys[s.data_encryption_key_version] = _b64d(s.data_encryption_key)
    for item in s.data_encryption_keys_previous.split(","):
        item = item.strip()
        if not item:
            continue
        version, _, key = item.partition(":")
        keys.setdefault(int(version), _b64d(key))
    if not keys:
        raise RuntimeError("DATA_ENCRYPTION_KEY não configurada")
    return s.data_encryption_key_version, keys


def reset_key_cache() -> None:
    _keys.cache_clear()
    _lookup_key.cache_clear()


def encrypt(plaintext: str | None, aad: str) -> str | None:
    if plaintext is None:
        return None
    version, keys = _keys()
    nonce = os.urandom(12)
    ct = AESGCM(keys[version]).encrypt(nonce, plaintext.encode("utf-8"), aad.encode())
    return f"v{version}:{_b64e(nonce + ct)}"


def decrypt(token: str | None, aad: str) -> str | None:
    if token is None:
        return None
    try:
        prefix, _, payload = token.partition(":")
        version = int(prefix[1:])
        _, keys = _keys()
        key = keys[version]
        raw = _b64d(payload)
        return AESGCM(key).decrypt(raw[:12], raw[12:], aad.encode()).decode("utf-8")
    except Exception as exc:
        raise DecryptionError("falha ao decifrar") from exc


def encrypt_bytes(data: bytes, aad: str) -> bytes:
    version, keys = _keys()
    nonce = os.urandom(12)
    return bytes([version]) + nonce + AESGCM(keys[version]).encrypt(nonce, data, aad.encode())


def decrypt_bytes(blob: bytes, aad: str) -> bytes:
    _, keys = _keys()
    try:
        return AESGCM(keys[blob[0]]).decrypt(blob[1:13], blob[13:], aad.encode())
    except Exception as exc:
        raise DecryptionError("falha ao decifrar") from exc


@lru_cache(maxsize=1)
def _lookup_key() -> bytes:
    _, keys = _keys()
    version = get_settings().data_encryption_key_version
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"junin-lookup-v1").derive(keys[version])


def lookup_hash(value: str) -> str:
    """Deterministic keyed hash for equality lookups of protected identifiers."""
    return hmac.new(_lookup_key(), value.strip().lower().encode(), hashlib.sha256).hexdigest()


def content_hash(value: str) -> str:
    """Keyed hash of exact content (change detection without storing plaintext)."""
    return hmac.new(_lookup_key(), b"content:" + value.encode("utf-8"), hashlib.sha256).hexdigest()


def token_hash(token: str) -> str:
    """Hash of an opaque bearer/session token, peppered with SESSION_SECRET."""
    pepper = get_settings().session_secret.encode()
    return hmac.new(pepper, token.encode(), hashlib.sha256).hexdigest()


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
