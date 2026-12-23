"""Apply a parsed utterance to the open bill and price it."""

from __future__ import annotations

import io
import json
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import segno
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import upi_payee, upi_vpa
from app.customer import apply_customer, customer_dict
from app.i18n import MESSAGES, current_lang, t, unit_word
from app.gst import D, money_str, price_bill, qty_str, rupee_speech
from app.matcher import find_bill_line, match_item, salvage_phrase
from app.models import Bill, BillLine, Item, Setting
from app.parser import canonical_unit, convert_qty
from app import guardrails

# A rate said aloud must be a believable rupee figure.
MAX_VOICE_RATE = Decimal("100000")
WEIGHABLE_UNITS = {"kg", "l"}
LONG_NAMES_SHOWN = 3

IST = ZoneInfo("Asia/Kolkata")


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def _get_setting(db: Session, key: str) -> str | None:
    row = db.get(Setting, key)
    return row.value if row else None


def _set_setting(db: Session, key: str, value: str) -> None:
    db.info.get("missing_settings", set()).discard(key)
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def active_items(db: Session) -> list[Item]:
    from app.catalogue import shop_items

    return shop_items(db, acting_user_id(db), active_only=True)


def items_by_id(db: Session) -> dict[int, Item]:
    from app.catalogue import shop_items

    return {item.id: item for item in shop_items(db, acting_user_id(db))}


def acting_user_id(db: Session) -> int | None:
    from app.auth import request_user_id
    from app.models import User

    user_id = request_user_id()
    if user_id is None or db.get(User, user_id) is None:
        return None
    return user_id


def scoped_key(name: str, user_id: int | None) -> str:
    return name if user_id is None else f"{name}:{user_id}"


def owns(bill: Bill, user_id: int | None) -> bool:
    if user_id is None:
        return bill.user_id is None
    return bill.user_id == user_id


def get_active_bill(db: Session) -> Bill | None:
    user_id = acting_user_id(db)
    raw = _get_setting(db, scoped_key("active_bill_id", user_id))
    if not raw:
        return None
    bill = db.get(Bill, int(raw))
    if bill is None or not owns(bill, user_id):
        return None
    return bill


def get_or_create_active(db: Session) -> Bill:
    user_id = acting_user_id(db)
    bill = get_active_bill(db)
    if bill is None:
        bill = Bill(created_at=now_iso(), status="open", user_id=user_id)
        db.add(bill)
        db.flush()
        _set_setting(db, scoped_key("active_bill_id", user_id), str(bill.id))
        db.commit()
        db.refresh(bill)
    return bill


def start_new_bill(db: Session) -> Bill:
    user_id = acting_user_id(db)
    current = get_active_bill(db)
    if current is not None and current.lines:
        current.status = "closed"
        bill = Bill(created_at=now_iso(), status="open", user_id=user_id)
        db.add(bill)
        db.flush()
        _set_setting(db, scoped_key("active_bill_id", user_id), str(bill.id))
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


def _add_line(
    db: Session, bill: Bill, item: Item, qty: Decimal, unit: str | None, heard: str, rate: Decimal | None = None
) -> BillLine:
    final_qty, final_unit = convert_qty(D(qty), unit, item.unit)
    line = BillLine(
        bill_id=bill.id,
        item_id=item.id,
        name=item.name,
        name_hi=item.name_hi or "",
        qty=qty_str(final_qty),
        unit=final_unit,
        # A rate said aloud overrides the catalogue rate for this line only.
        unit_price=money_str(rate if rate is not None else D(item.price)),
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


def _add_or_merge(
    db: Session, bill: Bill, item: Item, qty: Decimal, unit: str | None, heard: str, rate: Decimal | None = None
) -> tuple[BillLine, bool]:
    """Say an item twice and it is one line with the sum, not two lines."""
    final_qty, final_unit = convert_qty(D(qty), unit, item.unit)
    for line in reversed(list(bill.lines)):
        if line.item_id == item.id and line.unit == final_unit:
            line.qty = qty_str(D(line.qty) + final_qty)
            if rate is not None:
                line.unit_price = money_str(rate)  # the latest rate said wins for the whole line
            if heard:
                line.heard = heard
            db.flush()
            return line, True
    return _add_line(db, bill, item, qty, unit, heard, rate), False


def _set_qty(line: BillLine, item: Item, qty: Decimal, unit: str | None, heard: str) -> None:
    final_qty, final_unit = convert_qty(D(qty), unit, item.unit)
    line.qty = qty_str(final_qty)
    line.unit = final_unit
    if heard:
        line.heard = heard


def apply_parsed(
    db: Session, bill: Bill, parsed: dict, context: dict | None = None, text: str | None = None
) -> dict:
    # Guardrails: an answer to "big discount?" / "500 kilo atta?" from the last reply.
    if context and context.get("kind") in {"confirm_discount", "confirm_qty"} and text is not None:
        answer = guardrails.yes_no(text)
        if answer is not None:
            return _answer_confirm(db, bill, context, answer)
    screened, guard_effects, held = _screen_quantities(db, bill, parsed)
    result = _apply_parsed(db, bill, screened, context)
    if guard_effects or held:
        effects = result["effects"]
        # "Sorry, I didn't catch an item" is wrong when the guardrail already answered.
        effects[:] = [e for e in effects if not (e["type"] == "clarify" and e.get("kind") == "no_item")]
        effects.extend(guard_effects)
        if held:
            first = held[0]
            effects.append(
                _confirm_effect(
                    "confirm_qty",
                    guardrails.confirm_qty_question(first["qty"], first["unit"], first["label"]),
                    entries=held,
                    action=screened.get("action") or "add",
                    replace=list(screened.get("replace") or []),
                    **({"discount": screened["discount"]} if screened.get("discount") else {}),
                )
            )
        db.flush()
        result["speech"] = _speech(result["action"], effects, result["bill"])
    return result


def _screen_quantities(db: Session, bill: Bill, parsed: dict) -> tuple[dict, list[dict], list[dict]]:
    """Take negative, zero and huge quantities out before the bill changes.

    Negative: refused. Zero: removes the item if it is on the bill, else asks.
    Huge: held back for a yes/no question.
    """
    action = parsed.get("action") or "add"
    items = parsed.get("items") or []
    if action not in {"add", "update", "remove"} or not items:
        return parsed, [], []

    catalogue = active_items(db)
    by_id = items_by_id(db)
    kept: list[dict] = []
    effects: list[dict] = []
    held: list[dict] = []
    for raw in items:
        entry = dict(raw)
        flag = None if entry.get("_confirmed") else guardrails.entry_qty_flag(entry)
        name = entry.get("name") or ""
        if flag == "zero":
            name = guardrails.strip_zero_word(name)
            entry["name"] = name
        if flag == "negative":
            effects.append({"type": "qty_negative", "name": name, "speech": t("qty_negative")})
            continue
        if action == "remove" and flag != "zero":
            kept.append(entry)
            continue
        found = None
        if entry.get("item_id") and entry["item_id"] in by_id:
            found = by_id[entry["item_id"]]
        elif name:
            match = match_item(name, catalogue)
            if match.status == "match":
                found = match.item
        if flag == "zero":
            line = find_bill_line(name, list(bill.lines), by_id) if name else None
            if line is None and not name and action == "update":
                line = bill.lines[-1] if bill.lines else None
            if line is not None:
                effects.append({"type": "removed", "name": line.name, "heard": entry.get("heard") or name, "line_id": line.id})
                bill.lines.remove(line)
                db.delete(line)
            else:
                label = found.name if found is not None else _display_name(name or "")
                effects.append({"type": "qty_zero", "name": label, "speech": t("qty_zero_none", name=label)})
            continue
        if entry.get("_confirmed"):
            kept.append(entry)
            continue
        if not name and action == "update":
            line = bill.lines[-1] if bill.lines else None
            base_unit = line.unit if line is not None else None
            label = line.name if line is not None else ""
        else:
            base_unit = found.unit if found is not None else None
            label = found.name if found is not None else _display_name(name)
        # "100000 ka atta": rupees' worth of a loose item becomes a quantity, so check that quantity too.
        priced_qty = None
        if found is not None and _has_price(entry):
            price = voice_price(entry, found.unit, D(found.price))
            if not price["bad"] and price["qty"] is not None:
                priced_qty = price["qty"]
        if action == "add" and not entry.get("qty_given", True) and not entry.get("unit") and priced_qty is None:
            kept.append(entry)  # bare name (or a rate only): the usual flow follows
            continue
        if priced_qty is not None:
            qty, unit = priced_qty, canonical_unit(found.unit) or found.unit
        else:
            qty, unit = guardrails.entry_in_unit(entry, base_unit)
        if qty > guardrails.max_qty(unit):
            effects.append(
                {
                    "type": "qty_too_big",
                    "name": label,
                    "speech": t("qty_too_big", max=guardrails._num(guardrails.max_qty(unit)), unit=unit_word(unit)).replace("  ", " "),
                }
            )
            continue
        if guardrails.is_huge(qty, unit):
            held.append(
                {
                    "entry": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in entry.items()},
                    "qty": qty_str(qty),
                    "unit": unit,
                    "label": label,
                }
            )
            continue
        kept.append(entry)
    if len(kept) == len(items):
        return parsed, effects, held
    screened = dict(parsed)
    screened["items"] = kept
    return screened, effects, held


