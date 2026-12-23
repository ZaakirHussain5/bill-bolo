"""Questionnaire. At most two follow-up questions, then the bill is sent.

Customer name is optional and is not asked. A voice note that already has
quantities and catalogue prices finishes in one turn. A missing quantity, an
ambiguous name, or an unknown price each take one question. After two
questions, whatever is priced is billed and the rest is left off.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from app.billing import normalize_discount, now_iso
from app.customer import apply_customer, customer_dict
from app.gst import D, money_str
from app.i18n import reset_lang, set_lang, t
from app.llm import parse_utterance
from app.models import Bill, BillLine
from app.parser import parse as rule_parse
from app.textnorm import for_parse
from app.whatsapp import copy
from app.whatsapp.orders import order_items
from app.whatsapp.pdf import build_pdf, format_when
from app.whatsapp.pricing import price_lines, shop_layout

_SKIP_EXACT = {
    "skip",
    "chhodo",
    "chhod do",
    "skip karo",
    "rehne do",
    "छोड़ो",
    "छोड़ दो",
    "रहने दो",
    "स्किप",
}
_GST_SLABS = {"0", "5", "12", "18"}


@dataclass
class Outgoing:
    kind: str
    body: str = ""
    pdf: bytes = b""
    filename: str = ""
    caption: str = ""
    buttons: list = None  # type: ignore[assignment]


@dataclass
class Outcome:
    messages: list[Outgoing] = field(default_factory=list)
    bill_number: int | None = None
    # Set when a bill was priced: what the orders view shows. No transcript in here.
    order: dict | None = None
    # Everything needed to rebuild this bill's PDF later. Kept apart from order.
    bill: dict | None = None
    # The chat would have billed, but the shop is finishing this order on screen.
    held: bool = False


def new_conversation(phone: str, lang: str) -> dict:
    return {
        "phone": phone,
        "phase": "ready",
        "asked": 0,
        "lines": [],
        "effects": [],
        "pending": None,
        # Optional. Used when the shopkeeper says them. Never asked for.
        "customer": {"name": "", "phone": "", "gstin": "", "state": "", "address": ""},
        "discount_kind": "",
        "discount_value": "0",
        "gst_mode": "inclusive",
        "lang": lang,
        "created_at": now_iso(),
    }


def is_skip(text: str) -> bool:
    raw = text.strip().lower().strip(".!।")
    if raw in _SKIP_EXACT:
        return True
    folded = for_parse(text).strip()
    return folded in {"skip", "chhodo", "chhod do", "rehne do"}


def parse_rate(text: str) -> tuple[str, str] | None:
    """A price, and an optional GST slab. ``80``, ``₹80``, ``80 gst 5``."""
    roman = for_parse(text)
    numbers = re.findall(r"\d+(?:\.\d+)?", roman)
    if not numbers:
        return None
    price = D(numbers[0])
    if price <= 0 or price > Decimal("1000000"):
        return None
    gst = ""
    words = roman.split()
    if "gst" in words or len(numbers) >= 2:
        for number in numbers[1:]:
            if number in _GST_SLABS:
                gst = number
                break
    return money_str(price), gst


def step(conv: dict, text: str, lang: str, next_number) -> Outcome:
    token = set_lang(lang)
    try:
        return _step(conv, text, lang, next_number)
    finally:
        reset_lang(token)


def _step(conv: dict, text: str, lang: str, next_number) -> Outcome:
    text = (text or "").strip()
    conv["lang"] = lang
    if not text:
        return Outcome([Outgoing("text", copy.didnt_hear(lang))])

    if rule_parse(text).get("action") == "clear":
        _reset(conv)
        conv["created_at"] = now_iso()
        return Outcome([Outgoing("text", t("clear"))])

    side = _take_side(conv, text, lang)
    if side is not None:
        return side

    if conv.get("phase") == "asking" and conv.get("pending"):
        pending = conv["pending"]
        if is_skip(text):
            _drop(conv, pending)
            conv["pending"] = None
        elif _answer(conv, text, pending):
            conv["pending"] = None
        elif conv["asked"] < 2:
            conv["asked"] += 1
            return Outcome([Outgoing("text", pending["question"])])
        else:
            _drop(conv, pending)
            conv["pending"] = None
            return _finish(conv, lang, next_number)
    else:
        _ingest(conv, text, reset=not conv.get("keep_lines"))

    issue = _first_issue(conv, lang)
    if issue and conv["asked"] < 2:
        conv["asked"] += 1
        conv["phase"] = "asking"
        conv["pending"] = issue
        return Outcome([Outgoing("text", issue["question"])])
    return _finish(conv, lang, next_number)


def _reset(conv: dict) -> None:
    conv["phase"] = "ready"
    conv["asked"] = 0
    conv["lines"] = []
    conv["effects"] = []
    conv["pending"] = None
    conv["customer"] = {"name": "", "phone": "", "gstin": "", "state": "", "address": ""}
    conv["discount_kind"] = ""
    conv["discount_value"] = "0"
    conv["gst_mode"] = "inclusive"


def _blank_customer(conv: dict) -> dict:
    current = conv.get("customer")
    if not isinstance(current, dict):
        current = {"name": "", "phone": "", "gstin": "", "state": "", "address": ""}
        conv["customer"] = current
    return current


def _take_side(conv: dict, text: str, lang: str) -> Outcome | None:
    """A volunteered customer or a bill discount. Not one of the two item questions."""
    parsed = rule_parse(text)
    action = parsed.get("action")
    if action == "customer":
        error = _remember_customer(conv, parsed)
        if error:
            return Outcome([Outgoing("text", error)])
        name = _blank_customer(conv).get("name") or ""
        note = t("customer_saved")
        if name:
            note = f"{note}: {name}"
        return _after_side(conv, lang, note)
    if action == "discount":
        try:
            kind, value = normalize_discount(
                (parsed.get("discount") or {}).get("kind", ""),
                (parsed.get("discount") or {}).get("value", "0"),
            )
        except ValueError as exc:
            return Outcome([Outgoing("text", str(exc))])
        conv["discount_kind"] = kind
        conv["discount_value"] = value
        if kind == "percent":
            note = t("discount_percent", n=value)
        elif kind == "flat":
            note = t("discount_flat", n=value)
        else:
            note = t("discount_cleared")
        return _after_side(conv, lang, note)
    return None


def _remember_customer(conv: dict, parsed: dict) -> str | None:
    current = _blank_customer(conv)
    bill = Bill(
        customer_name=current.get("name") or "",
        customer_phone=current.get("phone") or "",
        customer_gstin=current.get("gstin") or "",
        customer_state=current.get("state") or "",
    )
    try:
        apply_customer(bill, parsed.get("customer") or {})
    except ValueError as exc:
        return str(exc)
    conv["customer"] = customer_dict(bill)
    return None


def _after_side(conv: dict, lang: str, note: str) -> Outcome:
    if conv.get("phase") == "asking" and conv.get("pending"):
        return Outcome([Outgoing("text", f"{note}\n{conv['pending']['question']}")])
    if not conv.get("lines") and conv.get("asked", 0) < 2:
        conv["asked"] = int(conv.get("asked") or 0) + 1
        conv["phase"] = "asking"
        conv["pending"] = {
            "kind": "no_item",
            "question": copy.with_hint(copy.ask("ask_items", lang), lang),
            "context": {"kind": "no_item"},
        }
        return Outcome([Outgoing("text", f"{note}\n{conv['pending']['question']}")])
    return Outcome([Outgoing("text", note)])


def _ingest(conv: dict, text: str, *, reset: bool) -> None:
    from app.db import SessionLocal

    if reset:
        conv["lines"] = []
        conv["effects"] = []
        conv["pending"] = None
        conv["asked"] = 0
        conv["created_at"] = now_iso()
    db = SessionLocal()
    try:
        parsed, _name = parse_utterance(text, db)
        action = parsed.get("action") or "add"
        if action == "clear":
            _reset(conv)
            conv.pop("draft", None)
            return
        if parsed.get("customer"):
            _remember_customer(conv, parsed)
            if parsed["customer"].get("address"):
                _blank_customer(conv)["address"] = str(parsed["customer"]["address"])[:160]
        if action in {"query", "share"} and not conv["lines"]:
            conv["effects"] = [_no_item_effect()]
            return
        if action in {"update", "remove"} and not conv["lines"] and parsed.get("items"):
            parsed = {**parsed, "action": "add"}
        if action in {"query", "share"}:
            conv["effects"] = [_no_item_effect()]
            return
        lines, effects = _apply(db, conv["lines"], parsed, None)
        conv["lines"] = lines
        conv["effects"] = effects
    finally:
        db.rollback()
        db.close()


def _no_item_effect() -> dict:
    return {
        "type": "clarify",
        "kind": "no_item",
        "question": t("ask_items"),
        "context": {"kind": "no_item"},
    }


def _answer(conv: dict, text: str, pending: dict) -> bool:
    kind = pending.get("kind")
    if kind == "price":
        return _answer_price(conv, text, pending)
    if kind == "which":
        return _answer_which(conv, text, pending)
    if kind == "no_item":
        _ingest(conv, text, reset=False)
        return True
    return _answer_context(conv, text, pending)


def _answer_context(conv: dict, text: str, pending: dict) -> bool:
    from app.db import SessionLocal

    before = len(conv["lines"])
    db = SessionLocal()
    try:
        parsed, _name = parse_utterance(text, db)
        if parsed.get("action") != "add" or not parsed.get("items"):
            return False
        lines, effects = _apply(db, conv["lines"], parsed, pending.get("context"))
    finally:
        db.rollback()
        db.close()
    kind = pending.get("kind")
    if kind == "need_qty" and not _has_line(lines, pending.get("context") or {}):
        return False
    if kind == "need_item" and len(lines) <= before:
        return False
    conv["lines"] = lines
    conv["effects"] = effects
    return True


def _answer_which(conv: dict, text: str, pending: dict) -> bool:
    from app.db import SessionLocal

    choice = _resolve_choice(text, pending.get("candidates") or [])
    if choice is None:
        return False
    parsed = {
        "action": "add",
        "items": [
            {
                "name": choice["name"],
                "qty": D(pending.get("qty") or "1"),
                "unit": pending.get("unit"),
                "heard": pending.get("heard") or choice["name"],
                "qty_given": True,
            }
        ],
    }
    db = SessionLocal()
    try:
        lines, effects = _apply(db, conv["lines"], parsed, None)
    finally:
        db.rollback()
        db.close()
    if not _has_line(lines, {"name": choice["name"], "item_id": choice.get("item_id")}):
        return False
    conv["lines"] = lines
    conv["effects"] = [effect for effect in effects if effect.get("type") != "ambiguous"]
    return True


def _answer_price(conv: dict, text: str, pending: dict) -> bool:
    parsed = parse_rate(text)
    if parsed is None:
        return False
    price, gst = parsed
    for line in conv["lines"]:
        if line["name"] == pending.get("line_name") and not line.get("unit_price"):
            line["unit_price"] = price
            if gst:
                line["gst_rate"] = gst
            return True
    return False


def _drop(conv: dict, pending: dict) -> None:
    kind = pending.get("kind")
    if kind == "price":
        name = pending.get("line_name")
        conv["lines"] = [line for line in conv["lines"] if not (line["name"] == name and not line.get("unit_price"))]
    elif kind == "which":
        conv["effects"] = [effect for effect in conv["effects"] if effect.get("type") != "ambiguous"]
    elif kind in {"need_qty", "need_item", "no_item"}:
        conv["effects"] = [effect for effect in conv["effects"] if effect.get("type") != "clarify"]


def _first_issue(conv: dict, lang: str) -> dict | None:
    for effect in conv.get("effects") or []:
        if effect.get("type") == "clarify":
            return {
                "kind": effect.get("kind") or "no_item",
                "question": copy.with_hint(copy.clarify_question(effect, lang), lang),
                "context": effect.get("context") or {"kind": effect.get("kind")},
            }
        if effect.get("type") == "ambiguous":
            return {
                "kind": "which",
                "question": copy.which_question(effect.get("candidates") or [], lang),
                "candidates": effect.get("candidates") or [],
                "qty": effect.get("qty") or "1",
                "unit": effect.get("unit"),
                "heard": effect.get("heard") or effect.get("name") or "",
            }
    for line in conv.get("lines") or []:
        if not line.get("unit_price"):
            return {
                "kind": "price",
                "question": copy.price_question(line["name"], lang),
                "line_name": line["name"],
            }
    return None


def _load_layout() -> dict:
    from app.db import SessionLocal
    from app.layout_settings import default_layout

    db = SessionLocal()
    if db is None:
        return default_layout()
    try:
        return shop_layout(db)
    finally:
        db.close()


def _finish(conv: dict, lang: str, next_number) -> Outcome:
    priced = [line for line in conv["lines"] if line.get("unit_price")]
    unpriced = [line["name"] for line in conv["lines"] if not line.get("unit_price")]
    if conv.get("hold_bill"):
        # Leave the order as it stands; the shop bills it from the orders screen.
        if not any(line.get("unit_price") for line in conv["lines"]):
            return Outcome([Outgoing("text", copy.could_not(lang))], held=True)
        return Outcome([], held=True)
    created = conv.get("created_at") or now_iso()
    customer = dict(_blank_customer(conv))
    discount_kind = conv.get("discount_kind") or ""
    discount_value = str(conv.get("discount_value") or "0")
    gst_mode = conv.get("gst_mode") or "inclusive"
    _reset(conv)
    conv["created_at"] = created
    if not priced:
        return Outcome([Outgoing("text", copy.could_not(lang))])
    number = int(next_number())
    return bill_outcome(
        priced,
        unpriced=unpriced,
        created=created,
        customer=customer,
        discount_kind=discount_kind,
        discount_value=discount_value,
        gst_mode=gst_mode,
        lang=lang,
        number=number,
    )


def bill_outcome(
    priced: list[dict],
    *,
    unpriced: list[str],
    created: str,
    customer: dict,
    discount_kind: str,
    discount_value: str,
    gst_mode: str,
    lang: str,
    number: int,
    layout: dict | None = None,
) -> Outcome:
    """The finished bill: summary text, PDF and the order row. Shared by the chat and the orders editor."""
    layout = layout if layout is not None else _load_layout()
    view = price_lines(
        priced,
        customer=customer,
        discount_kind=discount_kind,
        discount_value=discount_value,
        gst_mode=gst_mode,
    )
    when = format_when(created)
    business = (layout.get("businessName") or "").strip()
    text = copy.summary_text(
        number=number,
        when=when,
        detailed=view["lines"],
        totals=view["totals"],
        unpriced=unpriced,
        lang=lang,
        business_name=business,
        customer=customer,
    )
    pdf = build_pdf(
        number=number,
        created_at=created,
        detailed=view["lines"],
        totals=view["totals"],
        unpriced=unpriced,
        lang=lang,
        business_name=business,
        customer=customer,
        layout=layout,
    )
    payable = view["totals"]["payable"]
    order = {
        "bill_number": number,
        "created_at": now_iso(),
        "items": order_items(view["lines"]),
        "unpriced": list(unpriced),
        "total": money_str(payable),
        "customer_name": (customer.get("name") or "").strip(),
    }
    bill = {
        "number": number,
        "created": created,
        "lines": [dict(line) for line in priced],
        "unpriced": list(unpriced),
        "customer": dict(customer),
        "discount_kind": discount_kind,
        "discount_value": discount_value,
        "gst_mode": gst_mode,
        "lang": lang,
        "summary": text,
    }
    return Outcome(
        [
            Outgoing("text", text),
            Outgoing(
                "document",
                pdf=pdf,
                filename=f"Bill-{number}.pdf",
                caption=copy.caption(number, payable, lang),
            ),
        ],
        bill_number=number,
        order=order,
        bill=bill,
    )


def _apply(db, lines: list[dict], parsed: dict, context: dict | None) -> tuple[list[dict], list[dict]]:
    from app.billing import apply_parsed

    try:
        bill = Bill(created_at=now_iso(), status="open")
        db.add(bill)
        db.flush()
        for index, row in enumerate(lines, start=1):
            line = BillLine(
                bill_id=bill.id,
                item_id=row.get("item_id"),
                name=row["name"],
                name_hi=row.get("name_hi") or "",
                qty=str(row["qty"]),
                unit=row.get("unit") or "piece",
                unit_price=row.get("unit_price") or "",
                gst_rate=str(row.get("gst_rate") or "0"),
                heard=row.get("heard") or "",
                position=index,
            )
            db.add(line)
        db.flush()
        db.refresh(bill)
        result = apply_parsed(db, bill, parsed, context)
        snap = [_line_dict(line) for line in result["bill"].lines]
        effects = result["effects"]
        return snap, effects
    finally:
        # The shop catalogue stays committed. This bill existed only to reuse apply_parsed.
        db.rollback()


def _line_dict(line: BillLine) -> dict:
    return {
        "item_id": line.item_id,
        "name": line.name,
        "name_hi": line.name_hi or "",
        "qty": line.qty,
        "unit": line.unit,
        "unit_price": line.unit_price or "",
        "gst_rate": line.gst_rate or "0",
        "heard": line.heard or "",
    }


def _has_line(lines: list[dict], context: dict) -> bool:
    item_id = context.get("item_id")
    name = (context.get("name") or "").strip().casefold()
    for line in lines:
        if item_id and line.get("item_id") == item_id:
            return True
        if name and line["name"].strip().casefold() == name:
            return True
        heard = (line.get("heard") or "").casefold()
        if name and name in heard:
            return True
    return False


def _resolve_choice(text: str, candidates: list[dict]) -> dict | None:
    raw = text.strip()
    numbered = re.fullmatch(r"\s*(\d+)\s*", raw)
    if numbered:
        index = int(numbered.group(1)) - 1
        if 0 <= index < len(candidates):
            return candidates[index]
    needle = for_parse(raw)
    if not needle:
        return None
    hits = []
    for candidate in candidates:
        hay = for_parse(candidate["name"])
        if needle == hay or needle in hay or hay in needle:
            hits.append(candidate)
    if len(hits) == 1:
        return hits[0]
    return None
