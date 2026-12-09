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

from app.billing import now_iso
from app.gst import D, money_str
from app.i18n import reset_lang, set_lang, t
from app.llm import parse_utterance
from app.models import Bill, BillLine
from app.parser import parse as rule_parse
from app.textnorm import for_parse
from app.whatsapp import copy
from app.whatsapp.pdf import build_pdf, format_when
from app.whatsapp.pricing import price_lines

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


@dataclass
class Outcome:
    messages: list[Outgoing] = field(default_factory=list)
    bill_number: int | None = None


def new_conversation(phone: str, lang: str) -> dict:
    return {
        "phone": phone,
        "phase": "ready",
        "asked": 0,
        "lines": [],
        "effects": [],
        "pending": None,
        # Optional. Never asked, so a complete order does not wait on it.
        "customer_name": None,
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
        _ingest(conv, text, reset=True)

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
    conv["customer_name"] = None


def _ingest(conv: dict, text: str, *, reset: bool) -> None:
    from app.db import SessionLocal

    if reset:
        conv["lines"] = []
        conv["effects"] = []
        conv["pending"] = None
        conv["asked"] = 0
        conv["customer_name"] = None
        conv["created_at"] = now_iso()
    db = SessionLocal()
    try:
        parsed, _name = parse_utterance(text, db)
        action = parsed.get("action") or "add"
        if action == "clear":
            _reset(conv)
            return
        if action in {"query", "share", "update", "remove"} and not conv["lines"]:
            conv["effects"] = [_no_item_effect()]
            return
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
                "question": copy.with_hint(effect.get("question") or t("ask_items"), lang),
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


def _finish(conv: dict, lang: str, next_number) -> Outcome:
    priced = [line for line in conv["lines"] if line.get("unit_price")]
    unpriced = [line["name"] for line in conv["lines"] if not line.get("unit_price")]
    created = conv.get("created_at") or now_iso()
    _reset(conv)
    conv["created_at"] = created
    if not priced:
        return Outcome([Outgoing("text", copy.could_not(lang))])
    number = int(next_number())
    view = price_lines(priced)
    when = format_when(created)
    text = copy.summary_text(
        number=number,
        when=when,
        detailed=view["lines"],
        totals=view["totals"],
        unpriced=unpriced,
        lang=lang,
    )
    pdf = build_pdf(
        number=number,
        created_at=created,
        detailed=view["lines"],
        totals=view["totals"],
        unpriced=unpriced,
        lang=lang,
    )
    payable = view["totals"]["payable"]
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
            bill.lines.append(line)
        db.flush()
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