def _confirm_effect(kind: str, question: str, **context) -> dict:
    return {"type": "clarify", "kind": kind, "question": question, "context": {"kind": kind, **context}}


def _bill_subtotal(bill: Bill) -> Decimal:
    return D(_totals(bill)["subtotal"])


def _answer_confirm(db: Session, bill: Bill, context: dict, answer: str) -> dict:
    kind = context.get("kind")
    effects: list[dict] = []
    if kind == "confirm_discount":
        d_kind = str(context.get("discount_kind") or "")
        d_value = str(context.get("discount_value") or "0")
        if answer == "yes":
            try:
                d_kind, d_value = normalize_discount(d_kind, d_value)
            except ValueError as exc:
                effects.append({"type": "discount_error", "speech": str(exc)})
            else:
                d_kind, d_value = _cap_flat(bill, d_kind, d_value)
                bill.discount_kind = d_kind
                bill.discount_value = d_value
                effects.append({"type": "discount", "speech": _discount_speech(d_kind, d_value), "kind": d_kind, "value": d_value})
        else:
            effects.append({"type": "declined", "speech": t("discount_not_applied")})
        db.flush()
        return {"bill": bill, "effects": effects, "speech": _speech("confirm", effects, bill), "action": "confirm"}
    # confirm_qty
    pending = [dict(row) for row in (context.get("entries") or [])]
    action = str(context.get("action") or "add")
    if answer == "no":
        for row in pending:
            effects.append({"type": "declined", "speech": t("qty_not_added", name=row.get("label") or row.get("name") or "")})
        return {"bill": bill, "effects": effects, "speech": _speech("confirm", effects, bill), "action": "confirm"}
    confirmed = {"action": action, "items": [], "replace": list(context.get("replace") or [])}
    for row in pending:
        entry = dict(row.get("entry") or {})
        entry["qty"] = D(str(entry.get("qty") or "1"))
        entry["_confirmed"] = True
        confirmed["items"].append(entry)
    if context.get("discount"):
        confirmed["discount"] = context["discount"]
    return _apply_parsed(db, bill, confirmed, None)


