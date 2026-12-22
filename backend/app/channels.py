"""Which shop owns an incoming WhatsApp number."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_or_create_demo_shop
from app.billing import now_iso
from app.models import ShopChannel
from app.whatsapp.config import display_number, phone_number_id


def ensure_env_channel(db: Session) -> None:
    """The number already configured on the server stays with the original shop.

    Existing WhatsApp orders keep their shop key (the phone-number id). This only
    records who may read them. No bill is changed.
    """
    number_id = phone_number_id()
    if not number_id:
        return
    existing = db.get(ShopChannel, number_id)
    if existing is not None:
        return
    shop = get_or_create_demo_shop(db)
    db.add(
        ShopChannel(
            phone_number_id=number_id,
            user_id=shop.id,
            display_number=display_number(),
            created_at=now_iso(),
        )
    )
    db.commit()


def shop_id_for_number(db: Session, number_id: str) -> int | None:
    key = (number_id or "").strip() or phone_number_id() or "default"
    row = db.get(ShopChannel, key)
    if row is not None:
        return row.user_id
    configured = phone_number_id()
    # The number already on the server, and the local/test default, stay on the original shop.
    if key in {configured, "default", "PHONE_NUMBER_ID"} or not configured:
        return get_or_create_demo_shop(db).id
    linked = db.scalar(select(ShopChannel.phone_number_id).limit(1))
    if linked is None:
        return get_or_create_demo_shop(db).id
    return None


def channel_for_shop(db: Session, user_id: int) -> ShopChannel | None:
    return db.scalar(select(ShopChannel).where(ShopChannel.user_id == user_id))


def order_keys_for_shop(db: Session, user_id: int) -> list[str]:
    keys = [row.phone_number_id for row in db.scalars(select(ShopChannel).where(ShopChannel.user_id == user_id)).all()]
    legacy = get_or_create_demo_shop(db)
    if user_id == legacy.id:
        env_key = phone_number_id() or "default"
        if env_key not in keys:
            keys.append(env_key)
        if "PHONE_NUMBER_ID" not in keys:
            keys.append("PHONE_NUMBER_ID")
    return keys


def link_channel(db: Session, user_id: int, number_id: str, display: str) -> ShopChannel:
    key = "".join(ch for ch in (number_id or "") if ch.isdigit())
    if len(key) < 5:
        raise ValueError("Enter the WhatsApp phone number ID from Meta, not the phone number.")
    taken = db.get(ShopChannel, key)
    if taken is not None and taken.user_id != user_id:
        raise ValueError("That WhatsApp number is already linked to another shop.")
    row = taken or ShopChannel(phone_number_id=key, user_id=user_id, created_at=now_iso())
    row.user_id = user_id
    row.display_number = (display or "").strip()[:32]
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
