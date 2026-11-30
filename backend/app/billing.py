"""Apply a parsed utterance to the open bill and price it."""

from __future__ import annotations

import io
import json
from datetime import datetime
from decimal import Decimal
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import segno
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import upi_payee, upi_vpa
from app.gst import D, money_str, price_bill, qty_str, rupee_speech
from app.matcher import find_bill_line, match_item
from app.models import Bill, BillLine, Item, Setting
from app.parser import convert_qty

IST = ZoneInfo("Asia/Kolkata")


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def _get_setting(db: Session, key: str) -> str | None:
    row = db.get(Setting, key)
    return row.value if row else None


def _set_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def active_items(db: Session) -> list[Item]:
    return list(db.scalars(select(Item).where(Item.active == 1).order_by(Item.name)).all())


def items_by_id(db: Session) -> dict[int, Item]:
    return {item.id: item for item in db.scalars(select(Item)).all()}


def get_active_bill(db: Session) -> Bill | None:
    raw = _get_setting(db, "active_bill_id")
    if not raw:
        return None
    return db.get(Bill, int(raw))


def get_or_create_active(db: Session) -> Bill:
    bill = get_active_bill(db)
    if bill is None:
        bill = Bill(created_at=now_iso(), status="open")
        db.add(bill)
        db.flush()
        _set_setting(db, "active_bill_id", str(bill.id))
        db.commit()
        db.refresh(bill)
    return bill


def start_new_bill(db: Session) -> Bill:
    current = get_active_bill(db)
    if current is not None and current.lines:
        current.status = "closed"
        bill = Bill(created_at=now_iso(), status="open")
        db.add(bill)
        db.flush()
        _set_setting(db, "active_bill_id", str(bill.id))
        db.commit()
        db.refresh(bill)
        return bill
    if current is None:
        return get_or_create_active(db)
    return current


def _candidate(item: Item, score: float) -> dict:
    return {
        "item_id": item.id,
        "slug": item.slug,
        "name": item.name,
        "name_hi": item.name_hi,
        "unit": item.unit,
        "price": money_str(D(item.price)),
        "gst_rate": str(int(D(item.gst_rate))),
        "score": round(score, 1),
    }


def _add_line(db: Session, bill: Bill, item: Item, qty: Decimal, unit: str | None, heard: str) -> BillLine:
    final_qty, final_unit = convert_qty(D(qty), unit, item.unit)
    line = BillLine(
        bill_id=bill.id,
        item_id=item.id,
        name=item.name,
        name_hi=item.name_hi or "",
        qty=qty_str(final_qty),
        unit=final_unit,
        unit_price=money_str(D(item.price)),
        gst_rate=str(int(D(item.gst_rate))) if D(item.gst_rate) == D(item.gst_rate).to_integral() else money_str(D(item.gst_rate)),
        heard=heard,
        position=len(bill.lines) + 1,
    )
    # Keep gst_rate as the catalogue's plain integer string.
    line.gst_rate = str(int(D(item.gst_rate)))
    db.add(line)
    bill.lines.append(line)
    db.flush()
    return line


def _set_qty(line: BillLine, item: Item, qty: Decimal, unit: str | None, heard: str) -> None:
    final_qty, final_unit = convert_qty(D(qty), unit, item.unit)
    line.qty = qty_str(final_qty)
    line.unit = final_unit
    if heard:
        line.heard = heard


def apply_parsed(db: Session, bill: Bill, parsed: dict) -> dict:
    action = parsed.get("action") or "add"
    items = parsed.get("items") or []
    catalogue = active_items(db)
    by_id = items_by_id(db)
    effects: list[dict] = []

    if action == "query":
        speech = rupee_speech(_totals(bill)["payable"])
        effects.append({"type": "query", "speech": speech})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action == "share":
        speech = "Bill taiyar hai"
        effects.append({"type": "share", "speech": speech})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action == "clear":
        bill = start_new_bill(db)
        speech = "Naya bill shuru"
        effects.append({"type": "clear", "speech": speech})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action in {"update", "remove"}:
        for entry in items:
            line = find_bill_line(entry["name"], list(bill.lines), by_id)
            if line is None:
                if action == "update":
                    _add_or_ask(db, bill, catalogue, entry, effects)
                else:
                    effects.append(
                        {
                            "type": "not_found",
                            "name": entry["name"],
                            "heard": entry.get("heard") or entry["name"],
                        }
                    )
                continue
            item = by_id.get(line.item_id) if line.item_id else None
            if action == "remove":
                effects.append(
                    {
                        "type": "removed",
                        "name": line.name,
                        "heard": entry.get("heard") or entry["name"],
                        "line_id": line.id,
                    }
                )
                bill.lines.remove(line)
                db.delete(line)
            else:
                if item is None:
                    effects.append(
                        {
                            "type": "not_found",
                            "name": entry["name"],
                            "heard": entry.get("heard") or entry["name"],
                        }
                    )
                    continue
                _set_qty(line, item, D(entry["qty"]), entry.get("unit"), entry.get("heard") or "")
                effects.append(
                    {
                        "type": "updated",
                        "name": line.name,
                        "qty": line.qty,
                        "unit": line.unit,
                        "heard": line.heard,
                        "line_id": line.id,
                    }
                )
        db.flush()
        return {"bill": bill, "effects": effects, "speech": _speech(action, effects, bill), "action": action}

    for entry in items:
        _add_or_ask(db, bill, catalogue, entry, effects)
    db.flush()
    return {"bill": bill, "effects": effects, "speech": _speech(action, effects, bill), "action": action}