def _apply_parsed(db: Session, bill: Bill, parsed: dict, context: dict | None = None) -> dict:
    action = parsed.get("action") or "add"
    items = [dict(entry) for entry in (parsed.get("items") or [])]
    # One catalogue query instead of two (active list + id map); same order as active_items.
    from app.catalogue import shop_items

    every_item = shop_items(db, acting_user_id(db))
    catalogue = [item for item in every_item if item.active == 1]
    by_id = {item.id: item for item in every_item}
    effects: list[dict] = []
    if parsed.get("long_input") and action in {"add", "update", "remove"}:
        # A rant: the reply is a short summary, and chatter is not billed. See _speech.
        effects.append({"type": "long_input"})

    # Answer to a follow-up question, e.g. "3" after "How many kilos of atta?".
    if context and action == "add" and items:
        kind = context.get("kind")
        first = items[0]
        if kind == "need_qty" and not first.get("name") and context.get("name"):
            first["name"] = context["name"]
            first["heard"] = f"{context.get('heard') or context['name']} · {first.get('heard') or ''}".strip(" ·")
            if context.get("item_id"):
                first["item_id"] = context["item_id"]
        elif kind == "need_item" and first.get("name") and not first.get("qty_given", True):
            first["qty"] = D(context.get("qty") or "1")
            first["unit"] = first.get("unit") or context.get("unit")
            first["qty_given"] = True

    if action == "query":
        speech = rupee_speech(_totals(bill)["payable"])
        effects.append({"type": "query", "speech": speech})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action == "share":
        missing = [line for line in bill.lines if not line.unit_price]
        if missing:
            speech = t("share_blocked", name=missing[0].name)
            effects.append({"type": "share_blocked", "speech": speech, "line_id": missing[0].id, "name": missing[0].name})
            return {"bill": bill, "effects": effects, "speech": speech, "action": action}
        speech = t("share")
        effects.append({"type": "share", "speech": speech})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action == "discount":
        try:
            kind, value = normalize_discount(
                (parsed.get("discount") or {}).get("kind", ""),
                (parsed.get("discount") or {}).get("value", "0"),
            )
        except ValueError as exc:
            speech = str(exc)
            effects.append({"type": "discount_error", "speech": speech})
            return {"bill": bill, "effects": effects, "speech": speech, "action": action}
        verdict = _discount_gate(bill, kind, value)
        if verdict is not None:
            effects.append(verdict)
            return {"bill": bill, "effects": effects, "speech": _speech(action, effects, bill), "action": action}
        kind, value = _cap_flat(bill, kind, value)
        bill.discount_kind = kind
        bill.discount_value = value
        db.flush()
        if kind == "percent":
            speech = t("discount_percent", n=value)
        elif kind == "flat":
            speech = t("discount_flat", n=value)
        else:
            speech = t("discount_cleared")
        effects.append({"type": "discount", "speech": speech, "kind": kind, "value": value})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action == "customer":
        try:
            apply_customer(bill, parsed.get("customer") or {})
        except ValueError as exc:
            speech = str(exc)
            effects.append({"type": "customer_error", "speech": speech})
            return {"bill": bill, "effects": effects, "speech": speech, "action": action}
        db.flush()
        if parsed.get("state_invalid"):
            speech = t("bad_state")
            effects.append({"type": "customer_error", "speech": speech})
            return {"bill": bill, "effects": effects, "speech": speech, "action": action}
        speech = t("customer_saved")
        effects.append({"type": "customer", "speech": speech})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action == "clear":
        bill = start_new_bill(db)
        speech = t("clear")
        effects.append({"type": "clear", "speech": speech})
        return {"bill": bill, "effects": effects, "speech": speech, "action": action}

    if action in {"update", "remove"}:
        for entry in items:
            if not entry.get("name"):
                # "no, two": correct the last line.
                line = bill.lines[-1] if bill.lines and action == "update" else None
            else:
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
            if action == "update" and _has_price(entry) and _update_with_price(line, item, entry, effects):
                continue
            if action == "update" and item is None and not line.item_id:
                final_qty, final_unit = convert_qty(D(entry["qty"]), entry.get("unit"), line.unit)
                line.qty = qty_str(final_qty)
                effects.append(
                    {"type": "updated", "name": line.name, "qty": line.qty, "unit": line.unit, "heard": line.heard, "line_id": line.id}
                )
                continue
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

    def _remove_named() -> None:
        # Runs after the adds of the same utterance, so "2 parle G, 1 packet rice, no I don't want Parle G"
        # (or "..., Parle G hatao") removes the Parle-G that was just added.
        for name in parsed.get("replace") or []:
            gone = find_bill_line(name, list(bill.lines), by_id)
            if gone is not None:
                effects.append({"type": "removed", "name": gone.name, "heard": name, "line_id": gone.id})
                bill.lines.remove(gone)
                db.delete(gone)
        for name in parsed.get("remove") or []:
            # "2 maggi daalo, atta hatao": the remove half of a mixed sentence.
            gone = find_bill_line(name, list(bill.lines), by_id)
            if gone is None:
                effects.append({"type": "not_found", "name": _display_name(name), "heard": name})
                continue
            effects.append({"type": "removed", "name": gone.name, "heard": name, "line_id": gone.id})
            bill.lines.remove(gone)
            db.delete(gone)

    for entry in items:
        _add_or_ask(db, bill, catalogue, entry, effects, by_id)
    _remove_named()
    if action == "add" and parsed.get("discount"):
        # "do kilo atta, 10 percent discount": the items above, then the bill discount.
        try:
            kind, value = normalize_discount(
                (parsed.get("discount") or {}).get("kind", ""),
                (parsed.get("discount") or {}).get("value", "0"),
            )
        except ValueError as exc:
            effects.append({"type": "discount_error", "speech": str(exc)})
        else:
            verdict = _discount_gate(bill, kind, value)
            if verdict is not None:
                effects.append(verdict)
            else:
                kind, value = _cap_flat(bill, kind, value)
                bill.discount_kind = kind
                bill.discount_value = value
                effects.append({"type": "discount", "speech": _discount_speech(kind, value), "kind": kind, "value": value})
    if not [effect for effect in effects if effect["type"] != "long_input"] and action == "add":
        effects.append(_clarify("no_item", t("ask_items")))
    db.flush()
    return {"bill": bill, "effects": effects, "speech": _speech(action, effects, bill), "action": action}


def _cap_flat(bill: Bill, kind: str, value: str) -> tuple[str, str]:
    """A flat discount is never stored above the bill's subtotal."""
    if kind == "flat":
        subtotal = _bill_subtotal(bill)
        if subtotal > 0 and D(value) > subtotal:
            return "flat", money_str(subtotal)
    return kind, value


def _discount_gate(bill: Bill, kind: str, value: str) -> dict | None:
    """None when the discount can go on now; otherwise a confirm question."""
    if kind not in {"percent", "flat"}:
        return None
    subtotal = _bill_subtotal(bill)
    if guardrails.discount_is_big(kind, value, subtotal):
        return _confirm_effect(
            "confirm_discount",
            guardrails.confirm_discount_question(kind, value),
            discount_kind=kind,
            discount_value=value,
        )
    return None


def _spoken_number(value: str) -> str:
    """20.00 is said as 20, 12.50 stays 12.50."""
    text = str(value or "0").strip()
    if "." in text:
        whole, _, frac = text.partition(".")
        if frac.strip("0") == "":
            return whole or "0"
    return text


def _discount_speech(kind: str, value: str, lang: str | None = None) -> str:
    if kind == "percent":
        return t("discount_percent", lang, n=_spoken_number(value))
    if kind == "flat":
        return t("discount_flat", lang, n=_spoken_number(value))
    return t("discount_cleared", lang)


def _clarify(kind: str, question: str, **context) -> dict:
    return {"type": "clarify", "kind": kind, "question": question, "context": {"kind": kind, **context}}


def _qty_key(unit: str | None) -> str:
    if unit == "kg":
        return "ask_qty_kg"
    if unit == "l":
        return "ask_qty_l"
    return "ask_qty"


def _qty_question(name: str, unit: str | None) -> str:
    return t(_qty_key(unit), name=name)


