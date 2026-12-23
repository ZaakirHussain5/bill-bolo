"""Bind one webhook message to the shop that owns the receiving number."""

from __future__ import annotations

from contextvars import ContextVar

_order_shop: ContextVar[str] = ContextVar("wa_order_shop", default="")
_shop_user: ContextVar[int | None] = ContextVar("wa_shop_user", default=None)


def current_order_shop() -> str:
    return _order_shop.get()


def bind_shop(number_id: str, user_id: int | None):
    shop_token = _order_shop.set(number_id or "")
    user_token = _shop_user.set(user_id)
    from app.auth import set_request_user

    request_token = set_request_user(user_id)
    return shop_token, user_token, request_token


def reset_shop(tokens) -> None:
    shop_token, user_token, request_token = tokens
    _order_shop.reset(shop_token)
    _shop_user.reset(user_token)
    from app.auth import reset_request_user

    reset_request_user(request_token)