def _add_or_ask(db: Session, bill: Bill, catalogue: list[Item], entry: dict, effects: list[dict]) -> None:
    found = match_item(entry["name"], catalogue)
    heard = entry.get("heard") or entry["name"]
    if found.status == "match" and found.item is not None:
        line = _add_line(db, bill, found.item, D(entry["qty"]), entry.get("unit"), heard)
        effects.append(
            {
                "type": "added",
                "name": line.name,
                "qty": line.qty,
                "unit": line.unit,
                "heard": heard,
                "line_id": line.id,
                "item_id": found.item.id,
            }
        )
        return
    if found.status == "ambiguous":
        effects.append(
            {
                "type": "ambiguous",
                "name": entry["name"],
                "qty": qty_str(D(entry["qty"])) if entry.get("qty") is not None else "1",
                "unit": entry.get("unit"),
                "heard": heard,
                "candidates": [_candidate(item, found.score) for item in found.candidates],
            }
        )
        return
    effects.append(
        {
            "type": "unknown",
            "name": entry["name"],
            "qty": qty_str(D(entry["qty"])) if entry.get("qty") is not None else "1",
            "unit": entry.get("unit"),
            "heard": heard,
        }
    )


def add_known(
    db: Session,
    bill: Bill,
    item: Item,
    qty: Decimal,
    unit: str | None,
    heard: str,
) -> BillLine:
    line = _add_line(db, bill, item, qty, unit, heard)
    db.commit()
    db.refresh(bill)
    return line


def _speech(action: str, effects: list[dict], bill: Bill) -> str:
    if any(effect["type"] == "query" for effect in effects):
        return rupee_speech(_totals(bill)["payable"])
    ambiguous = [effect for effect in effects if effect["type"] == "ambiguous"]
    added = [effect for effect in effects if effect["type"] == "added"]
    updated = [effect for effect in effects if effect["type"] == "updated"]
    removed = [effect for effect in effects if effect["type"] == "removed"]
    unknown = [effect for effect in effects if effect["type"] == "unknown"]
    if ambiguous and not added and not updated:
        return "Kaunsa wala?"
    if action == "update" and len(updated) == 1 and not ambiguous:
        row = updated[0]
        return f"{row['name']} {row['qty']} kar diya"
    if removed and not added and not ambiguous:
        return f"{removed[0]['name']} hata diya"
    if unknown and not added and not ambiguous:
        return f"{unknown[0]['name']} catalogue mein nahi hai"
    if added and not ambiguous:
        n = len(added)
        words = {1: "Ek cheez", 2: "Do cheezein", 3: "Teen cheezein", 4: "Char cheezein"}
        return f"{words.get(n, str(n) + ' cheezein')} jod di"
    if ambiguous:
        return "Kaunsa wala?"
    return "Samajh nahi aaya. Dobara boliye."


def _totals(bill: Bill) -> dict:
    rows = [
        {
            "qty": D(line.qty),
            "unit_price": D(line.unit_price),
            "gst_rate": D(line.gst_rate),
        }
        for line in bill.lines
    ]
    return price_bill(rows)


def upi_uri(bill: Bill, payable: Decimal) -> str | None:
    vpa = upi_vpa()
    if not vpa:
        return None
    params = {
        "pa": vpa,
        "pn": upi_payee(),
        "am": f"{payable:.2f}",
        "cu": "INR",
        "tn": f"Bill Bolo {bill.id}",
    }
    return "upi://pay?" + urlencode(params)


def qr_svg(uri: str | None) -> str | None:
    if not uri:
        return None
    qr = segno.make(uri, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="svg", scale=4, dark="#1F2A5C", light="white", xmldecl=False)
    return buffer.getvalue().decode()


def _clock(when: datetime) -> str:
    hour = when.strftime("%I").lstrip("0") or "12"
    return f"{when.day} {when.strftime('%b')}, {hour}:{when.strftime('%M %p')}"