def _clarify_text(effect: dict, lang: str) -> str:
    """The same follow-up question, rendered in ``lang``."""
    ctx = effect.get("context") or {}
    kind = effect.get("kind") or ctx.get("kind")
    if kind == "need_item":
        qty = str(ctx.get("qty") or "")
        label = f"{qty} {unit_word(ctx.get('unit'), lang)}".strip()
        return t("ask_item", lang, qty=label)
    if kind == "need_qty":
        raw = str(ctx.get("name") or "")
        name = _display_name(raw) if raw else raw
        return t(_qty_key(ctx.get("unit")), lang, name=name)
    if kind == "no_item":
        return t("ask_items", lang)
    if kind == "confirm_discount":
        return guardrails.confirm_discount_question(str(ctx.get("discount_kind") or ""), str(ctx.get("discount_value") or "0"), lang)
    if kind == "confirm_qty":
        first = (ctx.get("entries") or [{}])[0]
        return guardrails.confirm_qty_question(str(first.get("qty") or ""), first.get("unit"), str(first.get("label") or ""), lang)
    return str(effect.get("question") or t("didnt_get", lang))


def _display_name(raw: str) -> str:
    words = [word for word in raw.strip().split() if word]
    return " ".join(word[:1].upper() + word[1:] for word in words)[:160] or raw



def _has_price(entry: dict) -> bool:
    return entry.get("rate") is not None or entry.get("amount") is not None


def _rate_in_unit(rate: Decimal, rate_unit: str | None, item_unit: str) -> Decimal:
    """A rate said "per gram" or "per dozen" restated per the line's own unit."""
    said = canonical_unit(rate_unit) if rate_unit else None
    if said == "g" and item_unit == "kg":
        return rate * 1000
    if said == "ml" and item_unit == "l":
        return rate * 1000
    if said == "dozen" and item_unit == "piece":
        return rate / 12
    return rate


def voice_price(entry: dict, item_unit: str, catalogue_rate: Decimal | None) -> dict:
    """What a price said aloud means for one line.

    "rate" is a per-unit rate and wins over the catalogue rate for this line:
      "doodh 30 rupaye", "milk at 30", "ek soap 40 wala", "2 kilo atta 45 rupaye kilo".
    "amount" is a rupee figure with no "per":
      "total" ("2 milk for 60 rupees", "100 rupees worth of atta") is the line total.
      "ka" ("100 ka atta", "maggi 14 ka") reads by the item: loose goods (kg, litre) are rupees' worth,
      packed goods (packet, piece) are the pack price, i.e. the rate.
    A total with a quantity gives rate = total / qty. A total without a quantity on loose goods gives
    qty = total / rate. Otherwise the figure is the rate for one.

    Returns {"rate": Decimal | None, "qty": Decimal | None, "rate_only": bool, "bad": bool}.
    qty is set only when it was worked out from the rupees, in the item's own unit.
    """
    out: dict = {"rate": None, "qty": None, "rate_only": False, "bad": False}
    iu = canonical_unit(item_unit) or item_unit
    qty_said = bool(entry.get("qty_given", True)) or bool(entry.get("unit"))
    rate: Decimal | None = None
    # "ek dozen anda 84 rupaye": a price said with a dozen is per dozen.
    per_dozen = canonical_unit(entry.get("unit")) == "dozen" and iu == "piece"
    if entry.get("rate") is not None:
        rate_unit = entry.get("rate_unit") or ("dozen" if per_dozen else None)
        rate = _rate_in_unit(D(entry["rate"]), rate_unit, iu)
    elif entry.get("amount") is not None:
        amount = D(entry["amount"])
        weighable = iu in WEIGHABLE_UNITS
        if entry.get("amount_kind") != "total" and not weighable:
            rate = amount / 12 if per_dozen else amount
        elif qty_said:
            qty, _unit = convert_qty(D(entry["qty"]), entry.get("unit"), iu)
            if qty <= 0:
                out["bad"] = True
                return out
            rate = amount / qty
        elif weighable and catalogue_rate is not None and catalogue_rate > 0:
            qty = (amount / catalogue_rate).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            if qty <= 0:
                out["bad"] = True
                return out
            out["qty"] = qty
        else:
            rate = amount
    if rate is not None:
        rate = rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if rate <= 0 or rate > MAX_VOICE_RATE:
            out["bad"] = True
            return out
        out["rate"] = rate
    out["rate_only"] = out["rate"] is not None and out["qty"] is None and not qty_said
    return out


def _update_with_price(line: BillLine, item: Item | None, entry: dict, effects: list[dict]) -> bool:
    """"atta 50 rupaye kar do", "milk rate 32": change a line's rate (and its quantity only if one was said)."""
    current = D(line.unit_price) if line.unit_price else (D(item.price) if item is not None else None)
    price = voice_price(entry, line.unit, current)
    if price["bad"]:
        effects.append({"type": "rate_error", "name": line.name})
        for key in ("rate", "rate_unit", "amount", "amount_kind"):
            entry.pop(key, None)
        return not (entry.get("qty_given", True) or entry.get("unit"))
    if price["rate"] is not None:
        line.unit_price = money_str(price["rate"])
    changed_qty = price["qty"] is not None or bool(entry.get("qty_given", True) or entry.get("unit"))
    if price["qty"] is not None:
        line.qty = qty_str(price["qty"])
    elif changed_qty:
        final_qty, final_unit = convert_qty(D(entry["qty"]), entry.get("unit"), line.unit)
        line.qty = qty_str(final_qty)
        line.unit = final_unit
    if entry.get("heard"):
        line.heard = entry["heard"]
    effects.append(
        {
            "type": "updated" if changed_qty else "rate_set",
            "name": line.name,
            "qty": line.qty,
            "unit": line.unit,
            "rate": line.unit_price,
            "heard": line.heard,
            "line_id": line.id,
        }
    )
    return True


def _add_unknown_line(db: Session, bill: Bill, entry: dict, heard: str, rate: Decimal | None = None) -> BillLine:
    """An item not in the catalogue goes on the bill with an empty rate to fill in."""
    spoken = canonical_unit(entry.get("unit")) if entry.get("unit") else None
    qty = D(entry["qty"])
    unit = spoken or "piece"
    if spoken == "g":
        qty, unit = qty / Decimal(1000), "kg"
    elif spoken == "ml":
        qty, unit = qty / Decimal(1000), "l"
    elif spoken == "dozen":
        qty, unit = qty * Decimal(12), "piece"
    line = BillLine(
        bill_id=bill.id,
        item_id=None,
        name=_display_name(entry["name"]),
        name_hi="",
        qty=qty_str(qty),
        unit=unit,
        unit_price=money_str(rate) if rate is not None else "",
        gst_rate="5",
        heard=heard,
        position=len(bill.lines) + 1,
    )
    db.add(line)
    bill.lines.append(line)
    db.flush()
    return line


