"""Signed session cookie and Google's OAuth code flow. No payment.

The cookie is an HMAC, so it survives a process restart. SESSION_SECRET should
be set wherever the app is public. The fallback is a fixed demo value and is
not a credential.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from contextvars import ContextVar
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import env
from app.models import User

_request_user: ContextVar[int | None] = ContextVar("bill_user", default=None)
COOKIE = "bb_session"
STATE_COOKIE = "bb_oauth"
DEMO_EMAIL = "demo@billbolo.local"
_MAX_AGE = 60 * 60 * 24 * 30


def session_secret() -> str:
    # A public default so demo sign-in works before Zaakir sets a real secret.
    return env("SESSION_SECRET") or "billbolo-demo-session"


def google_client_id() -> str:
    return env("GOOGLE_CLIENT_ID")


def google_client_secret() -> str:
    return env("GOOGLE_CLIENT_SECRET")


def google_enabled() -> bool:
    return bool(google_client_id() and google_client_secret())


def set_request_user(user_id: int | None):
    return _request_user.set(user_id)


def reset_request_user(token) -> None:
    _request_user.reset(token)


def request_user_id() -> int | None:
    return _request_user.get()


def sign_session(user_id: int, now: int | None = None) -> str:
    exp = (now if now is not None else int(time.time())) + _MAX_AGE
    payload = f"{user_id}.{exp}"
    sig = hmac.new(session_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def read_session(value: str | None, now: int | None = None) -> int | None:
    if not value or value.count(".") != 2:
        return None
    user_s, exp_s, sig = value.split(".")
    payload = f"{user_s}.{exp_s}"
    expected = hmac.new(session_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    try:
        user_id = int(user_s)
        exp = int(exp_s)
    except ValueError:
        return None
    if exp < (now if now is not None else int(time.time())):
        return None
    return user_id


def cookie_from_scope(scope, name: str) -> str | None:
    for key, value in scope.get("headers") or []:
        if key != b"cookie":
            continue
        for part in value.decode("latin-1").split(";"):
            part = part.strip()
            if part.startswith(name + "="):
                return part[len(name) + 1 :]
    return None


def is_demo_email(email: str) -> bool:
    return email == DEMO_EMAIL or (email.startswith("demo+") and email.endswith("@billbolo.local"))


def user_public(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "picture": user.picture or "",
        "plan": user.plan or "",
        "demo": is_demo_email(user.email),
    }


def create_demo_user(db: Session, now_iso: str) -> User:
    """A new shop for this sign-in. A shared demo user would keep the last plan and skip pricing."""
    user = User(
        email=f"demo+{secrets.token_hex(8)}@billbolo.local",
        name="Demo shop",
        google_sub=None,
        picture="",
        plan="",
        created_at=now_iso,
    )
    db.add(user)
    db.flush()
    return user


def upsert_google_user(db: Session, profile: dict, now_iso: str) -> User:
    sub = str(profile.get("sub") or "")
    email = str(profile.get("email") or "").strip().lower()
    if not sub or not email:
        raise ValueError("Google did not return an email.")
    user = db.scalar(select(User).where(User.google_sub == sub))
    if user is None:
        user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, google_sub=sub, name="", picture="", plan="", created_at=now_iso)
        db.add(user)
    user.google_sub = sub
    user.email = email
    user.name = str(profile.get("name") or user.name or email)[:160]
    user.picture = str(profile.get("picture") or "")[:500]
    db.flush()
    return user


def external_base(request) -> str:
    """The origin the browser used, honouring the proxy headers Vercel sets."""
    headers = request.headers
    proto = (headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    host = (headers.get("x-forwarded-host") or headers.get("host") or "").split(",")[0].strip()
    return f"{proto}://{host}".rstrip("/")


def google_redirect_uri(request) -> str:
    override = env("GOOGLE_REDIRECT_URI")
    if override:
        return override
    return f"{external_base(request)}/api/auth/google/callback"


def google_auth_url(request, state: str) -> str:
    params = {
        "client_id": google_client_id(),
        "redirect_uri": google_redirect_uri(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


def exchange_google_code(request, code: str) -> dict:
    token = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": google_client_id(),
            "client_secret": google_client_secret(),
            "redirect_uri": google_redirect_uri(request),
            "grant_type": "authorization_code",
        },
        timeout=20.0,
    )
    token.raise_for_status()
    access = token.json().get("access_token")
    if not access:
        raise ValueError("Google did not return a token.")
    profile = httpx.get(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {access}"},
        timeout=20.0,
    )
    profile.raise_for_status()
    return profile.json()
