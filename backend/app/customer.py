"""Optional customer on a bill: name, phone, GSTIN, and state."""

from __future__ import annotations

import re

from app.i18n import t
from app.states import match_state

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PHONE_RE = re.compile(r"^[6-9][0-9]{9}$")


def clean_name(value: str) -> str:
    words: list[str] = []
    for word in value.split():
        if word.isupper() or word.islower():
            words.append(word[:1].upper() + word[1:].lower())
        else:
            words.append(word)
    return " ".join(words)[:160]


def clean_phone(value: str) -> str:
    digits = re.sub(r"[\s()-]", "", value.strip())
    if digits.startswith("+91"):
        digits = digits[3:]
    elif digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return digits


def clean_gstin(value: str) -> str:
    return re.sub(r"\s", "", value).upper()


def apply_customer(bill, fields: dict) -> None:
    """Set only the keys present in ``fields``. Empty strings clear. Invalid values raise ValueError."""
    if "name" in fields and fields["name"] is not None:
        bill.customer_name = clean_name(str(fields["name"]))
    if "phone" in fields and fields["phone"] is not None:
        phone = clean_phone(str(fields["phone"]))
        if phone and not PHONE_RE.fullmatch(phone):
            raise ValueError(t("bad_phone"))
        bill.customer_phone = phone
    if "gstin" in fields and fields["gstin"] is not None:
        gstin = clean_gstin(str(fields["gstin"]))
        if gstin and not GSTIN_RE.fullmatch(gstin):
            raise ValueError(t("bad_gstin"))
        bill.customer_gstin = gstin
    if "state" in fields and fields["state"] is not None:
        raw = str(fields["state"]).strip()
        if not raw:
            bill.customer_state = ""
        else:
            matched = match_state(raw)
            if matched is None:
                raise ValueError(t("bad_state"))
            bill.customer_state = matched


def customer_dict(bill) -> dict[str, str]:
    return {
        "name": bill.customer_name or "",
        "phone": bill.customer_phone or "",
        "gstin": bill.customer_gstin or "",
        "state": bill.customer_state or "",
    }


def list_customers(db, query: str = "") -> list[dict]:
    """Customers already stored on bills, grouped by phone (or name when there is no phone)."""
    from datetime import datetime

    from sqlalchemy import select

    from app.billing import acting_user_id, owns, summarize_bill
    from app.models import Bill

    user_id = acting_user_id(db)
    needle = re.sub(r"\s+", " ", (query or "")).strip().lower()
    digits = re.sub(r"\D", "", needle)
    owner = Bill.user_id.is_(None) if user_id is None else Bill.user_id == user_id
    # Bill.lines loads with selectin, so this is a fixed number of queries however many bills there are.
    rows = db.scalars(select(Bill).where(owner).order_by(Bill.id.desc())).all()
    groups: dict[str, dict] = {}
    for bill in rows:
        if not owns(bill, user_id):
            continue
        name = (bill.customer_name or "").strip()
        phone = (bill.customer_phone or "").strip()
        if not name and not phone:
            continue
        key = phone or name.casefold()
        created = datetime.fromisoformat(bill.created_at)
        hour = created.strftime("%I").lstrip("0") or "12"
        summary = summarize_bill(bill, None) if bill.lines else None
        slot = groups.get(key)
        if slot is None:
            groups[key] = {
                "name": name,
                "phone": phone,
                "gstin": bill.customer_gstin or "",
                "state": bill.customer_state or "",
                "bill_count": 1,
                "last_bill_id": bill.id,
                "last_at": bill.created_at,
                "last_day_label": summary["day_label"] if summary else f"{created.day} {created.strftime('%b %Y')}",
                "last_time_label": summary["time_label"] if summary else f"{hour}:{created.strftime('%M %p')}",
                "last_payable": summary["payable"] if summary else "",
            }
            continue
        slot["bill_count"] += 1
        if summary and not slot["last_payable"]:
            slot["last_bill_id"] = bill.id
            slot["last_at"] = bill.created_at
            slot["last_day_label"] = summary["day_label"]
            slot["last_time_label"] = summary["time_label"]
            slot["last_payable"] = summary["payable"]
        if not slot["name"] and name:
            slot["name"] = name
        if not slot["gstin"] and bill.customer_gstin:
            slot["gstin"] = bill.customer_gstin
        if not slot["state"] and bill.customer_state:
            slot["state"] = bill.customer_state
    out = list(groups.values())
    if needle:
        out = [
            row
            for row in out
            if needle in row["name"].lower()
            or needle in row["phone"]
            or (digits and digits in re.sub(r"\D", "", row["phone"]))
        ]
    out.sort(key=lambda row: (row["last_at"] or "", row["name"].lower()), reverse=True)
    return out
