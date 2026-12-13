"""Editable WhatsApp orders.

Every WhatsApp order is kept as a draft from its first message, finished or not.
When the bot has to ask a question, the shop can answer it on the orders screen
instead: fix quantities and rates, pick the right item, add or remove lines, then
create the bill. Finishing goes through the same bill, PDF and reply code as a
voice note that was complete on its own.

Statuses: needs_info (something is missing), pending (complete, not billed),
billing (being finished), billed. Discarded drafts are deleted.
"""

from __future__ import annotations

import copy as _copy
import logging
import uuid
from decimal import Decimal, InvalidOperation

from app.billing import now_iso
from app.gst import D, money_str
from app.whatsapp.orders import mask_phone, public_order

log = logging.getLogger("billbolo.whatsapp")

OPEN = {"needs_info", "pending"}
ALLOWED_GST = {"0", "5", "12", "18"}
ALLOWED_UNITS = {"kg", "g", "l", "ml", "packet", "piece", "dozen"}
MAX_QTY = Decimal("10000")
MAX_RATE = Decimal("1000000")
MAX_LINES = 60

_LINE_KEYS = ("item_id", "name", "name_hi", "qty", "unit", "unit_price", "gst_rate", "heard", "discount_kind", "discount_value")


class DraftError(ValueError):
    """A bad edit. The message is shown to the shop as is."""


def is_test_phone(phone: str) -> bool:
    """1-555-01xx numbers are fictional. The test hook only plays those, and nothing is sent to them."""
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return digits.startswith("1555010") and len(digits) == 11


def new_id() -> str:
    return f"wa-{uuid.uuid4().hex}"


def _clean_line(line: dict) -> dict:
    out = {key: line.get(key) for key in _LINE_KEYS if key in line}
    out["name"] = str(out.get("name") or "")
    out["name_hi"] = str(out.get("name_hi") or "")
    out["qty"] = str(out.get("qty") or "1")
    out["unit"] = str(out.get("unit") or "piece")
    out["unit_price"] = str(out.get("unit_price") or "")
    out["gst_rate"] = str(out.get("gst_rate") or "0")
    out["heard"] = str(out.get("heard") or "")
    return out


def _slim_candidate(candidate: dict) -> dict:
    return {
        "item_id": candidate.get("item_id"),
        "name": str(candidate.get("name") or ""),
        "name_hi": str(candidate.get("name_hi") or ""),
        "unit": str(candidate.get("unit") or ""),
        "price": str(candidate.get("price") or ""),
        "gst_rate": str(candidate.get("gst_rate") or "0"),
    }


def payload_from_conv(conv: dict) -> dict:
    """What the chat knows so far, in the shape the editor works on."""
    choices = []
    for effect in conv.get("effects") or []:
        if effect.get("type") != "ambiguous":
            continue
        candidates = [_slim_candidate(c) for c in (effect.get("candidates") or []) if c.get("item_id")]
        if not candidates:
            continue
        choices.append(
            {
                "heard": str(effect.get("heard") or effect.get("name") or ""),
                "qty": str(effect.get("qty") or "1"),
                "unit": str(effect.get("unit") or ""),
                "candidates": candidates[:6],
            }
        )
    return {
        "lines": [_clean_line(line) for line in conv.get("lines") or []],
        "choices": choices,
        "customer": dict(conv.get("customer") or {}),
        "discount_kind": conv.get("discount_kind") or "",
        "discount_value": str(conv.get("discount_value") or "0"),
        "gst_mode": conv.get("gst_mode") or "inclusive",
        "lang": conv.get("lang") or "en",
        "created": conv.get("created_at") or now_iso(),
    }


def blockers(payload: dict) -> list[dict]:
    """What stops this order from becoming a bill. Empty means ready."""
    out: list[dict] = []
    for index, choice in enumerate(payload.get("choices") or []):
        out.append({"kind": "choice", "index": index, "name": choice.get("heard") or ""})
    for index, line in enumerate(payload.get("lines") or []):
        if not line.get("unit_price"):
            out.append({"kind": "price", "index": index, "name": line.get("name") or ""})
    if not payload.get("lines") and not payload.get("choices"):
        out.append({"kind": "empty", "index": -1, "name": ""})
    return out