def _same_unknown_line(bill: Bill, entry: dict) -> BillLine | None:
    spoken = canonical_unit(entry.get("unit")) if entry.get("unit") else None
    unit = {"g": "kg", "ml": "l", "dozen": "piece"}.get(spoken or "", spoken or "piece")
    key = _display_name(entry["name"]).lower()
    for line in reversed(list(bill.lines)):
        if line.item_id is None and (line.name or "").lower() == key and line.unit == unit:
            return line
    return None


def _add_or_ask(
    db: Session, bill: Bill, catalogue: list[Item], entry: dict, effects: list[dict], by_id: dict | None = None
) -> None:
    heard = entry.get("heard") or entry.get("name") or ""
    has_clarify = any(effect["type"] == "clarify" for effect in effects)
    if not entry.get("name"):
        # Quantity without an item.
        if not has_clarify:
            qty = qty_str(D(entry["qty"]))
            unit = entry.get("unit")
            label = f"{qty} {unit_word(unit)}".strip()
            effects.append(_clarify("need_item", t("ask_item", qty=label), qty=qty, unit=unit))
        return
    if entry.get("item_id") and by_id and entry["item_id"] in by_id:
        from app.matcher import Match
        found = Match(status="match", item=by_id[entry["item_id"]], candidates=[by_id[entry["item_id"]]], score=100.0)
    else:
        found = match_item(entry["name"], catalogue)
    if found.status == "ambiguous" and _has_price(entry):
        # "ek soap 40 wala": if exactly one of the candidates costs 40, that is the one.
        said = entry.get("rate") if entry.get("rate") is not None else (
            entry.get("amount") if entry.get("amount_kind") == "ka" else None
        )
        same_price = [row for row in found.candidates if said is not None and D(row.price) == D(said)]
        if len(same_price) == 1:
            from app.matcher import Match

            found = Match(status="match", item=same_price[0], candidates=same_price, score=found.score)
    priced: dict | None = None
    if _has_price(entry) and found.status == "match" and found.item is not None:
        item = found.item
        existing = next((row for row in reversed(list(bill.lines)) if row.item_id == item.id), None)
        current = D(existing.unit_price) if existing is not None and existing.unit_price else D(item.price)
        priced = voice_price(entry, item.unit, current)
        if priced["bad"]:
            effects.append({"type": "rate_error", "name": item.name})
            priced = None
        elif priced["rate_only"] and existing is not None:
            # "doodh 30 rupaye" with milk already on the bill: change its rate, not its quantity.
            existing.unit_price = money_str(priced["rate"])
            db.flush()
            effects.append(
                {
                    "type": "rate_set",
                    "name": existing.name,
                    "rate": existing.unit_price,
                    "qty": existing.qty,
                    "unit": existing.unit,
                    "heard": heard,
                    "line_id": existing.id,
                    "item_id": item.id,
                }
            )
            return
    bare = not entry.get("qty_given", True) and not entry.get("unit") and priced is None
    if bare and found.status == "match" and found.item is not None:
        if not has_clarify:
            effects.append(
                _clarify(
                    "need_qty",
                    _qty_question(found.item.name, found.item.unit),
                    name=found.item.name,
                    item_id=found.item.id,
                    heard=heard,
                    unit=found.item.unit,
                )
            )
        return
    if found.status == "match" and found.item is not None:
        qty_in, unit_in, rate = entry["qty"], entry.get("unit"), None
        spoken = canonical_unit(unit_in) if unit_in else None
        converted, _ = convert_qty(D(qty_in), unit_in, found.item.unit)
        if (
            spoken in {"kg", "g", "l", "ml"}
            and canonical_unit(found.item.unit) in {"packet", "piece"}
            and converted != converted.to_integral_value()
            and not has_clarify
        ):
            # "pav kilo chai patti" on an item sold by the packet: a fraction of a packet is not a quantity.
            effects.append(
                _clarify(
                    "need_qty",
                    t("ask_qty", name=found.item.name),
                    name=found.item.name,
                    item_id=found.item.id,
                    heard=heard,
                    unit=found.item.unit,
                )
            )
            return
        if priced is not None:
            rate = priced["rate"]
            if priced["qty"] is not None:
                qty_in, unit_in = priced["qty"], None
        line, merged = _add_or_merge(db, bill, found.item, D(qty_in), unit_in, heard, rate)
        effect = {
            # A merged line reads as "updated" so Undo puts the old quantity back.
            "type": "updated" if merged else "added",
            "merged": merged,
            "name": line.name,
            "qty": line.qty,
            "unit": line.unit,
            "heard": heard,
            "line_id": line.id,
            "item_id": found.item.id,
        }
        if rate is not None:
            effect["rate"] = line.unit_price
        effects.append(effect)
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
    long_mode = any(effect["type"] == "long_input" for effect in effects)
    if (len(entry["name"].split()) > 5 or (long_mode and len(entry["name"].split()) > 1)) and not entry.get("salvaged"):
        # "mehmaan aaye hain isliye do kilo atta": keep the product, drop the chatter around it.
        rescued = salvage_phrase(entry["name"], catalogue)
        if rescued:
            return _add_or_ask(db, bill, catalogue, {**entry, "name": rescued, "salvaged": True}, effects, by_id)
    spoken_unit = canonical_unit(entry.get("unit")) if entry.get("unit") else None
    unknown_unit = {"g": "kg", "ml": "l", "dozen": "piece"}.get(spoken_unit or "", spoken_unit or "piece")
    rate: Decimal | None = None
    if _has_price(entry):
        said = voice_price(entry, unknown_unit, None)
        if said["bad"]:
            effects.append({"type": "rate_error", "name": _display_name(entry["name"])})
            bare = not entry.get("qty_given", True) and not entry.get("unit")
        else:
            rate, bare = said["rate"], False
    if len(entry["name"].split()) > 5 or (long_mode and not (entry.get("unit") or rate is not None)):
        # Not a product name: a sentence, or chatter inside a long rant. Do not bill it.
        if not has_clarify and not long_mode:
            effects.append(_clarify("no_item", t("ask_items")))
        return
    if bare:
        # A lone unknown word: "hello", "quinoa", gibberish. Ask, do not bill it.
        if not has_clarify:
            if len(entry["name"].split()) <= 2:
                name = _display_name(entry["name"])
                effects.append(_clarify("need_qty", t("ask_qty", name=name), name=entry["name"], heard=heard))
            else:
                effects.append(_clarify("no_item", t("ask_items")))
        return
    same = _same_unknown_line(bill, entry)
    if same is not None:
        spoken = canonical_unit(entry.get("unit")) if entry.get("unit") else None
        extra = D(entry["qty"])
        if spoken == "g":
            extra = extra / Decimal(1000)
        elif spoken == "ml":
            extra = extra / Decimal(1000)
        elif spoken == "dozen":
            extra = extra * Decimal(12)
        same.qty = qty_str(D(same.qty) + extra)
        if rate is not None:
            same.unit_price = money_str(rate)
        db.flush()
        merged_effect = {"type": "updated", "merged": True, "name": same.name, "qty": same.qty, "unit": same.unit, "heard": heard, "line_id": same.id}
        if rate is not None:
            merged_effect["rate"] = same.unit_price
        effects.append(merged_effect)
        return
    line = _add_unknown_line(db, bill, entry, heard, rate)
    new_effect = {
        # With a rate said aloud the line is complete; without one it waits for a rate.
        "type": "unknown" if rate is None else "added",
        "name": line.name,
        "qty": line.qty,
        "unit": line.unit,
        "heard": heard,
        "line_id": line.id,
    }
    if rate is not None:
        new_effect["rate"] = line.unit_price
    effects.append(new_effect)


