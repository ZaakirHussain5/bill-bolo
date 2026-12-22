"""Admin session for the beta operator screen. Credentials come from the environment."""

from __future__ import annotations

import hashlib
import hmac
import time

from app.auth import session_secret
from app.config import env

COOKIE = "bb_admin"
_MAX_AGE = 60 * 60 * 12


def admin_email() -> str:
    return env("ADMIN_EMAIL").strip().lower()


def admin_password() -> str:
    return env("ADMIN_PASSWORD")


def configured() -> bool:
    return bool(admin_email() and admin_password())


def check_login(email: str, password: str) -> bool:
    if not configured():
        return False
    email_ok = hmac.compare_digest(email.strip().lower(), admin_email())
    pass_ok = hmac.compare_digest(password, admin_password())
    return email_ok and pass_ok


def sign(now: int | None = None) -> str:
    exp = (now if now is not None else int(time.time())) + _MAX_AGE
    payload = f"admin.{exp}"
    sig = hmac.new(session_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def valid(token: str | None, now: int | None = None) -> bool:
    if not token or token.count(".") != 2:
        return False
    who, exp_s, sig = token.split(".")
    if who != "admin":
        return False
    payload = f"{who}.{exp_s}"
    expected = hmac.new(session_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return False
    try:
        exp = int(exp_s)
    except ValueError:
        return False
    return exp >= (now if now is not None else int(time.time()))
