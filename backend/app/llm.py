"""Optional LLM intent parser. Falls back to rules. Never asked to do money."""

from __future__ import annotations

import json
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import llm_model, llm_provider
from app.models import Item
from app.parser import LONG_INPUT_CHARS, _short_heard, canonical_unit, parse as rule_parse, split_discount, strip_command_words

log = logging.getLogger("billbolo.llm")
# The model call is plain HTTP, so it can run while the request loads the bill from the database.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bill-parse")

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {
            "type": "string",
            "enum": ["add", "update", "remove", "query", "share", "clear"],
        },
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "qty": {"type": ["number", "null"]},
                    "unit": {"type": ["string", "null"]},
                    "rate": {"type": ["number", "null"]},
                    "rate_unit": {"type": ["string", "null"]},
                    "amount": {"type": ["number", "null"]},
                    "amount_kind": {"type": ["string", "null"], "enum": ["ka", "total", None]},
                },
                "required": ["name", "qty", "unit", "rate", "rate_unit", "amount", "amount_kind"],
            },
        },
        "remove": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["action", "items", "remove"],
}


def _catalogue_hint(db: Session) -> str:
    from app.billing import acting_user_id
    from app.catalogue import shop_items

    rows = shop_items(db, acting_user_id(db), active_only=True)
    return ", ".join(item.name for item in rows)


def _endpoint(provider: str) -> tuple[str, str]:
    if provider == "groq":
        import os

        return (
            "https://api.groq.com/openai/v1/chat/completions",
            os.environ["GROQ_API_KEY"].strip(),
        )
    import os

    return (
        "https://api.openai.com/v1/chat/completions",
        os.environ["OPENAI_API_KEY"].strip(),
    )


def _coerce(data: dict, heard: str) -> dict:
    action = data.get("action")
    if action not in {"add", "update", "remove", "query", "share", "clear"}:
        raise ValueError("bad action")
    items = []
    for raw in data.get("items") or []:
        name = str(raw.get("name") or "").strip()
        # "quantity of atta", "set atta": command words are never part of a product name.
        name, was_command = strip_command_words(name)
        if was_command and action == "add":
            action = "update"
        if not name:
            continue
        qty_raw = raw.get("qty")
        qty = Decimal(str(qty_raw)) if qty_raw is not None else Decimal(1)
        unit = canonical_unit(raw.get("unit")) if raw.get("unit") else None
        entry = {"name": name, "qty": qty, "unit": unit, "heard": _short_heard(heard)}
        rate_raw, amount_raw = raw.get("rate"), raw.get("amount")
        if rate_raw is not None and Decimal(str(rate_raw)) > 0:
            entry["rate"] = Decimal(str(rate_raw))
            entry["rate_unit"] = canonical_unit(raw.get("rate_unit")) if raw.get("rate_unit") else None
        elif amount_raw is not None and Decimal(str(amount_raw)) > 0 and raw.get("amount_kind") in {"ka", "total"}:
            entry["amount"] = Decimal(str(amount_raw))
            entry["amount_kind"] = raw["amount_kind"]
        if qty_raw is None and ("rate" in entry or "amount" in entry):
            entry["qty_given"] = False  # "doodh 30 rupaye": no quantity was said
        items.append(entry)
    if action in {"query", "share", "clear"}:
        items = []
    out = {"action": action, "items": items}
    removed = [str(name).strip() for name in data.get("remove") or [] if str(name).strip()]
    if removed and action == "add" and items:
        out["remove"] = removed[:10]
    if len(heard) > LONG_INPUT_CHARS and action in {"add", "update", "remove"}:
        out["long_input"] = True
    return out


def llm_parse(text: str, db: Session, provider: str) -> dict:
    return _llm_request(text, _catalogue_hint(db), provider)