def choose_price(item: Item, qty: Decimal, unit: str | None, heard: str) -> tuple[Decimal, str | None, Decimal | None]:
    """A rate said with an ambiguous item ("ek soap 40 wala") is kept in what was heard.
    When the shopkeeper picks the item, read it back from there. Returns (qty, unit, rate)."""
    from app.parser import parse_chunk

    entry = parse_chunk(heard or "")
    if not entry or not _has_price(entry):
        return qty, unit, None
    entry = {**entry, "qty": qty, "unit": unit}
    entry["qty_given"] = True if (unit or qty != 1) else entry.get("qty_given", True)
    price = voice_price(entry, item.unit, D(item.price))
    if price["bad"]:
        return qty, unit, None
    if price["qty"] is not None:
        return price["qty"], None, price["rate"]
    return qty, unit, price["rate"]


def add_known(
    db: Session,
    bill: Bill,
    item: Item,
    qty: Decimal,
    unit: str | None,
    heard: str,
    rate: Decimal | None = None,
) -> BillLine:
    line, _ = _add_or_merge(db, bill, item, qty, unit, heard, rate)
    db.commit()
    db.refresh(bill)
    return line


def _speech(action: str, effects: list[dict], bill: Bill, lang: str | None = None) -> str:
    lang = lang or current_lang()
    if any(effect["type"] == "query" for effect in effects):
        return rupee_speech(_totals(bill)["payable"], lang)
    if any(effect["type"] == "long_input" for effect in effects):
        return _long_summary(effects, bill, lang)
    ambiguous = [effect for effect in effects if effect["type"] == "ambiguous"]
    added = [effect for effect in effects if effect["type"] == "added" or (effect["type"] == "updated" and effect.get("merged"))]
    updated = [effect for effect in effects if effect["type"] == "updated" and not effect.get("merged")]
    removed = [effect for effect in effects if effect["type"] == "removed"]
    unknown = [effect for effect in effects if effect["type"] == "unknown"]
    clarify = [effect for effect in effects if effect["type"] == "clarify"]
    not_found = [effect for effect in effects if effect["type"] == "not_found"]
    rated = [effect for effect in effects if effect.get("rate") or effect["type"] == "rate_set"]
    parts: list[str] = []
    guard_parts = [effect["speech"] for effect in effects if effect["type"] in _GUARD_SPEECH and effect.get("speech")]
    if action == "update" and len(updated) == 1 and not ambiguous:
        row = updated[0]
        parts.append(t("updated", lang, name=row["name"], qty=row["qty"]))
    elif action == "update" and len(updated) > 1 and not ambiguous:
        parts.append(t("updated_n", lang, n=len(updated)))
    elif removed and not added:
        parts.append(_removed_speech(removed, lang))
    elif added:
        n = len(added)
        parts.append(t("added_1", lang) if n == 1 else t("added_n", lang, n=n))
        if removed:
            # "2 maggi daalo, atta hatao": say both halves.
            parts.append(_removed_speech(removed, lang))
    for effect in rated[:2]:
        parts.append(t("rate_set", lang, name=effect["name"], rate=_spoken_number(effect.get("rate") or "0")))
    if any(effect["type"] == "rate_error" for effect in effects):
        parts.append(t("bad_rate", lang))
    for effect in not_found[:1]:
        parts.append(t("not_on_bill", lang, name=effect["name"]))
    if unknown:
        parts.append(t("added_unknown", lang, name=unknown[0]["name"]))
    for effect in effects:
        if effect["type"] == "discount":
            parts.append(_discount_speech(effect.get("kind") or "", effect.get("value") or "0", lang))
        elif effect["type"] == "discount_error":
            parts.append(_retell(effect.get("speech") or "", lang) if effect.get("speech") and effect["speech"] != t("bad_discount") else t("bad_discount", lang))
    if ambiguous:
        parts.append(t("which", lang))
    elif clarify:
        parts.append(_clarify_text(clarify[0], lang))
    parts.extend(guard_parts)
    if not parts:
        return t("didnt_get", lang)
    return _sentences(parts, lang)


def _removed_speech(removed: list[dict], lang: str) -> str:
    if len(removed) == 1:
        return t("removed", lang, name=removed[0]["name"])
    return t("removed_n", lang, n=len(removed))


