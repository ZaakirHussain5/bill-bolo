"""Optional LLM intent parser. Falls back to rules. Never asked to do money."""

from __future__ import annotations

import json
import logging
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import llm_model, llm_provider
from app.models import Item
from app.parser import canonical_unit, parse as rule_parse

log = logging.getLogger("billbolo.llm")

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
                },
                "required": ["name", "qty", "unit"],
            },
        },
    },
    "required": ["action", "items"],
}


def _catalogue_hint(db: Session) -> str:
    rows = db.scalars(select(Item).where(Item.active == 1).order_by(Item.name)).all()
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
        if not name:
            continue
        qty_raw = raw.get("qty")
        qty = Decimal(str(qty_raw)) if qty_raw is not None else Decimal(1)
        unit = canonical_unit(raw.get("unit")) if raw.get("unit") else None
        items.append({"name": name, "qty": qty, "unit": unit, "heard": heard})
    if action in {"query", "share", "clear"}:
        items = []
    return {"action": action, "items": items}


def llm_parse(text: str, db: Session, provider: str) -> dict:
    url, key = _endpoint(provider)
    system = (
        "You convert a kirana shopkeeper's Hindi, English, or Hinglish utterance into JSON. "
        "Do not calculate prices, GST, or totals. "
        "action is add, update, remove, query, share, or clear. "
        "update fixes a quantity already on the bill (nahi, do doodh -> doodh qty 2). "
        "remove drops an item (atta hatao). query is the total (kitna hua). "
        "share sends the bill (bill bhejo). clear starts a new bill (naya bill). "
        "qty is a number: ek=1, do=2, teen=3, char=4, paanch=5, aadha=0.5, dedh=1.5, "
        "dhai=2.5, sawa=1.25, paune do=1.75, saade teen=3.5. "
        "For a dozen, qty is the number of dozens and unit is darjan. "
        "unit is kilo, gram, litre, packet, piece, darjan, or null. "
        "name is only the product words. "
        f"Catalogue: {_catalogue_hint(db)}."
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


def parse_utterance(text: str, db: Session) -> tuple[dict, str]:
    # Customer (and later discount) phrases stay on the rule parser so a model
    # is never required to fill a bill header or to do money.
    ruled = rule_parse(text)
    if ruled.get("action") in {"customer", "discount"}:
        return ruled, "rules"
    provider = llm_provider()
    if provider in {"openai", "groq"}:
        try:
            return llm_parse(text, db, provider), provider
        except Exception:
            log.warning("falling back to rule parser")
    return rule_parse(text), "rules"