def status_for(payload: dict) -> str:
    return "needs_info" if blockers(payload) else "pending"


# ---- recording from the chat -------------------------------------------------


def note_question(deps, *, draft_id: str, phone: str, shop: str, kind: str, text: str, conv: dict, question: str) -> None:
    """The bot asked something. Keep the order as it stands so the shop can finish it."""
    for _attempt in range(4):
        existing = deps.store.get_draft(draft_id) or {}
        if existing.get("status") and existing["status"] not in OPEN:
            return
        heard = "\n".join(part for part in (existing.get("heard") or "", text.strip()) if part)
        before = existing.get("payload") or {}
        if before.get("shop_edited"):
            # The shop changed this order on the orders screen. Keep those edits and
            # fold the customer's message in, rather than replacing the order.
            payload = merge_customer_reply(before, conv.get("reply_ctx") or {}, conv)
        else:
            payload = payload_from_conv(conv)
            payload["rev"] = _rev(before)
        payload["rev"] = _rev(before) + 1
        if before.get("shop_edited"):
            question = _current_question(payload, question, conv)
        row = {
            "id": draft_id,
            "shop": shop,
            "phone": phone,
            "sender_masked": mask_phone(phone),
            "kind": existing.get("kind") or kind,
            "status": status_for(payload) if before.get("shop_edited") else "needs_info",
            "created_at": existing.get("created_at") or now_iso(),
            "payload": payload,
            "question": question,
            "heard": heard,
            "total": _payable(payload),
            "delivery": "sending",
        }
        if not existing:
            deps.store.save_draft(row)
            return
        if deps.store.update_draft(row, expect_payload=before):
            return
    log.warning("WhatsApp order kept changing while a customer message was saved")


def note_billed(deps, *, draft_id: str, phone: str, shop: str, kind: str, text: str, outcome) -> None:
    """The chat finished a bill on its own. Kept so the orders view can rebuild the PDF."""
    existing = deps.store.get_draft(draft_id) or {}
    if existing.get("status") in OPEN and (existing.get("payload") or {}).get("shop_edited"):
        note_customer_reply(deps, draft=existing, text=text, conv=None)
        return
    heard = "\n".join(part for part in (existing.get("heard") or "", (text or "").strip()) if part)
    bill = outcome.bill or {}
    payload = {**(existing.get("payload") or {}), "bill": bill}
    deps.store.save_draft(
        {
            "id": draft_id,
            "shop": shop,
            "phone": phone,
            "sender_masked": mask_phone(phone),
            "kind": existing.get("kind") or kind,
            "status": "billed",
            "created_at": existing.get("created_at") or now_iso(),
            "payload": payload,
            "question": existing.get("question") or "",
            "heard": heard,
            "bill_number": outcome.bill_number,
            "total": (outcome.order or {}).get("total") or "0.00",
            "delivery": "sending",
        }
    )


# ---- edits ---------------------------------------------------------------------


