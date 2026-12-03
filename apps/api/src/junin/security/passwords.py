from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # Argon2id with library defaults (RFC 9106 low-memory profile)

# Used to equalise timing when the user does not exist.
_DUMMY_HASH = _hasher.hash("junin-dummy-password-for-timing")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str) -> list[str]:
    problems = []
    if len(password) < 12:
        problems.append("A senha precisa de pelo menos 12 caracteres.")
    if password.lower() == password or password.upper() == password:
        problems.append("Use letras maiúsculas e minúsculas.")
    if not any(c.isdigit() for c in password):
        problems.append("Inclua pelo menos um número.")
    return problems
