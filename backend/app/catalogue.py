"""Per-shop catalogue. Legacy rows with no owner stay on the original demo shop."""

from __future__ import annotations

import csv
import io
import json

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Item, User

LEGACY_EMAIL = "demo@billbolo.local"


def legacy_shop_id(db: Session) -> int | None:
    user = db.scalar(select(User).where(User.email == LEGACY_EMAIL))
    if user is not None:
        return user.id
    from app.models import Setting

    row = db.get(Setting, "legacy_shop_id")
    if row and (row.value or "").isdigit():
        return int(row.value)
    return None


def remember_legacy_shop(db: Session, shop_id: int) -> None:
    from app.models import Setting

    row = db.get(Setting, "legacy_shop_id")
    if row is None:
        db.add(Setting(key="legacy_shop_id", value=str(shop_id)))
    elif not (row.value or "").strip():
        row.value = str(shop_id)


def item_scope(db: Session, user_id: int | None):
    """SQL filter for one shop's items. Unowned seed rows belong to the legacy shop only."""
    if user_id is None:
        return Item.user_id.is_(None)
    legacy = legacy_shop_id(db)
    if legacy is not None and user_id == legacy:
        return or_(Item.user_id == user_id, Item.user_id.is_(None))
    return Item.user_id == user_id


def owns_item(db: Session, item: Item | None, user_id: int | None) -> bool:
    if item is None:
        return False
    if user_id is None:
        return item.user_id is None
    if item.user_id == user_id:
        return True
    return item.user_id is None and legacy_shop_id(db) == user_id


def shop_items(db: Session, user_id: int | None, *, active_only: bool = False) -> list[Item]:
    query = select(Item).where(item_scope(db, user_id)).order_by(Item.name)
    if active_only:
        query = query.where(Item.active == 1)
    return list(db.scalars(query).all())


def copy_starter_catalogue(db: Session, user_id: int) -> int:
    """Give a new shop its own copy of the kirana starter list. Existing shops are left alone."""
    already = db.scalar(select(Item.id).where(Item.user_id == user_id).limit(1))
    if already is not None:
        return 0
    source = [item for item in shop_items(db, legacy_shop_id(db), active_only=True) if item.user_id is None]
    if not source:
        from app.seed import CATALOGUE

        copied = 0
        for slug, name, name_hi, category, unit, price, gst, aliases in CATALOGUE:
            db.add(
                Item(
                    slug=_shop_slug(user_id, slug),
                    name=name,
                    name_hi=name_hi,
                    category=category,
                    unit=unit,
                    price=price,
                    gst_rate=gst,
                    aliases=json.dumps(aliases, ensure_ascii=False),
                    active=1,
                    user_id=user_id,
                )
            )
            copied += 1
        db.flush()
        return copied
    copied = 0
    for item in source:
        db.add(
            Item(
                slug=_shop_slug(user_id, item.slug),
                name=item.name,
                name_hi=item.name_hi,
                aliases=item.aliases,
                unit=item.unit,
                price=item.price,
                gst_rate=item.gst_rate,
                category=item.category,
                active=1,
                user_id=user_id,
            )
        )
        copied += 1
    db.flush()
    return copied


def _shop_slug(user_id: int, slug: str) -> str:
    base = (slug or "item").strip() or "item"
    return f"s{user_id}-{base}"[:80]


def import_catalogue_csv(db: Session, user_id: int, text: str) -> dict:
    """Add or update items from a CSV. Header names are matched loosely."""
    from app.billing import create_catalogue_item
    from app.gst import D
    from app.parser import canonical_unit

    raw = (text or "").strip()
    if not raw:
        raise ValueError("Paste a CSV with a header row.")
    if len(raw) > 200_000:
        raise ValueError("That file is too large.")
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        raise ValueError("The CSV needs a header row.")
    headers = {_norm(name): name for name in reader.fieldnames if name}
    name_key = _first(headers, "name", "item", "product")
    price_key = _first(headers, "price", "rate", "mrp")
    if not name_key or not price_key:
        raise ValueError("The CSV needs name and price columns.")
    unit_key = _first(headers, "unit")
    gst_key = _first(headers, "gst", "gst_rate", "gst%")
    cat_key = _first(headers, "category")
    hi_key = _first(headers, "name_hi", "hindi")
    alias_key = _first(headers, "aliases", "alias")

    existing = {item.name.strip().lower(): item for item in shop_items(db, user_id)}
    added = 0
    updated = 0
    skipped = 0
    for index, row in enumerate(reader, start=2):
        if index > 502:
            raise ValueError("Import up to 500 items at a time.")
        name = (row.get(name_key) or "").strip()
        price = (row.get(price_key) or "").strip()
        if not name or not price:
            skipped += 1
            continue
        try:
            amount = D(price)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Row {index}: price must be a number.") from exc
        if amount <= 0:
            raise ValueError(f"Row {index}: price must be more than zero.")
        unit = canonical_unit((row.get(unit_key) or "piece").strip() if unit_key else "piece") or "piece"
        gst = (row.get(gst_key) or "5").strip() if gst_key else "5"
        if gst not in {"0", "5", "12", "18"}:
            raise ValueError(f"Row {index}: GST must be 0, 5, 12 or 18.")
        aliases = []
        if alias_key and row.get(alias_key):
            aliases = [part.strip() for part in str(row.get(alias_key)).split("|") if part.strip()]
        found = existing.get(name.lower())
        if found is not None:
            found.price = f"{amount:.2f}"
            found.unit = unit
            found.gst_rate = gst
            found.active = 1
            if cat_key and row.get(cat_key):
                found.category = str(row.get(cat_key)).strip()[:32] or found.category
            if hi_key and row.get(hi_key):
                found.name_hi = str(row.get(hi_key)).strip()[:160]
            updated += 1
            continue
        item = create_catalogue_item(
            db,
            name=name[:160],
            name_hi=(str(row.get(hi_key) or "").strip()[:160] if hi_key else ""),
            aliases=aliases or [name],
            unit=unit,
            price=f"{amount:.2f}",
            gst_rate=gst,
            category=(str(row.get(cat_key) or "other").strip()[:32] if cat_key else "other"),
        )
        existing[name.lower()] = item
        added += 1
    return {"added": added, "updated": updated, "skipped": skipped}


def _norm(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())


def _first(headers: dict[str, str], *names: str) -> str | None:
    for name in names:
        key = _norm(name)
        if key in headers:
            return headers[key]
    return None