def _qty(value) -> str:
    try:
        qty = D(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        raise DraftError("Quantity must be a number") from None
    if not qty.is_finite() or qty <= 0:
        raise DraftError("Quantity must be more than zero")
    if qty > MAX_QTY:
        raise DraftError("Quantity is too large")
    qty = qty.quantize(Decimal("0.001")).normalize()
    return format(qty, "f")


def _rate(value) -> str:
    try:
        rate = D(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        raise DraftError("Rate must be a number") from None
    if not rate.is_finite() or rate <= 0:
        raise DraftError("Rate must be more than zero")
    if rate > MAX_RATE:
        raise DraftError("Rate is too large")
    return money_str(rate)


def _gst(value) -> str:
    raw = str(value).strip().rstrip("%")
    try:
        rate = str(int(D(raw)))
    except (InvalidOperation, ValueError, TypeError):
        raise DraftError("GST must be 0, 5, 12 or 18") from None
    if rate not in ALLOWED_GST:
        raise DraftError("GST must be 0, 5, 12 or 18")
    return rate


def _unit(value) -> str:
    unit = str(value or "").strip().lower()
    if unit not in ALLOWED_UNITS:
        raise DraftError("Unknown unit")
    return unit


def _line_at(payload: dict, index: int) -> dict:
    lines = payload.get("lines") or []
    if index < 0 or index >= len(lines):
        raise DraftError("That line is no longer on the order")
    return lines[index]


def _check_unit_qty(qty: str, unit: str | None) -> None:
    """The same per-unit ceiling as the bill screen (e.g. 1000 kg, 10000 pieces)."""
    from app.guardrails import max_qty
    from app.i18n import t, unit_word

    if D(qty) > max_qty(unit):
        limit = max_qty(unit)
        text = format(limit, "f")
        raise DraftError(t("qty_too_big", max=text, unit=unit_word(unit)).replace("  ", " "))


def edit_line(payload: dict, index: int, changes: dict) -> dict:
    payload = _copy.deepcopy(payload)
    line = _line_at(payload, index)
    if changes.get("qty") is not None:
        line["qty"] = _qty(changes["qty"])
    if changes.get("unit") is not None:
        line["unit"] = _unit(changes["unit"])
    if changes.get("qty") is not None or changes.get("unit") is not None:
        _check_unit_qty(str(line.get("qty") or "1"), line.get("unit"))
    if changes.get("unit_price") is not None:
        line["unit_price"] = _rate(changes["unit_price"])
    if changes.get("gst_rate") is not None:
        line["gst_rate"] = _gst(changes["gst_rate"])
    return payload


def remove_line(payload: dict, index: int) -> dict:
    payload = _copy.deepcopy(payload)
    _line_at(payload, index)
    del payload["lines"][index]
    return payload


def _item_line(item, qty: str, heard: str = "") -> dict:
    return {
        "item_id": item.id,
        "name": item.name,
        "name_hi": item.name_hi or "",
        "qty": qty,
        "unit": item.unit,
        "unit_price": money_str(D(item.price)) if item.price and D(item.price) > 0 else "",
        "gst_rate": str(int(D(item.gst_rate or "0"))),
        "heard": heard,
    }


def _put(payload: dict, line: dict) -> None:
    lines = payload.setdefault("lines", [])
    for current in lines:
        if line.get("item_id") and current.get("item_id") == line["item_id"] and current.get("unit") == line.get("unit"):
            current["qty"] = _qty(D(current.get("qty") or "0") + D(line["qty"]))
            if not current.get("unit_price") and line.get("unit_price"):
                current["unit_price"] = line["unit_price"]
            return
    if len(lines) >= MAX_LINES:
        raise DraftError("This order has too many lines")
    lines.append(line)


def add_item(payload: dict, item, qty) -> dict:
    if item is None or not getattr(item, "active", 1):
        raise DraftError("That item is not in the catalogue")
    payload = _copy.deepcopy(payload)
    clean = _qty(qty if qty is not None else "1")
    _check_unit_qty(clean, getattr(item, "unit", None))
    _put(payload, _item_line(item, clean))
    return payload


def choose(payload: dict, index: int, item) -> dict:
    from app.parser import convert_qty

    payload = _copy.deepcopy(payload)
    choices = payload.get("choices") or []
    if index < 0 or index >= len(choices):
        raise DraftError("That question is already answered")
    choice = choices[index]
    allowed = {c.get("item_id") for c in choice.get("candidates") or []}
    if item is None or item.id not in allowed:
        raise DraftError("Pick one of the suggested items")
    try:
        raw = D(choice.get("qty") or "1")
    except (InvalidOperation, ValueError):
        raw = Decimal(1)
    qty, _unit_name = convert_qty(raw, choice.get("unit") or None, item.unit)
    _put(payload, _item_line(item, _qty(qty), heard=choice.get("heard") or ""))
    del choices[index]
    return payload


def drop_choice(payload: dict, index: int) -> dict:
    payload = _copy.deepcopy(payload)
    choices = payload.get("choices") or []
    if index < 0 or index >= len(choices):
        raise DraftError("That question is already answered")
    del choices[index]
    return payload


class StaleDraft(DraftError):
    """The order changed since the screen read it."""


def _rev(payload: dict | None) -> int:
    try:
        return int((payload or {}).get("rev") or 0)
    except (TypeError, ValueError):
        return 0


def save_edit(deps, draft: dict, payload: dict, seen: dict | None = None) -> dict:
    """Save a shop edit. ``seen`` is the payload the caller read; a mismatch raises StaleDraft."""
    before = draft.get("payload") or {}
    payload = {**payload, "shop_edited": True, "rev": _rev(before) + 1}
    updated = {**draft, "payload": payload, "status": status_for(payload), "total": _payable(payload)}
    if not deps.store.update_draft(updated, expect_payload=seen if seen is not None else before):
        raise StaleDraft(STALE_MESSAGE)
    return deps.store.get_draft(draft["id"]) or updated


STALE_MESSAGE = "This order changed since you opened it. It has been refreshed; check it and try again."


# ---- finishing -------------------------------------------------------------------


def _priced(payload: dict) -> list[dict]:
    return [_clean_line(line) for line in payload.get("lines") or [] if line.get("unit_price")]


def _payable(payload: dict) -> str:
    priced = _priced(payload)
    if not priced:
        return "0.00"
    try:
        view = _view(payload, priced)
    except Exception:
        log.warning("WhatsApp draft could not be priced")
        return "0.00"
    return money_str(view["totals"]["payable"])


def _view(payload: dict, priced: list[dict]) -> dict:
    from app.whatsapp.pricing import price_lines

    return price_lines(
        priced,
        customer=payload.get("customer") or {},
        discount_kind=payload.get("discount_kind") or "",
        discount_value=str(payload.get("discount_value") or "0"),
        gst_mode=payload.get("gst_mode") or "inclusive",
    )


def finish(deps, draft: dict, *, graph=None) -> dict:
    """Make the bill: number, PDF, order row, then try the WhatsApp reply.

    The reply can fail (Meta account locked, number not set up). The bill stands
    and the failure is recorded on the order, the same as a voice note bill.
    """
    from app.whatsapp.deps import Deps
    from app.whatsapp.flow import _deliver_order
    from app.whatsapp.machine import bill_outcome

    payload = draft.get("payload") or {}
    stops = blockers(payload)
    if stops:
        first = stops[0]
        if first["kind"] == "choice":
            raise DraftError(f"Pick which item for “{first['name']}” first")
        if first["kind"] == "price":
            raise DraftError(f"Add a rate for {first['name']} first")
        raise DraftError("Add at least one item first")
    if not deps.store.claim_draft(draft["id"]):
        raise DraftError("This order was already billed")
    try:
        number = int(deps.store.next_bill_number())
        lang = payload.get("lang") or "en"
        outcome = bill_outcome(
            _priced(payload),
            unpriced=[],
            created=payload.get("created") or draft.get("created_at") or now_iso(),
            customer=dict(payload.get("customer") or {}),
            discount_kind=payload.get("discount_kind") or "",
            discount_value=str(payload.get("discount_value") or "0"),
            gst_mode=payload.get("gst_mode") or "inclusive",
            lang=lang,
            number=number,
        )
    except Exception:
        deps.store.save_draft({**draft, "status": status_for(payload)})
        raise
    deps.store.save_draft(
        {
            **draft,
            "status": "billed",
            "payload": {**payload, "bill": outcome.bill},
            "bill_number": number,
            "total": (outcome.order or {}).get("total") or "0.00",
            "delivery": "sending",
            "delivery_error": "",
        }
    )
    send_deps = Deps(store=deps.store, graph=graph or deps.graph, transcribe=deps.transcribe)
    _deliver_order(send_deps, draft.get("phone") or "", draft["id"], outcome, lang, draft.get("kind") or "voice")
    forget_chat(deps, draft)
    return deps.store.get_draft(draft["id"]) or draft


def discard(deps, draft: dict) -> None:
    if draft.get("status") not in OPEN:
        raise DraftError("Billed orders cannot be discarded")
    deps.store.delete_draft(draft["id"])
    forget_chat(deps, draft)


def forget_chat(deps, draft: dict) -> None:
    """The shop finished or dropped this order, so the chat stops asking about it."""
    from app.whatsapp.machine import _reset

    phone = draft.get("phone") or ""
    if not phone:
        return
    try:
        conv = deps.store.get_conv(phone)
        if conv and conv.get("draft_id") == draft["id"]:
            _reset(conv)
            conv.pop("draft_id", None)
            deps.store.save_conv(phone, conv)
    except Exception:
        log.warning("WhatsApp chat could not be reset after an edit")


def rebuild_pdf(draft: dict) -> tuple[bytes, str] | None:
    from app.whatsapp.machine import bill_outcome

    bill = (draft.get("payload") or {}).get("bill") or {}
    if not bill.get("number") or not bill.get("lines"):
        return None
    outcome = bill_outcome(
        bill["lines"],
        unpriced=list(bill.get("unpriced") or []),
        created=bill.get("created") or draft.get("created_at") or now_iso(),
        customer=dict(bill.get("customer") or {}),
        discount_kind=bill.get("discount_kind") or "",
        discount_value=str(bill.get("discount_value") or "0"),
        gst_mode=bill.get("gst_mode") or "inclusive",
        lang=bill.get("lang") or "en",
        number=int(bill["number"]),
    )
    for message in outcome.messages:
        if message.kind == "document" and message.pdf:
            return message.pdf, message.filename
    return None


# ---- what the web view reads ------------------------------------------------------


def public_draft(draft: dict) -> dict:
    """An open order for the editor. Masked sender; the heard text is for this tab only."""
    payload = draft.get("payload") or {}
    lines = [_clean_line(line) for line in payload.get("lines") or []]
    priced = [line for line in lines if line.get("unit_price")]
    totals = {"subtotal": "0.00", "discount": "0.00", "taxable": "0.00", "gst": "0.00", "round_off": "0.00", "payable": "0.00"}
    amounts: list[str | None] = [None] * len(lines)
    if priced:
        try:
            view = _view(payload, priced)
            raw = view["totals"]
            totals = {
                "subtotal": money_str(raw["subtotal"]),
                "discount": money_str(raw["discount_total"]),
                "taxable": money_str(raw["taxable_total"]),
                "gst": money_str(raw["cgst_total"] + raw["sgst_total"] + raw["igst_total"]),
                "round_off": money_str(raw["round_off"]),
                "payable": money_str(raw["payable"]),
            }
            priced_iter = iter(view["lines"])
            for index, line in enumerate(lines):
                if line.get("unit_price"):
                    row = next(priced_iter)
                    amounts[index] = money_str(D(row.get("gross") or 0))
        except Exception:
            log.warning("WhatsApp draft could not be priced for the view")
    return {
        "id": draft.get("id"),
        "source": "whatsapp",
        "status": draft.get("status") or "needs_info",
        "sender": draft.get("sender_masked") or "Unknown sender",
        "kind": draft.get("kind") or "voice",
        "created_at": draft.get("created_at") or "",
        "updated_at": draft.get("updated_at") or "",
        "bill_number": draft.get("bill_number"),
        "question": draft.get("question") or "",
        "heard": draft.get("heard") or "",
        "lines": [
            {
                "index": index,
                "item_id": line.get("item_id"),
                "name": line["name"],
                "name_hi": line["name_hi"],
                "qty": line["qty"],
                "unit": line["unit"],
                "unit_price": line["unit_price"],
                "gst_rate": line["gst_rate"],
                "amount": amounts[index],
            }
            for index, line in enumerate(lines)
        ],
        "choices": [
            {
                "index": index,
                "heard": choice.get("heard") or "",
                "qty": choice.get("qty") or "1",
                "unit": choice.get("unit") or "",
                "candidates": choice.get("candidates") or [],
            }
            for index, choice in enumerate(payload.get("choices") or [])
        ],
        "blockers": blockers(payload),
        "totals": totals,
        "total": totals["payable"],
        "items": [],
        "unpriced": [],
        "customer_name": ((payload.get("customer") or {}).get("name") or "").strip(),
        "discount_kind": payload.get("discount_kind") or "",
        "discount_value": str(payload.get("discount_value") or "0"),
        "rev": _rev(payload),
        "shop_edited": bool(payload.get("shop_edited")),
        "customer_reply": (
            {
                "count": int((payload.get("customer_reply") or {}).get("count") or 0),
                "text": str((payload.get("customer_reply") or {}).get("text") or ""),
                "at": str((payload.get("customer_reply") or {}).get("at") or ""),
            }
            if payload.get("customer_reply")
            else None
        ),
        "delivery": {
            "status": draft.get("delivery") or "sending",
            "error": draft.get("delivery_error") or "",
            "updated_at": draft.get("delivery_at") or "",
        },
        "has_pdf": False,
        "share_text": "",
    }


def public_billed(row: dict, draft: dict | None) -> dict:
    out = public_order(row)
    bill = ((draft or {}).get("payload") or {}).get("bill") or {}
    out["status"] = "billed"
    out["has_pdf"] = bool(bill.get("number") and bill.get("lines"))
    out["share_text"] = bill.get("summary") or ""
    out["edited"] = bool(draft and (draft.get("question") or ""))
    return out


def merged_orders(store, shop: str, limit: int) -> list[dict]:
    """Open orders first, newest first, then bills, newest first."""
    drafts = store.list_drafts(shop, max(limit, 50))
    by_id = {draft["id"]: draft for draft in drafts}
    open_ = [public_draft(draft) for draft in drafts if draft.get("status") in OPEN | {"billing"}]
    billed = [public_billed(row, by_id.get(row["id"])) for row in store.list_orders(shop, limit)]
    return open_ + billed


# ---- customer replies after the shop edited -------------------------------------


def _key(line: dict) -> str:
    if line.get("item_id"):
        return f"id:{line['item_id']}"
    return "name:" + str(line.get("name") or "").strip().casefold()


def _choice_key(choice: dict) -> str:
    return str(choice.get("heard") or "").strip().casefold()


def _same_pending(a: dict | None, b: dict | None) -> bool:
    if not a or not b:
        return False
    if (a.get("kind") or "") != (b.get("kind") or ""):
        return False
    if a.get("kind") == "which":
        return str(a.get("heard") or "").strip().casefold() == str(b.get("heard") or "").strip().casefold()
    if a.get("kind") == "price":
        return str(a.get("line_name") or "") == str(b.get("line_name") or "")
    return True


def _find_choice(payload: dict, heard: str) -> int | None:
    needle = str(heard or "").strip().casefold()
    for index, choice in enumerate(payload.get("choices") or []):
        if _choice_key(choice) == needle:
            return index
    return None


def _add_new(payload: dict, line: dict) -> None:
    """Add a line the customer asked for. An item already on the order keeps the shop's quantity."""
    for current in payload.get("lines") or []:
        if _key(current) == _key(line):
            return
    if len(payload.setdefault("lines", [])) >= MAX_LINES:
        return
    payload["lines"].append(_clean_line(line))


def merge_customer_reply(before: dict, ctx: dict, conv: dict) -> dict:
    """Fold a customer message into an order the shop edited.

    The shop's lines, quantities, rates, removals, customer and discount stay as
    the shop left them. A pending question is answered only if the shop has not
    answered it already, and items the customer newly asked for are added.
    """
    merged = _copy.deepcopy(before)
    merged.setdefault("lines", [])
    merged.setdefault("choices", [])
    after = payload_from_conv(conv)
    pre_lines = {_key(line): line for line in ctx.get("lines") or []}
    pre_choices = {_choice_key(choice) for choice in ctx.get("choices") or []}
    pending = ctx.get("pending") if ctx.get("asking") else None
    answered = bool(pending) and not _same_pending(pending, conv.get("pending"))

    if pending and answered:
        kind = pending.get("kind")
        if kind == "which":
            index = _find_choice(merged, pending.get("heard") or "")
            if index is not None:
                choice = merged["choices"][index]
                allowed = {c.get("item_id") for c in choice.get("candidates") or []}
                picked = [
                    line
                    for line in after["lines"]
                    if line.get("item_id") in allowed and _key(line) not in pre_lines
                ]
                del merged["choices"][index]
                for line in picked:
                    _add_new(merged, line)
        elif kind == "price":
            name = pending.get("line_name")
            priced = next((line for line in after["lines"] if line.get("name") == name and line.get("unit_price")), None)
            for line in merged["lines"]:
                if line.get("name") == name and not line.get("unit_price") and priced:
                    line["unit_price"] = priced["unit_price"]
                    if priced.get("gst_rate"):
                        line["gst_rate"] = priced["gst_rate"]
        elif kind in {"need_qty", "need_item", "no_item"}:
            for line in after["lines"]:
                if _key(line) not in pre_lines:
                    _add_new(merged, line)

    # The bot was waiting on a question and the reply did not answer it, but it
    # named items ("aur do maggi"). Add those; the open question stays open.
    if pending and not answered and not is_skip_text(ctx.get("text") or ""):
        extra_lines, extra_choices = _items_in(str(ctx.get("text") or ""))
        for line in extra_lines:
            _add_new(merged, line)
        for choice in extra_choices:
            if _find_choice(merged, choice.get("heard") or "") is None:
                merged["choices"].append(choice)

    # Items the customer newly asked for (a fresh list, or extra items).
    fresh_round = not ctx.get("asking")
    for line in after["lines"]:
        key = _key(line)
        if key in pre_lines and not fresh_round:
            continue
        if key in pre_lines and fresh_round:
            # Same item again in a new message: the shop's quantity stands.
            continue
        if pending and answered and pending.get("kind") == "which":
            continue
        if pending and answered and pending.get("kind") in {"need_qty", "need_item", "no_item"}:
            continue
        _add_new(merged, line)
    for choice in after["choices"]:
        key = _choice_key(choice)
        if key in pre_choices and not fresh_round:
            continue
        if _find_choice(merged, choice.get("heard") or "") is None:
            merged["choices"].append(_copy.deepcopy(choice))

    # A customer or discount the customer volunteered fills a blank only.
    customer = dict(after.get("customer") or {})
    current = dict(merged.get("customer") or {})
    for field, value in customer.items():
        if value and not current.get(field):
            current[field] = value
    merged["customer"] = current
    if (after.get("discount_kind") or "") and not (merged.get("discount_kind") or ""):
        merged["discount_kind"] = after["discount_kind"]
        merged["discount_value"] = after.get("discount_value") or "0"

    note = dict(merged.get("customer_reply") or {})
    note["count"] = int(note.get("count") or 0) + 1
    note["text"] = str(ctx.get("text") or "").strip()[:300]
    note["at"] = now_iso()
    merged["customer_reply"] = note
    merged["shop_edited"] = True
    return merged


def note_customer_reply(deps, *, draft: dict, text: str, conv: dict | None, shop: str = "") -> None:
    """Record that the customer wrote again, without touching the shop's edits."""
    for _attempt in range(4):
        current = deps.store.get_draft(draft["id"])
        if not current or current.get("status") not in OPEN:
            return
        before = current.get("payload") or {}
        if conv is not None and before.get("shop_edited"):
            payload = merge_customer_reply(before, conv.get("reply_ctx") or {"text": text}, conv)
        else:
            payload = _copy.deepcopy(before)
            note = dict(payload.get("customer_reply") or {})
            note["count"] = int(note.get("count") or 0) + 1
            note["text"] = str(text or "").strip()[:300]
            note["at"] = now_iso()
            payload["customer_reply"] = note
        payload["rev"] = _rev(before) + 1
        heard = "\n".join(part for part in (current.get("heard") or "", str(text or "").strip()) if part)
        question = current.get("question") or ""
        if before.get("shop_edited"):
            question = _current_question(payload, question, conv)
        row = {**current, "payload": payload, "heard": heard, "question": question, "status": status_for(payload), "total": _payable(payload)}
        if deps.store.update_draft(row, expect_payload=before):
            return


def set_details(payload: dict, changes: dict) -> dict:
    """Customer name and bill discount, edited on the orders screen."""
    from app.billing import normalize_discount

    payload = _copy.deepcopy(payload)
    if changes.get("customer_name") is not None:
        name = " ".join(str(changes["customer_name"]).split())
        if len(name) > 80:
            raise DraftError("Customer name is too long")
        payload["customer"] = {**(payload.get("customer") or {}), "name": name}
    if changes.get("discount_kind") is not None or changes.get("discount_value") is not None:
        kind = changes.get("discount_kind")
        if kind is None:
            kind = payload.get("discount_kind") or ""
        value = changes.get("discount_value")
        if value is None:
            value = payload.get("discount_value") or "0"
        if str(kind).strip().lower() in {"", "none"} or str(value).strip() in {"", "0"}:
            kind, value = "", "0"
        try:
            kind, value = normalize_discount(kind, str(value))
        except ValueError:
            raise DraftError("Discount must be 0 to 100 percent, or a flat amount of zero or more") from None
        payload["discount_kind"] = kind
        payload["discount_value"] = value
    return payload


def is_skip_text(text: str) -> bool:
    from app.whatsapp.machine import is_skip

    return is_skip(text or "")


def _items_in(text: str) -> tuple[list[dict], list[dict]]:
    """Catalogue lines and open choices a message names, ignoring anything unknown."""
    from app.whatsapp.machine import new_conversation, _ingest

    if not text.strip():
        return [], []
    scratch = new_conversation("", "en")
    try:
        _ingest(scratch, text, reset=False)
    except Exception:
        log.warning("WhatsApp customer reply could not be read for new items")
        return [], []
    unknown = {str(e.get("heard") or "").casefold() for e in scratch.get("effects") or [] if e.get("type") == "unknown"}
    lines = [
        _clean_line(line)
        for line in scratch.get("lines") or []
        if line.get("item_id") and str(line.get("heard") or "").casefold() not in unknown
    ]
    choices = payload_from_conv(scratch)["choices"]
    return lines, choices



def _current_question(payload: dict, question: str, conv: dict | None) -> str:
    """After a merge, drop a question the shop or the customer has already settled."""
    lang = payload.get("lang") or "en"
    pending = (conv or {}).get("pending") if (conv or {}).get("phase") == "asking" else None
    if pending and pending.get("question"):
        question = pending["question"]
    choices = payload.get("choices") or []
    unpriced = [line for line in payload.get("lines") or [] if not line.get("unit_price")]
    if not choices and not unpriced and payload.get("lines"):
        return ""
    if not choices and question and _looks_like_choice_question(question):
        if unpriced:
            from app.whatsapp import copy

            return copy.price_question(unpriced[0].get("name") or "", lang)
        return ""
    if not unpriced and question and _looks_like_price_question(question):
        return ""
    return question


def _looks_like_choice_question(question: str) -> bool:
    head = question.split(chr(10), 1)[0]
    return head.startswith(("Which one", "Kaunsa", "कौन सा"))


def _looks_like_price_question(question: str) -> bool:
    head = question.split(chr(10), 1)[0].lower()
    return "rate" in head or "रेट" in head