def _long_summary(effects: list[dict], bill: Bill, lang: str) -> str:
    """A long rant gets a short reply: how many items, the bill total, the first few names. Never an echo."""
    names: list[str] = []
    for effect in effects:
        if effect["type"] in {"added", "updated", "unknown", "rate_set"} and effect.get("name") and effect["name"] not in names:
            names.append(effect["name"])
    ambiguous = [effect for effect in effects if effect["type"] == "ambiguous"]
    clarify = [effect for effect in effects if effect["type"] == "clarify"]
    removed = [effect for effect in effects if effect["type"] == "removed"]
    parts: list[str] = []
    if names:
        shown = ", ".join(name[:40] for name in names[:LONG_NAMES_SHOWN])
        if len(names) > LONG_NAMES_SHOWN:
            shown += " " + t("and_more", lang, more=len(names) - LONG_NAMES_SHOWN)
        total = _spoken_number(str(int(_totals(bill)["payable"])))
        key = "long_summary_one" if len(names) == 1 else "long_summary"
        parts.append(t(key, lang, n=len(names), total=total, names=shown))
    if removed:
        parts.append(_removed_speech(removed, lang))
    if ambiguous:
        parts.append(t("which", lang))
    elif clarify:
        parts.append(_clarify_text(clarify[0], lang)[:120])
    unknown = [effect for effect in effects if effect["type"] == "unknown"]
    if unknown:
        parts.append(t("added_unknown", lang, name=unknown[0]["name"][:40]))
    # Guardrail replies (negative, zero, too big) still get said in a long rant.
    parts.extend(effect["speech"] for effect in effects if effect["type"] in _GUARD_SPEECH and effect.get("speech"))
    if not parts:
        return t("ask_items", lang)
    return _sentences(parts, lang)


_GUARD_SPEECH = {"qty_negative", "qty_zero", "qty_too_big", "declined"}


def _sentences(parts: list[str], lang: str) -> str:
    """Join reply pieces as separate sentences so they don't run together when read or spoken."""
    stop = "।" if lang == "hi" else "."
    out = []
    for i, part in enumerate(parts):
        part = part.strip()
        if i < len(parts) - 1 and part and part[-1] not in ".?!।":
            part += stop
        out.append(part)
    return " ".join(out)


def _retell(text: str, lang: str) -> str:
    """Say a fixed error again in ``lang``. Formatted sentences are left as stored."""
    for key, table in MESSAGES.items():
        if "{" in table.get("en", ""):
            continue
        if text and text in table.values():
            return t(key, lang)
    return text


def reply_speech(result: dict, lang: str) -> str:
    """The reply spoken aloud. On-screen ``speech`` stays in the dropdown language."""
    if lang == current_lang():
        return result["speech"]
    effects = result["effects"]
    bill = result["bill"]
    for effect in effects:
        kind = effect["type"]
        if kind == "share_blocked":
            return t("share_blocked", lang, name=effect.get("name") or "")
        if kind == "share":
            return t("share", lang)
        if kind in {"discount_error", "discount"} and result.get("action") != "discount":
            continue
        if kind == "discount_error":
            return t("bad_discount", lang)
        if kind == "discount":
            value = effect.get("value")
            discount_kind = effect.get("kind") or ""
            if discount_kind == "percent":
                return t("discount_percent", lang, n=value)
            if discount_kind == "flat":
                return t("discount_flat", lang, n=value)
            return t("discount_cleared", lang)
        if kind == "customer_error":
            return _retell(effect.get("speech") or "", lang)
        if kind == "customer":
            return t("customer_saved", lang)
        if kind == "clear":
            return t("clear", lang)
    return _speech(result["action"], effects, bill, lang)


def shop_state(bill: Bill) -> str:
    from sqlalchemy.orm import object_session

    session = object_session(bill)
    if session is None:
        return ""
    key = scoped_key("shop_state", bill.user_id)
    # session.get caches rows it finds, but a missing row is queried again every time.
    # Remember misses for this session so pricing many bills costs one lookup, not one per bill.
    missing = session.info.setdefault("missing_settings", set())
    if key in missing:
        return ""
    row = session.get(Setting, key)
    if row is None:
        missing.add(key)
        return ""
    return row.value or ""


def resolved_tax_split(bill: Bill) -> str:
    choice = (getattr(bill, "tax_split", None) or "auto").strip()
    if choice in {"cgst_sgst", "igst"}:
        return choice
    shop = shop_state(bill)
    customer = bill.customer_state or ""
    if shop and customer and shop != customer:
        return "igst"
    return "cgst_sgst"


def _totals(bill: Bill) -> dict:
    rows = [
        {
            "id": line.id,
            "qty": D(line.qty),
            "unit_price": D(line.unit_price),
            "gst_rate": D(line.gst_rate),
            "discount_kind": getattr(line, "discount_kind", "") or "",
            "discount_value": getattr(line, "discount_value", "") or "0",
        }
        for line in bill.lines
        if line.unit_price
    ]
    return price_bill(
        rows,
        discount_kind=getattr(bill, "discount_kind", "") or "",
        discount_value=getattr(bill, "discount_value", "") or "0",
        gst_mode=getattr(bill, "gst_mode", "") or "inclusive",
        tax_split=resolved_tax_split(bill),
    )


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
    qr.save(buffer, kind="svg", scale=4, dark="#1F2A4D", light="white", xmldecl=False)
    return buffer.getvalue().decode()


def _clock(when: datetime) -> str:
    hour = when.strftime("%I").lstrip("0") or "12"
    return f"{when.day} {when.strftime('%b')}, {hour}:{when.strftime('%M %p')}"


def whatsapp_text(bill: Bill, totals: dict) -> str:
    when = _clock(datetime.fromisoformat(bill.created_at))
    lines = [f"Bill Bolo", f"Bill #{bill.id} · {when}", ""]
    priced = {row.get("id"): row for row in totals["lines"]}
    customer = customer_dict(bill)
    if customer["name"]:
        lines.append(customer["name"])
    if customer["phone"]:
        lines.append(customer["phone"])
    if customer["gstin"]:
        lines.append(f"GSTIN {customer['gstin']}")
    if customer["state"]:
        lines.append(customer["state"])
    if any(customer.values()):
        lines.append("")
    for line in bill.lines:
        if not line.unit_price:
            continue
        lines.append(line.name)
        amount = priced.get(line.id)
        shown = money_str(amount["gross"]) if amount else money_str(D(line.qty) * D(line.unit_price))
        lines.append(f"{line.qty} {line.unit} × ₹{line.unit_price} = ₹{shown}")
    lines.append("")
    lines.append(f"Subtotal ₹{money_str(totals['subtotal'])}")
    if totals["discount_total"]:
        lines.append(f"Discount ₹{money_str(totals['discount_total'])}")
    lines.append(f"Taxable ₹{money_str(totals['taxable_total'])}")
    if totals["tax_split"] == "igst":
        lines.append(f"IGST ₹{money_str(totals['igst_total'])}")
    else:
        lines.append(f"CGST ₹{money_str(totals['cgst_total'])}")
        lines.append(f"SGST ₹{money_str(totals['sgst_total'])}")
    lines.append(f"Round off ₹{money_str(totals['round_off'])}")
    lines.append(f"{t('total_label')} ₹{int(totals['payable'])}")
    vpa = upi_vpa()
    if vpa:
        lines.append(f"UPI: {vpa}")
    return "\n".join(lines)


