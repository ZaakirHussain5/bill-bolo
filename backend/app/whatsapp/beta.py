"""WhatsApp beta customers, confirmed bills, trial count, and the operator log."""

from __future__ import annotations

import json

from sqlalchemy import select

from app.billing import now_iso
from app.models import BetaActivity, BetaBill, BetaCustomer

FREE_BILLS = 5
# Payment is not built. When the trial ends, this is the only next step.
PAYMENT_PLACEHOLDER = "payment_not_open"


def _db():
    from app import db as dbmod

    if dbmod.SessionLocal is None:
        dbmod.init_db()
    assert dbmod.SessionLocal is not None
    return dbmod.SessionLocal()


def get_customer(phone: str) -> BetaCustomer | None:
    db = _db()
    try:
        row = db.get(BetaCustomer, phone)
        if row is not None:
            db.expunge(row)
        return row
    finally:
        db.close()


def touch_customer(phone: str) -> BetaCustomer:
    db = _db()
    try:
        row = db.get(BetaCustomer, phone)
        if row is None:
            row = BetaCustomer(phone=phone, joined_at=now_iso(), free_limit=FREE_BILLS, bills_used=0, onboarded=0)
            db.add(row)
            db.commit()
            db.refresh(row)
        db.expunge(row)
        return row
    finally:
        db.close()


def save_customer(phone: str, **fields) -> BetaCustomer:
    db = _db()
    try:
        row = db.get(BetaCustomer, phone)
        if row is None:
            row = BetaCustomer(phone=phone, joined_at=now_iso(), free_limit=FREE_BILLS)
            db.add(row)
        for key, value in fields.items():
            setattr(row, key, value)
        db.commit()
        db.refresh(row)
        db.expunge(row)
        return row
    finally:
        db.close()


def trial_left(customer: BetaCustomer) -> int:
    return max(0, int(customer.free_limit or FREE_BILLS) - int(customer.bills_used or 0))


def record_confirmed_bill(phone: str, bill: dict, total: str) -> None:
    db = _db()
    try:
        customer = db.get(BetaCustomer, phone)
        if customer is None:
            customer = BetaCustomer(phone=phone, joined_at=now_iso(), free_limit=FREE_BILLS)
            db.add(customer)
        customer.bills_used = int(customer.bills_used or 0) + 1
        db.add(
            BetaBill(
                phone=phone,
                number=int(bill.get("number") or 0),
                created_at=now_iso(),
                total=total,
                customer_name=str((bill.get("customer") or {}).get("name") or ""),
                lines_json=json.dumps(bill.get("lines") or [], ensure_ascii=False),
                bill_json=json.dumps(bill, ensure_ascii=False),
            )
        )
        db.commit()
    finally:
        db.close()


def replace_bill(phone: str, number: int, bill: dict, total: str) -> None:
    db = _db()
    try:
        row = db.scalar(select(BetaBill).where(BetaBill.phone == phone, BetaBill.number == number))
        if row is None:
            return
        row.total = total
        row.customer_name = str((bill.get("customer") or {}).get("name") or "")
        row.lines_json = json.dumps(bill.get("lines") or [], ensure_ascii=False)
        row.bill_json = json.dumps(bill, ensure_ascii=False)
        db.commit()
    finally:
        db.close()


def bills_for(phone: str) -> list[BetaBill]:
    db = _db()
    try:
        rows = list(db.scalars(select(BetaBill).where(BetaBill.phone == phone).order_by(BetaBill.id.desc())).all())
        for row in rows:
            db.expunge(row)
        return rows
    finally:
        db.close()


def last_bill(phone: str) -> BetaBill | None:
    rows = bills_for(phone)
    return rows[0] if rows else None


def log_activity(phone: str, kind: str, detail: str) -> None:
    db = _db()
    try:
        db.add(BetaActivity(phone=phone, created_at=now_iso(), kind=kind, detail=(detail or "")[:2000]))
        db.commit()
    finally:
        db.close()


def list_customers() -> list[dict]:
    db = _db()
    try:
        rows = list(db.scalars(select(BetaCustomer).order_by(BetaCustomer.joined_at.desc())).all())
        return [
            {
                "phone": row.phone,
                "name": row.name or "",
                "lang": row.lang or "",
                "joined_at": row.joined_at,
                "bills_used": row.bills_used,
                "free_limit": row.free_limit,
                "trial": "open" if trial_left(row) else "ended",
                "onboarded": bool(row.onboarded),
            }
            for row in rows
        ]
    finally:
        db.close()


def list_activity(limit: int = 200) -> list[dict]:
    db = _db()
    try:
        rows = list(db.scalars(select(BetaActivity).order_by(BetaActivity.id.desc()).limit(limit)).all())
        return [
            {"id": row.id, "phone": row.phone, "created_at": row.created_at, "kind": row.kind, "detail": row.detail}
            for row in rows
        ]
    finally:
        db.close()


def grant_bills(phone: str, extra: int) -> dict:
    if extra < 1 or extra > 100:
        raise ValueError("Grant between 1 and 100 bills.")
    customer = touch_customer(phone)
    updated = save_customer(phone, free_limit=int(customer.free_limit or FREE_BILLS) + extra)
    log_activity(phone, "grant", f"Admin granted {extra} more bills. Limit is now {updated.free_limit}.")
    return {"phone": phone, "free_limit": updated.free_limit, "bills_used": updated.bills_used}
