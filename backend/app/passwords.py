"""Password hashes. PBKDF2-SHA256, no extra dependency."""

from __future__ import annotations

import hashlib
import hmac
import secrets

_ITERATIONS = 210_000
_SCHEME = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), _ITERATIONS).hex()
    return f"{_SCHEME}${_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or stored.count("$") != 3:
        return False
    scheme, iter_s, salt, digest = stored.split("$")
    if scheme != _SCHEME:
        return False
    try:
        iterations = int(iter_s)
    except ValueError:
        return False
    got = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), iterations).hex()
    return hmac.compare_digest(got, digest)


def password_problem(password: str) -> str | None:
    if len(password) < 8:
        return "Use at least 8 characters."
    if len(password) > 200:
        return "That password is too long."
    if password.strip() != password or not password.strip():
        return "Password cannot start or end with a space."
    return None