def whatsapp_url(text: str) -> str:
    return "https://wa.me/?text=" + quote(text)


def serialize_bill(bill: Bill) -> dict:
    totals = _totals(bill)
    priced = {row.get("id"): row for row in totals["lines"]}
    missing = [line for line in bill.lines if not line.unit_price]
    ready = not missing
    text = whatsapp_text(bill, totals)
    uri = upi_uri(bill, totals["payable"]) if ready else None
    created = datetime.fromisoformat(bill.created_at)
    hour = created.strftime("%I").lstrip("0") or "12"
    applied = totals["tax_split"]
    return {
        "id": bill.id,
        "created_at": bill.created_at,
        "day_label": f"{created.day} {created.strftime('%b %Y')}",
        "time_label": f"{hour}:{created.strftime('%M %p')}",
        "status": bill.status,
        "customer": customer_dict(bill),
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
                "needs_rate": not line.unit_price,
                "discount_kind": getattr(line, "discount_kind", "") or "",
                "discount_value": getattr(line, "discount_value", "") or "0",
                "gross": money_str(priced[line.id]["gross"]) if line.id in priced else None,
            }
            for line in bill.lines
        ],
        "subtotal": money_str(totals["subtotal"]),
        "discount_total": money_str(totals["discount_total"]),
        "discount_kind": getattr(bill, "discount_kind", "") or "",
        "discount_value": getattr(bill, "discount_value", "") or "0",
        "gst_mode": getattr(bill, "gst_mode", "") or "inclusive",
        "tax_split": getattr(bill, "tax_split", "") or "auto",
        "tax_split_applied": applied,
        "shop_state": shop_state(bill),
        "taxable_total": money_str(totals["taxable_total"]),
        "cgst_total": money_str(totals["cgst_total"]),
        "sgst_total": money_str(totals["sgst_total"]),
        "igst_total": money_str(totals["igst_total"]),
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
                "igst": money_str(row["igst"]),
                "gross": money_str(row["gross"]),
            }
            for row in totals["breakup"]
        ],
        "missing_rates": len(missing),
        "missing_names": [line.name for line in missing],
        "ready": ready,
        "upi_uri": uri,
        "qr_svg": qr_svg(uri),
        "whatsapp_url": whatsapp_url(text) if ready else None,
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
        "customer_name": bill.customer_name or "",
        "payable": money_str(totals["payable"]),
        "payable_rupees": int(totals["payable"]),
    }


def parsed_for_json(parsed: dict) -> dict:
    items = []
    for entry in parsed.get("items") or []:
        qty = entry.get("qty")
        row = {
            "name": entry.get("name"),
            "qty": float(qty) if isinstance(qty, Decimal) else qty,
            "unit": entry.get("unit"),
            "heard": entry.get("heard"),
        }
        for key in ("rate", "amount"):
            if entry.get(key) is not None:
                row[key] = float(entry[key])
        if entry.get("amount_kind"):
            row["amount_kind"] = entry["amount_kind"]
        items.append(row)
    out = {"action": parsed.get("action"), "items": items}
    if parsed.get("remove"):
        out["remove"] = list(parsed["remove"])
    if parsed.get("customer"):
        out["customer"] = parsed["customer"]
    if parsed.get("discount"):
        out["discount"] = parsed["discount"]
    return out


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
        user_id=acting_user_id(db),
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


def normalize_discount(kind: str, value: str | None) -> tuple[str, str]:
    kind = (kind or "").strip().lower()
    if kind in {"", "none"}:
        return "", "0"
    if kind not in {"percent", "flat"}:
        raise ValueError(t("bad_discount"))
    try:
        amount = D(value if value not in (None, "") else "0")
    except Exception as exc:  # noqa: BLE001
        raise ValueError(t("bad_discount")) from exc
    if amount < 0 or (kind == "percent" and amount > 100):
        raise ValueError(t("bad_discount"))
    if kind == "flat":
        return "flat", money_str(amount)
    text = format(amount, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "percent", text or "0"


def set_adjustments(
    db: Session,
    bill: Bill,
    *,
    discount_kind: str | None = None,
    discount_value: str | None = None,
    gst_mode: str | None = None,
    tax_split: str | None = None,
    shop_state_name: str | None = None,
) -> None:
    from app.states import match_state

    if discount_kind is not None or discount_value is not None:
        kind, value = normalize_discount(
            discount_kind if discount_kind is not None else bill.discount_kind,
            discount_value if discount_value is not None else bill.discount_value,
        )
        bill.discount_kind = kind
        bill.discount_value = value
    if gst_mode is not None:
        mode = gst_mode.strip().lower()
        if mode not in {"inclusive", "exclusive"}:
            raise ValueError(t("bad_gst_mode"))
        bill.gst_mode = mode
    if tax_split is not None:
        choice = tax_split.strip().lower()
        if choice not in {"auto", "cgst_sgst", "igst"}:
            raise ValueError(t("bad_tax_split"))
        bill.tax_split = choice
    if shop_state_name is not None:
        raw = shop_state_name.strip()
        if raw:
            matched = match_state(raw)
            if matched is None:
                raise ValueError(t("bad_state"))
            raw = matched
        _set_setting(db, scoped_key("shop_state", acting_user_id(db)), raw)


def set_line_rate(
    db: Session,
    bill: Bill,
    line: BillLine,
    *,
    unit_price: str | None,
    gst_rate: str | None,
    qty: str | None,
    save_to_catalogue: bool,
    discount_kind: str | None = None,
    discount_value: str | None = None,
) -> BillLine:
    if unit_price is not None:
        line.unit_price = money_str(D(unit_price)) if str(unit_price).strip() else ""
    if gst_rate is not None:
        line.gst_rate = str(int(D(gst_rate)))
    if qty is not None:
        line.qty = qty_str(D(qty))
    if discount_kind is not None or discount_value is not None:
        kind, value = normalize_discount(
            discount_kind if discount_kind is not None else line.discount_kind,
            discount_value if discount_value is not None else line.discount_value,
        )
        line.discount_kind = kind
        line.discount_value = value
    if save_to_catalogue and line.item_id is None and line.unit_price:
        name = line.name
        item = create_catalogue_item(
            db,
            name=name,
            name_hi=line.name_hi or "",
            aliases=[name, name.lower()],
            unit=line.unit if line.unit in {"kg", "l", "packet", "piece"} else "piece",
            price=line.unit_price,
            gst_rate=line.gst_rate,
            category="other",
        )
        line.item_id = item.id
    db.commit()
    db.refresh(bill)
    return line