def _llm_request(text: str, catalogue_hint: str, provider: str) -> dict:
    """The model call itself. No database access, so it is safe off the request thread."""
    url, key = _endpoint(provider)
    system = (
        "You convert a kirana shopkeeper's Hindi, English, or Hinglish utterance into JSON. "
        "Do not calculate prices, GST, or totals. "
        "action is add, update, remove, query, share, or clear. "
        "update fixes a quantity already on the bill (nahi, do doodh -> doodh qty 2). "
        "Setting a quantity is update too: 'change the quantity of atta to 10', 'quantity of atta 10', 'atta ki quantity 10 karo', "
        "'set atta to 10', 'make atta 10 kilo', 'atta ko 10 karo' -> update, name atta, qty 10. "
        "Never put quantity, change, set or update in a name. "
        "remove drops an item (atta hatao). If one sentence adds and removes "
        "(2 maggi daalo, atta hatao), action is add and remove lists the names to drop; otherwise remove is []. "
        "query is the total (kitna hua). "
        "share sends the bill (bill bhejo). clear starts a new bill (naya bill). "
        "qty is a number: ek=1, do=2, teen=3, char=4, paanch=5, aadha=0.5, dedh=1.5, "
        "dhai=2.5, sawa=1.25, paune do=1.75, saade teen=3.5, paune kilo=0.75 kilo, "
        "pav kilo=0.25 kilo (qty 0.25, unit kilo), pav litre=0.25 litre. "
        "If a price is said aloud, never calculate with it, only copy it. "
        "rate is a per-unit price (doodh 30 rupaye, milk at 30, soap 40 wala, 2 kilo atta 45 rupaye kilo: rate 45, rate_unit kilo). "
        "amount is a rupee figure said without per-unit wording: amount_kind ka for '100 ka atta' or 'maggi 14 ka', "
        "amount_kind total for '2 milk for 60 rupees' or '100 rupees worth of atta'. "
        "Use rate or amount, never both. qty is null when no quantity was said. Otherwise rate and amount are null. "
        "A bare oil word (tel, oil) is the name as spoken; never pick a brand. "
        "For a dozen, qty is the number of dozens and unit is darjan. "
        "unit is kilo, gram, litre, packet, piece, darjan, or null. "
        "name is only the product words. "
        f"Catalogue: {catalogue_hint}."
    )
    payload = {
        "model": llm_model(),
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "bill_intent", "strict": True, "schema": SCHEMA},
        },
    }
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json=payload,
            timeout=20.0,
        )
        if response.status_code >= 400:
            # Groq and older gateways may only accept json_object.
            payload["response_format"] = {"type": "json_object"}
            response = httpx.post(
                url,
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
                timeout=20.0,
            )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        content = content.strip()
        if content.startswith("```"):
            content = content.strip("`")
            content = content.removeprefix("json").strip()
        return _coerce(json.loads(content), text.strip())
    except Exception as exc:  # noqa: BLE001
        log.warning("LLM parse failed (%s); using rules", type(exc).__name__)
        raise


class PendingParse:
    """A parse that may still be waiting on the model. result() never raises."""

    def __init__(
        self,
        ready: tuple[dict, str] | None = None,
        future: Future | None = None,
        fallback: dict | None = None,
        discount: dict | None = None,
        provider: str = "rules",
    ) -> None:
        self._ready = ready
        self._future = future
        self._fallback = fallback or {"action": "add", "items": []}
        self._discount = discount
        self._provider = provider

    def result(self) -> tuple[dict, str]:
        if self._ready is not None:
            return self._ready
        try:
            parsed = self._future.result(timeout=45)
            if self._discount and parsed.get("action") == "add":
                parsed["discount"] = self._discount
            return parsed, self._provider
        except Exception as exc:  # noqa: BLE001
            log.warning("LLM parse failed (%s); using rules", type(exc).__name__)
            return self._fallback, "rules"


def start_parse(text: str, db: Session) -> PendingParse:
    """Rules now; the model (when configured) in the background. Call result() for the answer."""
    # Customer and discount phrases stay on the rule parser so a model
    # is never required to fill a bill header or to do money.
    ruled = rule_parse(text)
    if ruled.get("action") in {"customer", "discount"} or ruled.get("set_qty"):
        # "set atta to 10" is a structural command the rules read exactly; the model adds nothing and may mis-name it.
        return PendingParse(ready=(ruled, "rules"))
    # "ek doodh, 10 percent discount": the discount stays on the rules; only the
    # rest goes to the model, so "10 percent discount" can never become an item.
    found = split_discount(text)
    discount = ruled.get("discount") if found is not None else None
    model_text = found[1] if found is not None and found[1] else text
    provider = llm_provider()
    if provider in {"openai", "groq"}:
        hint = _catalogue_hint(db)
        future = _POOL.submit(_llm_request, model_text, hint, provider)
        return PendingParse(future=future, fallback=ruled, discount=discount, provider=provider)
    return PendingParse(ready=(ruled, "rules"))


def parse_utterance(text: str, db: Session) -> tuple[dict, str]:
    return start_parse(text, db).result()
