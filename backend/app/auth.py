"""Shop accounts. A session cookie is an HMAC of the shop id.

SESSION_SECRET should be set wherever the app is public. The fallback is a
fixed demo value and is not a credential. Visitors are not signed in automatically.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import env
from app.models import User
from app.passwords import hash_password, password_problem, verify_password
from app.plans import trial_end

_request_user: ContextVar[int | None] = ContextVar("bill_user", default=None)
COOKIE = "bb_session"
DEMO_EMAIL = "demo@billbolo.local"
_MAX_AGE = 60 * 60 * 24 * 30
_IST = ZoneInfo("Asia/Kolkata")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def session_secret() -> str:
    return env("SESSION_SECRET") or "billbolo-demo-session"


def owner_email() -> str:
    return env("OWNER_EMAIL").strip().lower()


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
    from app.plans import effective_plan

    plan = effective_plan(user.plan, user.trial_ends_at)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "picture": user.picture or "",
        "plan": plan,
        "plan_chosen": user.plan or "",
        "trial_ends_at": user.trial_ends_at or "",
        "shop_name": user.shop_name or user.name or "",
        "shop_phone": user.shop_phone or "",
        "onboarded": bool(user.onboarded),
        "demo": is_demo_email(user.email),
        "owner": bool(owner_email()) and user.email == owner_email(),
    }


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def email_problem(email: str) -> str | None:
    if not _EMAIL.match(email) or len(email) > 200:
        return "Enter a valid email."
    if is_demo_email(email):
        return "That email is reserved."
    return None


def get_or_create_demo_shop(db: Session) -> User:
    """The original shared shop. Existing bills stay on this row. It is not a public login."""
    existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if existing is not None:
        from app.catalogue import remember_legacy_shop

        remember_legacy_shop(db, existing.id)
        db.commit()
        return existing
    user = User(
        email=DEMO_EMAIL,
        name="Demo shop",
        google_sub=None,
        picture="",
        plan="counter",
        created_at=datetime.now(_IST).isoformat(timespec="seconds"),
        password_hash="",
        shop_name="Demo shop",
        onboarded=1,
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if existing is None:
            raise
        user = existing
    from app.catalogue import remember_legacy_shop

    remember_legacy_shop(db, user.id)
    db.commit()
    return user


def create_shop(db: Session, *, email: str, password: str, name: str, shop_name: str) -> User:
    problem = email_problem(email) or password_problem(password)
    if problem:
        raise ValueError(problem)
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise ValueError("That email already has a shop. Sign in instead.")
    claimed = _claim_legacy(db, email, password, name, shop_name)
    if claimed is not None:
        return claimed
    user = User(
        email=email,
        name=(name or shop_name or email.split("@")[0])[:160],
        google_sub=None,
        picture="",
        plan="trial",
        created_at=datetime.now(_IST).isoformat(timespec="seconds"),
        password_hash=hash_password(password),
        shop_name=(shop_name or name or "My shop")[:160],
        shop_phone="",
        onboarded=0,
        trial_ends_at=trial_end(),
    )
    db.add(user)
    db.flush()
    from app.catalogue import copy_starter_catalogue

    copy_starter_catalogue(db, user.id)
    db.commit()
    db.refresh(user)
    return user


def _claim_legacy(db: Session, email: str, password: str, name: str, shop_name: str) -> User | None:
    """The owner can take over the original shop, including its existing bills.

    This runs only when OWNER_EMAIL matches. Bills and catalogue rows are not rewritten.
    """
    if not owner_email() or email != owner_email():
        return None
    shop = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if shop is None or shop.password_hash:
        return None
    shop.email = email
    shop.password_hash = hash_password(password)
    shop.name = (name or shop.name or "Shop")[:160]
    shop.shop_name = (shop_name or shop.shop_name or shop.name)[:160]
    shop.plan = shop.plan or "counter"
    shop.onboarded = 1
    db.commit()
    db.refresh(shop)
    return shop


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not user.password_hash:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def session_cookie_header(user_id: int, *, secure: bool) -> str:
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


def clear_cookie_header(*, secure: bool) -> str:
    from starlette.responses import Response

    response = Response()
    response.delete_cookie(COOKIE, path="/", secure=secure, httponly=True, samesite="lax")
    for key, value in response.raw_headers:
        if key.lower() == b"set-cookie":
            return value.decode("latin-1")
    raise RuntimeError("Could not clear the session cookie")
