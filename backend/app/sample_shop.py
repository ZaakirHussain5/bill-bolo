"""Sample bills for the shared demo shop.

Rows are tagged ``sample-v1``. A later run deletes only those tags on this shop.
Real bills (an empty tag) and every WhatsApp table are left alone.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import demo_reports_enabled
from app.models import Bill, BillLine, Item, Setting

TAG = "sample-v2"
SETTING_KEY = "demo_reports_seed"
IST = ZoneInfo("Asia/Kolkata")
START = date(2026, 9, 1)
END = date(2026, 12, 13)

# slug -> relative chance. Missing slugs still appear, just less often.
WEIGHTS = {
    "amul-taaza": 22,
    "aashirvaad-atta": 16,
    "sona-masoori": 10,
    "fortune-oil": 8,
    "sugar": 8,
    "parle-g": 12,
    "maggi": 7,
    "onion": 5,
    "eggs": 5,
    "potato": 4,
    "tata-salt": 3,
    "tata-tea": 3,
    "lifebuoy": 3,
    "amul-butter": 2,
    "surf-excel": 1,
    "closeup": 0,
    "dettol": 0,
    "basmati": 2,
    "toor-dal": 3,
    "britannia-bread": 3,
}

REPEATS = (
    ("Ramesh Kumar", "9845012345", "", "Karnataka", "cgst_sgst", 8),
    ("Anita Rao", "9845022222", "", "Karnataka", "cgst_sgst", 5),
    ("Imran Sheikh", "9845033333", "", "Karnataka", "cgst_sgst", 4),
    ("Lakshmi Stores", "9845044444", "", "Tamil Nadu", "igst", 3),
    ("Priya Nair", "9845055555", "", "Karnataka", "cgst_sgst", 3),
)

ONE_OFFS = (
    "Kiran Joshi",
    "Suresh Patel",
    "Meena Iyer",
    "Farhan Ali",
    "Geeta Shah",
    "Arun Menon",
    "Pooja Reddy",
    "Vikram Singh",
    "Nalini Das",
    "Harish Gupta",
    "Salma Khan",
    "Deepak Jain",
    "Kavita Nair",
    "Manoj Yadav",
    "Rekha Bose",
    "Ajay Kulkarni",
    "Shalini Paul",
    "Nitin Rao",
    "Bhavna Shah",
    "Omar Qureshi",
    "Lata Mishra",
    "Ravi Shetty",
    "Anjali Desai",
    "Prakash Gowda",
    "Sunita Verma",
    "Javed Ansari",
    "Chitra Rao",
    "Mohan Lal",
    "Asha Pillai",
    "Dev Sharma",
)


def seed_sample_shop(db: Session) -> None:
    if not demo_reports_enabled():
        return
    current = db.get(Setting, SETTING_KEY)
    if current is not None and current.value == TAG:
        return
    from app.auth import get_or_create_demo_shop

    shop = get_or_create_demo_shop(db)
    _delete_tagged(db, shop.id)
    items = list(db.scalars(select(Item).where(Item.active == 1)).all())
    if items:
        _fill(db, shop.id, items)
    if current is None:
        db.add(Setting(key=SETTING_KEY, value=TAG))
    else:
        current.value = TAG
    db.commit()


def _delete_tagged(db: Session, user_id: int) -> None:
    """Drop earlier sample rows for this shop. Empty tags and other shops stay."""
    db.execute(delete(Bill).where(Bill.user_id == user_id, Bill.seed_tag.like("sample-%")))
    db.flush()


def _fill(db: Session, user_id: int, items: list[Item]) -> None:
    rng = random.Random(20261211)
    stocked = [item for item in items if WEIGHTS.get(item.slug, 2) > 0]
    weights = [WEIGHTS.get(item.slug, 2) for item in stocked]
    one_offs = list(ONE_OFFS)
    rng.shuffle(one_offs)
    day = START
    while day <= END:
        for _ in range(_bills_today(rng, day)):
            _add_bill(db, rng, user_id, stocked, weights, one_offs, day)
        day += timedelta(days=1)
    db.flush()


def _bills_today(rng: random.Random, day: date) -> int:
    # Sunday is quieter. Every day still has a sale, so Today is never empty in the demo window.
    if day.weekday() == 6:
        return rng.choice((2, 3))
    if day.weekday() == 5:
        return rng.choice((4, 5, 6))
    return rng.choice((5, 6, 7, 8))


def _add_bill(
    db: Session,
    rng: random.Random,
    user_id: int,
    items: list[Item],
    weights: list[int],
    one_offs: list[str],
    day: date,
) -> None:
    kind = rng.choices(("walk", "repeat", "once"), weights=(46, 40, 14), k=1)[0]
    name, phone, gstin, state, tax = "", "", "", "", "cgst_sgst"
    if kind == "repeat":
        picked = rng.choices(REPEATS, weights=[row[5] for row in REPEATS], k=1)[0]
        name, phone, gstin, state, tax = picked[0], picked[1], picked[2], picked[3], picked[4]
    elif kind == "once" and one_offs:
        name = one_offs.pop()
        phone = f"9845{rng.randint(100000, 999999)}"
    hour = rng.choice((8, 9, 9, 10, 11, 12, 16, 17, 18, 18, 19, 20))
    minute = rng.randint(0, 59)
    when = datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)
    discount_kind = ""
    discount_value = "0"
    if rng.random() < 0.08:
        discount_kind = "percent"
        discount_value = rng.choice(("5", "10"))
    bill = Bill(
        created_at=when.isoformat(timespec="seconds"),
        status="closed",
        user_id=user_id,
        customer_name=name,
        customer_phone=phone,
        customer_gstin=gstin,
        customer_state=state,
        discount_kind=discount_kind,
        discount_value=discount_value,
        gst_mode="inclusive",
        tax_split=tax,
        seed_tag=TAG,
    )
    db.add(bill)
    db.flush()
    count = rng.choice((1, 2, 2, 3, 4))
    chosen = rng.choices(items, weights=weights, k=count)
    seen: set[int] = set()
    position = 0
    for item in chosen:
        if item.id in seen:
            continue
        seen.add(item.id)
        position += 1
        db.add(
            BillLine(
                bill_id=bill.id,
                item_id=item.id,
                name=item.name,
                name_hi=item.name_hi or "",
                qty=_qty(rng, item.unit, item.slug),
                unit=item.unit,
                unit_price=item.price,
                gst_rate=item.gst_rate,
                heard="",
                position=position,
            )
        )


def _qty(rng: random.Random, unit: str, slug: str) -> str:
    if slug in {"amul-taaza", "mother-dairy"}:
        return rng.choice(("2", "3", "4", "6", "6"))
    if slug in {"aashirvaad-atta", "sona-masoori", "sugar"}:
        return rng.choice(("1", "2", "2", "3", "5"))
    if unit in {"kg", "l"}:
        return rng.choice(("0.5", "1", "1", "2", "2", "3"))
    if unit == "packet":
        return rng.choice(("1", "1", "2", "3", "6"))
    return rng.choice(("1", "1", "2", "2", "4"))
