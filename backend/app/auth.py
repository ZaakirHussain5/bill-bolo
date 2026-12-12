"""Session cookie for the one shared demo shop. No sign-in screen.

The cookie is an HMAC, so it survives a process restart. SESSION_SECRET should
be set wherever the app is public. The fallback is a fixed demo value and is
not a credential.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import env
from app.models import User

_request_user: ContextVar[int | None] = ContextVar("bill_user", default=None)
COOKIE = "bb_session"
DEMO_EMAIL = "demo@billbolo.local"
_MAX_AGE = 60 * 60 * 24 * 30
_IST = ZoneInfo("Asia/Kolkata")


def session_secret() -> str:
    # A public default so the demo session works before a real secret is set.
    return env("SESSION_SECRET") or "billbolo-demo-session"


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


def get_or_create_demo_shop(db: Session) -> User:
    """The one shop every visitor shares. Bills, layout and history stay on this row."""
    existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if existing is not None:
        return existing
    user = User(
        email=DEMO_EMAIL,
        name="Demo shop",
        google_sub=None,
        picture="",
        plan="",
        created_at=datetime.now(_IST).isoformat(timespec="seconds"),
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if existing is None:
            raise
        return existing


_demo_shop_cache: tuple[object, int] | None = None


def ensure_demo_shop_id() -> int:
    """Open a short session, create the shop if needed, and return its id.

    The shared shop's id never changes, so each instance asks the database once per
    engine and every later request skips the round trips.
    """
    global _demo_shop_cache
    from app import db as dbmod

    if dbmod.SessionLocal is None:
        dbmod.init_db()
    assert dbmod.SessionLocal is not None
    cached = _demo_shop_cache
    if cached is not None and cached[0] is dbmod.engine:
        return cached[1]
    db = dbmod.SessionLocal()
    try:
        shop_id = get_or_create_demo_shop(db).id
    finally:
        db.close()
    _demo_shop_cache = (dbmod.engine, shop_id)
    return shop_id


def session_cookie_header(user_id: int, *, secure: bool) -> str:
    """Set-Cookie value for the shared shop. The payload is an HMAC, not a password."""
    from starlette.responses import Response

    response = Response()
    response.set_cookie(
        COOKIE,
        sign_session(user_id),
        httponly=True,
        samesite="lax",
        max_age=_MAX_AGE,
        path="/",
        secure=secure,
    )
    for key, value in response.raw_headers:
        if key.lower() == b"set-cookie":
            return value.decode("latin-1")
    raise RuntimeError("Could not build the session cookie")