def whatsapp_text(bill: Bill, totals: dict) -> str:
    when = _clock(datetime.fromisoformat(bill.created_at))
    lines = [f"Bill Bolo", f"Bill #{bill.id} · {when}", ""]
    for line in bill.lines:
        lines.append(line.name)
        lines.append(
            f"{line.qty} {line.unit} × ₹{line.unit_price} = ₹{money_str(D(line.qty) * D(line.unit_price))}"
        )
    lines.append("")
    for row in totals["breakup"]:
        rate = str(int(row["rate"]))
        lines.append(
            f"GST {rate}%  taxable ₹{money_str(row['taxable'])}  CGST ₹{money_str(row['cgst'])}  SGST ₹{money_str(row['sgst'])}"
        )
    lines.append(f"Round off ₹{money_str(totals['round_off'])}")
    lines.append(f"Kul ₹{int(totals['payable'])}")
    vpa = upi_vpa()
    if vpa:
        lines.append(f"UPI: {vpa}")
    return "\n".join(lines)


def whatsapp_url(text: str) -> str:
    return "https://wa.me/?text=" + quote(text)


def serialize_bill(bill: Bill) -> dict:
    totals = _totals(bill)
    text = whatsapp_text(bill, totals)
    uri = upi_uri(bill, totals["payable"])
    created = datetime.fromisoformat(bill.created_at)
    hour = created.strftime("%I").lstrip("0") or "12"
    return {
        "id": bill.id,
        "created_at": bill.created_at,
        "day_label": f"{created.day} {created.strftime('%b %Y')}",
        "time_label": f"{hour}:{created.strftime('%M %p')}",
        "status": bill.status,
        "lines": [
            {
                "id": line.id,
                "item_id": line.item_id,
                "name": line.name,
                "name_hi": line.name_hi,
                "qty": line.qty,
                "unit": line.unit,
                "unit_price": line.unit_price,
                "gst_rate": line.gst_rate,
                "heard": line.heard,
                "gross": money_str(D(line.qty) * D(line.unit_price)),
            }
            for line in bill.lines
        ],
        "taxable_total": money_str(totals["taxable_total"]),
        "cgst_total": money_str(totals["cgst_total"]),
        "sgst_total": money_str(totals["sgst_total"]),
        "gross_total": money_str(totals["gross_total"]),
        "round_off": money_str(totals["round_off"]),
        "payable": money_str(totals["payable"]),
        "payable_rupees": int(totals["payable"]),
        "breakup": [
            {
                "rate": str(int(row["rate"])),
                "taxable": money_str(row["taxable"]),
                "cgst": money_str(row["cgst"]),
                "sgst": money_str(row["sgst"]),
                "gross": money_str(row["gross"]),
            }
            for row in totals["breakup"]
        ],
        "upi_uri": uri,
        "qr_svg": qr_svg(uri),
        "whatsapp_url": whatsapp_url(text),
        "whatsapp_text": text,
        "speech_total": rupee_speech(totals["payable"]),
    }


def summarize_bill(bill: Bill, active_id: int | None) -> dict:
    totals = _totals(bill)
    created = datetime.fromisoformat(bill.created_at)
    hour = created.strftime("%I").lstrip("0") or "12"
    names = [line.name for line in bill.lines]
    return {
        "id": bill.id,
        "created_at": bill.created_at,
        "day_label": f"{created.day} {created.strftime('%b %Y')}",
        "time_label": f"{hour}:{created.strftime('%M %p')}",
        "status": bill.status,
        "is_active": bill.id == active_id,
        "item_count": len(bill.lines),
        "names": names,
        "payable": money_str(totals["payable"]),
        "payable_rupees": int(totals["payable"]),
    }


def parsed_for_json(parsed: dict) -> dict:
    items = []
    for entry in parsed.get("items") or []:
        qty = entry.get("qty")
        items.append(
            {
                "name": entry.get("name"),
                "qty": float(qty) if isinstance(qty, Decimal) else qty,
                "unit": entry.get("unit"),
                "heard": entry.get("heard"),
            }
        )
    return {"action": parsed.get("action"), "items": items}


def slugify(name: str, db: Session) -> str:
    from app.textnorm import normalize

    base = normalize(name).replace(" ", "-")
    base = "".join(ch for ch in base if ch.isalnum() or ch == "-").strip("-") or "item"
    slug = base
    n = 2
    while db.scalar(select(Item.id).where(Item.slug == slug)) is not None:
        slug = f"{base}-{n}"
        n += 1
    return slug


def create_catalogue_item(
    db: Session,
    *,
    name: str,
    name_hi: str,
    aliases: list[str],
    unit: str,
    price: str,
    gst_rate: str,
    category: str,
) -> Item:
    clean_aliases = []
    for alias in aliases:
        alias = alias.strip()
        if alias and alias not in clean_aliases:
            clean_aliases.append(alias)
    if name not in clean_aliases:
        clean_aliases.insert(0, name)
    item = Item(
        slug=slugify(name, db),
        name=name.strip(),
        name_hi=(name_hi or "").strip(),
        aliases=json.dumps(clean_aliases, ensure_ascii=False),
        unit=unit,
        price=money_str(D(price)),
        gst_rate=str(int(D(gst_rate))),
        category=category or "other",
        active=1,
    )
    db.add(item)
    db.flush()
    return item
