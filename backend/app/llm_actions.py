"""LLM-first voice parser: one model call per utterance returns an ordered list of bill actions.

The model only reads; it never touches money. Every action is validated against the bill, the catalogue
and the words actually said, then applied through the same billing functions the rules parser uses
(apply_parsed), so quantity caps and confirmations, discount confirmation, rate sanity and the long-input
summary all stay in force. Any timeout, HTTP error or invalid JSON falls back to the rules parser.

Env (names only): LLM_PROVIDER=openai (or groq), OPENAI_API_KEY, LLM_MODEL (default gpt-4.1-mini),
LLM_TIMEOUT_S (default 2.5), LLM_ACTIONS=0 turns this path off and keeps the older item-only model path.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from decimal import Decimal, InvalidOperation

import httpx
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import env, llm_model, llm_provider
from app.gst import D
from app.i18n import t
from app.matcher import alias_list, find_bill_line, match_item
from app.models import Bill, Item
from app.parser import LONG_INPUT_CHARS, NUMBER_WORDS, _short_heard, canonical_unit, convert_qty
from app.textnorm import for_parse, normalize

log = logging.getLogger("billbolo.llm_actions")

ACTION_TYPES = [
    "add", "set_qty", "change_qty_by", "remove", "swap", "set_rate", "set_discount", "set_gst",
    "set_customer", "query", "share", "clear_bill", "clarify", "unknown_item",
]
UNITS = ["kg", "g", "l", "ml", "packet", "piece", "dozen"]
CATALOGUE_LIMIT = 40


def _nullable(kind: str, enum: list | None = None) -> dict:
    out: dict = {"type": [kind, "null"]}
    if enum is not None:
        out["enum"] = [*enum, None]
    return out


ACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "type": {"type": "string", "enum": ACTION_TYPES},
        "line_id": _nullable("integer"),
        "item_id": _nullable("integer"),
        "name": _nullable("string"),
        "to_item_id": _nullable("integer"),
        "to_name": _nullable("string"),
        "qty": _nullable("number"),
        "unit": _nullable("string", UNITS),
        "delta": _nullable("number"),
        "rate": _nullable("number"),
        "rate_unit": _nullable("string", UNITS),
        "amount": _nullable("number"),
        "amount_kind": _nullable("string", ["ka", "total"]),
        "discount_kind": _nullable("string", ["percent", "flat", "none"]),
        "discount_value": _nullable("number"),
        "gst_mode": _nullable("string", ["inclusive", "exclusive"]),
        "tax_split": _nullable("string", ["auto", "cgst_sgst", "igst"]),
        "customer_name": _nullable("string"),
        "customer_phone": _nullable("string"),
        "customer_gstin": _nullable("string"),
        "customer_state": _nullable("string"),
        "question": _nullable("string"),
        "options": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "type", "line_id", "item_id", "name", "to_item_id", "to_name", "qty", "unit", "delta", "rate", "rate_unit",
        "amount", "amount_kind", "discount_kind", "discount_value", "gst_mode", "tax_split", "customer_name",
        "customer_phone", "customer_gstin", "customer_state", "question", "options",
    ],
}
# What the model fills in: one small object per action type (fewer output tokens, so a faster reply).
_VARIANT_FIELDS = {
    "add": ["item_id", "qty", "unit", "rate", "rate_unit", "amount", "amount_kind"],
    "unknown_item": ["name", "qty", "unit", "rate", "rate_unit"],
    "set_qty": ["line_id", "item_id", "qty", "unit"],
    "change_qty_by": ["line_id", "item_id", "delta", "unit"],
    "remove": ["line_id", "item_id", "name"],
    "swap": ["line_id", "to_item_id", "to_name", "qty", "unit"],
    "set_rate": ["line_id", "item_id", "rate", "rate_unit"],
    "set_discount": ["discount_kind", "discount_value"],
    "set_gst": ["gst_mode", "tax_split"],
    "set_customer": ["customer_name", "customer_phone", "customer_gstin", "customer_state"],
    "query": [],
    "share": [],
    "clear_bill": [],
    "clarify": ["question", "options"],
}


def _variant(kind: str, fields: list[str]) -> dict:
    props = {"type": {"type": "string", "enum": [kind]}}
    props.update({name: ACTION_SCHEMA["properties"][name] for name in fields})
    return {"type": "object", "additionalProperties": False, "properties": props, "required": ["type", *fields]}


SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "actions": {"type": "array", "items": {"anyOf": [_variant(kind, fields) for kind, fields in _VARIANT_FIELDS.items()]}}
    },
    "required": ["actions"],
}

SYSTEM_PROMPT = """You are the voice parser of Bill Bolo, a billing app for Indian kirana shops.
A shopkeeper speaks English, Hinglish (Hindi in Latin letters) or Hindi (Devanagari). You turn ONE utterance
into an ordered JSON list of actions on the open bill. You never calculate prices, GST or totals.

You get the catalogue (item_id, name, unit, price, aliases) in a system message, then JSON with: utterance,
language, bill (open lines: line_id, name, qty, unit, rate), and previous_question when the shopkeeper is
answering one.

Action fields (each action type has only its own fields; use null for a field that was not said):
- add: a catalogue item. item_id from the catalogue, qty, unit. Adding an item already on the bill adds to it.
- set_qty: set a bill line to an absolute quantity. line_id (preferred) or item_id, qty, unit if said.
  qty 0 means remove.
- change_qty_by: relative change of a bill line. line_id, delta (+2 or -1), unit if said.
- remove: remove a bill line. line_id if the line is on the bill; if the item is added earlier in the SAME utterance ("2 parle g, 1 packet rice, no I don't want parle g"), there is no line_id yet, so give item_id and name instead and line_id null.
- swap: replace one bill line with another item. line_id (the old one), to_item_id (or to_name if not in the
  catalogue), qty only if a new quantity was said.
- set_rate: the price said aloud for an item ON THE BILL, without a quantity change. line_id or item_id, rate, rate_unit.
- set_discount: bill discount. discount_kind percent | flat | none, discount_value.
- set_gst: gst_mode inclusive | exclusive, and/or tax_split auto | cgst_sgst | igst.
- set_customer: customer_name, customer_phone, customer_gstin, customer_state (only the ones said).
- query: the total ("kitna hua"). share: send/print the bill ("bill bhejo"). clear_bill: start a new bill ("naya bill").
- clarify: the request is genuinely ambiguous. question (short, in the shopkeeper's language) and options
  (catalogue item names to pick from, or short answers).
- unknown_item: a product that is NOT in the catalogue but was clearly said with a quantity, unit or price.
  name exactly as said (product words only), qty, unit, rate if said.

Rules:
1. NEVER invent items, ids or rates. item_id and to_item_id must come from the catalogue list. line_id must come
   from the bill. A rate or amount must be a number the shopkeeper actually said. Never put a catalogue price in rate.
2. Product names are only product words. Never put words like quantity, change, set, update, make, increase,
   add, remove, kar do, karo, ki quantity, matra in a name.
3. Absolute vs relative: "change/set/make/update the quantity of X to N", "quantity of X N", "X ki quantity N
   karo", "X N kar do", "X ko N karo", "set X to N", "make X 10 kilo", "X ko N kilo kar do", Hindi "X की मात्रा N
   कर दो", "X को N करो" are set_qty. "N aur", "N aur daalo", "2 aur badhao", "increase X by 2", "add 2 more X",
   "ek aur X" are change_qty_by +N (or add when X is not on the bill). "X 1 kam karo", "reduce X by 1", "ek kam
   karo" are change_qty_by -N. "increase/reduce X to N" is set_qty.
4. Plain sales add: "do kilo atta", "2 maggi", "ek doodh aur ek parle g". Several items give several actions in order.
5. Corrections: "nahi, do milk" / "no, make it two" / "sorry 3 nahi 2" set the quantity of the line just
   mentioned or the LAST bill line. "atta nahi besan" / "change atta to besan" / "atta ki jagah besan" is swap.
   "X hatao / remove X / X nikaal do / X cancel" is remove. A retraction is also remove: "no I don't want X",
   "don't want X", "not X", "no X", "X nahi chahiye", "X mat do", "X cancel karo", "nahi X", and the
   Devanagari forms. When the retracted item was added earlier in the same utterance, still output remove for it. "2 maggi daalo, atta hatao" is add then remove.
   A pronoun ("it", "isko", "ise", "that") means the last bill line, which is the LAST element of the bill list.
6. Mixed sentences: "set atta to 10 and add 2 maggi" -> set_qty atta 10, then add maggi 2 (an add, even if maggi
   is on the bill).
7. Units: kg (kilo, kg, किलो), g (gram, ग्राम), l (litre, लीटर), ml, packet (packet, pack, पैकेट), piece (piece,
   pc, नग), dozen (darjan, dozen, दर्जन). Leave unit null when none was said; the line keeps its own unit.
8. Numbers: ek/एक 1, do/दो 2, teen/तीन 3, char/चार 4, paanch/पांच 5, chhe 6, saat 7, aath 8, nau 9, das/दस 10,
   gyarah 11, barah 12, pandrah 15, bees 20, pachaas 50, sau 100. Fractions: pav/paav kilo 0.25, aadha/half 0.5,
   paune 0.75 (paune do 1.75), sawa 1.25 (sawa do 2.25), dedh/डेढ़ 1.5, dhai/ढाई 2.5, saade teen 3.5.
   "pav" is a quarter only before kilo or litre.
9. Prices said aloud: "doodh 30 rupaye", "milk at 30", "soap 40 wala" -> rate 30/40 per unit (with set_rate if
   the item is on the bill and no quantity was said, else add with rate). "2 kilo atta 45 rupaye kilo" -> rate 45
   rate_unit kg. "100 ka atta" / "maggi 14 ka" -> amount 100/14, amount_kind ka. "2 milk for 60 rupees" /
   "100 rupees worth of atta" -> amount, amount_kind total. Use rate or amount, never both. With amount_kind ka
   leave qty null unless a separate count was said.
10. A bare category word ("tel", "oil", "soap" when several soaps exist) -> clarify with the matching catalogue
   names as options. Do not pick one yourself.
11. Discounts: "10 percent discount" -> set_discount percent 10. "50 rupaye chhoot" -> flat 50. "discount hatao"
   -> none 0. Customer: "customer ka naam Ramesh", "grahak ka number 98...", "customer Maharashtra se hai".
12. Chatter, greetings and off-topic speech produce no action ([]). Long rants: only the items that were clearly
   bought.
13. Answering previous_question: a bare number ("3", "teen") answers "how many" for the item asked about; a bare
   item name answers "which item".
14. Prefer the bill line over a new add whenever the utterance refers to something already on the bill with a
   correction or set word.

Examples (bill and catalogue shortened; ids are illustrative):
bill [{line_id 7, Aashirvaad Atta, 2 kg}]
"change the quantity of Ashirwad Atta to 10" -> [{type set_qty, line_id 7, qty 10}]
"atta ki quantity 10 karo" / "आटे की मात्रा 10 कर दो" / "set atta to 10" -> [{set_qty, line_id 7, qty 10}]
"make atta 10 kilo" -> [{set_qty, line_id 7, qty 10, unit kg}]
"increase atta by 2" / "2 kilo aur atta" / "atta 2 aur badhao" -> [{change_qty_by, line_id 7, delta 2}]
"atta ek kilo kam karo" -> [{change_qty_by, line_id 7, delta -1, unit kg}]
"change atta to besan" / "atta nahi besan" -> [{swap, line_id 7, to_item_id <Besan>}]
"atta hatao, 2 maggi daalo" -> [{remove, line_id 7}, {add, item_id <Maggi>, qty 2}]
"set atta to 5 and add 2 maggi" -> [{set_qty, line_id 7, qty 5}, {add, item_id <Maggi>, qty 2}]
"nahi, teen" -> [{set_qty, line_id 7, qty 3}]
"atta 45 rupaye kilo" -> [{set_rate, line_id 7, rate 45, rate_unit kg}]
"do kilo chini aur ek parle g" -> [{add, <Sugar>, qty 2, unit kg}, {add, <Parle-G>, qty 1}]
"dedh kilo chawal" -> [{add, <Rice>, qty 1.5, unit kg}]
"pav kilo chai patti" -> [{add, <Tea>, qty 0.25, unit kg}]
"50 ka aloo" -> [{add, <Potato>, qty null, amount 50, amount_kind ka}]
"ek kilo quinoa 300 rupaye" (quinoa not in catalogue) -> [{unknown_item, name quinoa, qty 1, unit kg, rate 300}]
"tel do" -> [{clarify, question "Kaunsa tel?", options [<every oil in the catalogue>]}]
"kitna hua" -> [{query}]    "bill bhejo" -> [{share}]    "naya bill" -> [{clear_bill}]
"10 percent discount" -> [{set_discount, percent, 10}]    "GST alag se lagao" -> [{set_gst, gst_mode exclusive}]
"hello bhaiya kaise ho" -> []
Return only {"actions": [...]}."""


class ActionParseError(Exception):
    pass


def timeout_s() -> float:
    try:
        return max(0.5, float(env("LLM_TIMEOUT_S") or "2.5"))
    except ValueError:
        return 2.5


def actions_enabled() -> bool:
    return llm_provider() in {"openai", "groq"} and env("LLM_ACTIONS", "1") != "0"


# ---- context ------------------------------------------------------------------------------------


def _money(value) -> float | None:
    try:
        return float(D(value)) if value not in (None, "") else None
    except Exception:  # noqa: BLE001
        return None


def bill_context(bill: Bill) -> list[dict]:
    return [
        {"line_id": line.id, "name": line.name, "qty": _money(line.qty), "unit": line.unit, "rate": _money(line.unit_price)}
        for line in bill.lines
    ]


def catalogue_context(text: str, catalogue: list[Item], bill: Bill, limit: int = CATALOGUE_LIMIT) -> list[Item]:
    """The whole catalogue when it is small; otherwise the best fuzzy candidates plus the items on the bill."""
    if len(catalogue) <= limit:
        return list(catalogue)
    said = normalize(text)
    scored = []
    for item in catalogue:
        best = 0.0
        for alias in alias_list(item):
            na = normalize(alias)
            if na:
                best = max(best, float(fuzz.partial_ratio(na, said)))
        scored.append((best, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].name))
    on_bill = {line.item_id for line in bill.lines if line.item_id}
    chosen = [item for item in catalogue if item.id in on_bill]
    for _score, item in scored:
        if len(chosen) >= limit:
            break
        if item not in chosen:
            chosen.append(item)
    return chosen


def _item_row(item: Item) -> dict:
    aliases = [alias for alias in alias_list(item) if alias != item.name][:4]
    return {"item_id": item.id, "name": item.name, "unit": item.unit, "price": _money(item.price), "aliases": aliases}


def build_request(text: str, lang: str, bill: Bill, items: list[Item], previous_question: str | None = None) -> dict:
    payload = {
        "utterance": text,
        "language": lang,
        "bill": bill_context(bill),
        "catalogue": [_item_row(item) for item in items],
    }
    if previous_question:
        payload["previous_question"] = previous_question
    return payload


# ---- the model call -----------------------------------------------------------------------------


def _endpoint(provider: str) -> tuple[str, str]:
    if provider == "groq":
        return "https://api.groq.com/openai/v1/chat/completions", os.environ["GROQ_API_KEY"].strip()
    return "https://api.openai.com/v1/chat/completions", os.environ["OPENAI_API_KEY"].strip()


def call_model(payload: dict, provider: str | None = None, model: str | None = None, timeout: float | None = None) -> list[dict]:
    """One chat completion. Raises ActionParseError on any failure (the caller falls back to rules)."""
    provider = provider or llm_provider()
    url, key = _endpoint(provider)
    body = {
        "model": model or llm_model(),
        "temperature": 0,
        "max_tokens": 600,
        # The prompt and the catalogue come first and rarely change, so the provider can cache that prefix.
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "system", "content": "catalogue: " + json.dumps(payload.get("catalogue", []), ensure_ascii=False)},
            {"role": "user", "content": json.dumps({k: v for k, v in payload.items() if k != "catalogue"}, ensure_ascii=False)},
        ],
        "response_format": (
            {"type": "json_schema", "json_schema": {"name": "bill_actions", "strict": True, "schema": SCHEMA}}
            if provider == "openai"
            else {"type": "json_object"}
        ),
    }
    try:
        response = httpx.post(url, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=timeout or timeout_s())
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.strip("`").removeprefix("json").strip()
        data = json.loads(content)
    except Exception as exc:  # noqa: BLE001
        raise ActionParseError(type(exc).__name__) from exc
    actions = data.get("actions") if isinstance(data, dict) else None
    if not isinstance(actions, list):
        raise ActionParseError("no actions list")
    return actions


# ---- validation ---------------------------------------------------------------------------------

_FIELDS = ACTION_SCHEMA["properties"]


def _num(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return out if out.is_finite() else None


def spoken_numbers(text: str) -> set[Decimal]:
    """Every number the shopkeeper said, in digits or words, for checking rates and discounts."""
    roman = for_parse(text)
    found: set[Decimal] = set()
    for token in re.findall(r"\d+(?:\.\d+)?", roman):
        found.add(Decimal(token))
    words = roman.split()
    for i, word in enumerate(words):
        value = NUMBER_WORDS.get(word)
        if value is None:
            continue
        found.add(value)
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if nxt in {"sau", "hundred"}:
            found.add(value * 100)
        if nxt in {"hazaar", "hazar", "thousand"}:
            found.add(value * 1000)
    for digits in re.findall(r"\d+", text):  # Devanagari digits are romanised by for_parse; keep raw ones too
        found.add(Decimal(digits))
    return found


def _said(name: str, text: str) -> bool:
    """An unknown item's name must be words that were actually said."""
    nn, nt = normalize(name), normalize(text)
    if not nn:
        return False
    return all(word in nt.split() for word in nn.split()) or fuzz.partial_ratio(nn, nt) >= 85


def validate_actions(raw_actions: list, text: str, bill: Bill, catalogue_ids: set[int]) -> tuple[list[dict], list[str]]:
    """Schema and bill checks. Returns (valid actions, reasons for anything dropped or changed)."""
    line_ids = {line.id for line in bill.lines}
    numbers = spoken_numbers(text)
    valid: list[dict] = []
    notes: list[str] = []
    for raw in raw_actions[:20]:
        if not isinstance(raw, dict) or raw.get("type") not in ACTION_TYPES:
            notes.append("bad type")
            continue
        act = {key: raw.get(key) for key in _FIELDS}
        act["options"] = [str(opt)[:80] for opt in (raw.get("options") or []) if isinstance(opt, (str, int, float))][:8]
        for key in ("qty", "delta", "rate", "amount", "discount_value"):
            act[key] = _num(act[key])
        for key in ("unit", "rate_unit"):
            act[key] = canonical_unit(act[key]) if act[key] else None
            if act[key] not in UNITS:
                act[key] = None
        for key in ("line_id", "item_id", "to_item_id"):
            value = act[key]
            act[key] = value if isinstance(value, int) and not isinstance(value, bool) else None
        bad_line = act["line_id"] is not None and act["line_id"] not in line_ids
        if bad_line:
            notes.append(f"unknown line {act['line_id']}")
            act["line_id"] = None
        for key in ("item_id", "to_item_id"):
            if act[key] is not None and act[key] not in catalogue_ids:
                notes.append(f"unknown item {act[key]}")
                act[key] = None
        for key in ("name", "to_name", "question", "customer_name", "customer_phone", "customer_gstin", "customer_state"):
            if act[key] is not None:
                act[key] = str(act[key]).strip()[:160] or None
        if act["name"]:
            from app.parser import strip_command_words

            act["name"] = strip_command_words(act["name"])[0] or None
        # Never a rate or amount that was not said aloud.
        for key in ("rate", "amount"):
            if act[key] is not None and (act[key] <= 0 or act[key] not in numbers):
                notes.append(f"{key} not said")
                act[key] = None
        if act["rate"] is not None:
            act["amount"] = None
        if act["amount"] is not None and act["amount_kind"] not in {"ka", "total"}:
            act["amount"] = None
        if act["amount"] is not None and act["amount_kind"] == "ka" and act["qty"] == 1:
            act["qty"] = None  # "50 ka aloo": the rupees decide the quantity
        if act["amount"] is not None and act["amount_kind"] == "ka" and act["qty"] is None:
            act["unit"] = None
        kind = act["type"]
        if bad_line and act["item_id"] is None and not act["name"]:
            continue  # a line that does not exist: never guess another one
        if kind == "unknown_item" and not (act["name"] and _said(act["name"], text)):
            notes.append("unknown item not said")
            continue
        if kind == "set_discount":
            if act["discount_kind"] not in {"percent", "flat", "none"}:
                continue
            if act["discount_kind"] != "none" and (act["discount_value"] is None or act["discount_value"] not in numbers):
                notes.append("discount not said")
                continue
        if kind == "set_rate" and act["rate"] is None:
            continue
        if kind == "change_qty_by" and (act["delta"] is None or act["delta"] == 0):
            continue
        if kind == "set_qty" and act["qty"] is None:
            continue
        if kind == "set_gst" and not (act["gst_mode"] or act["tax_split"]):
            continue
        if kind == "clarify" and not act["question"]:
            continue
        valid.append(act)
    return valid, notes


# ---- executor -----------------------------------------------------------------------------------


def _line(bill: Bill, act: dict, by_id: dict, key_line: str = "line_id", key_item: str = "item_id", key_name: str = "name"):
    if act.get(key_line) is not None:
        return next((line for line in bill.lines if line.id == act[key_line]), None)
    if act.get(key_item) is not None:
        found = [line for line in bill.lines if line.item_id == act[key_item]]
        if found:
            return found[-1]
    if act.get(key_name):
        return find_bill_line(act[key_name], list(bill.lines), by_id)
    return None


def _item(act: dict, by_id: dict, catalogue: list[Item], key_item: str = "item_id", key_name: str = "name") -> Item | None:
    if act.get(key_item) is not None and act[key_item] in by_id:
        return by_id[act[key_item]]
    if act.get(key_name):
        found = match_item(act[key_name], catalogue)
        if found.status == "match":
            return found.item
    return None


def _entry(name: str, heard: str, qty: Decimal | None, unit: str | None, act: dict | None = None, item_id: int | None = None) -> dict:
    entry: dict = {"name": name, "qty": qty if qty is not None else Decimal(1), "unit": unit, "heard": heard, "qty_given": qty is not None}
    if item_id is not None:
        entry["item_id"] = item_id
    if act is not None:
        if act.get("rate") is not None:
            entry["rate"] = act["rate"]
            entry["rate_unit"] = act.get("rate_unit")
        elif act.get("amount") is not None:
            entry["amount"] = act["amount"]
            entry["amount_kind"] = act["amount_kind"]
    return entry


def plan(acts: list[dict], bill: Bill, catalogue: list[Item], by_id: dict, text: str) -> list[dict]:
    """Turn validated actions into the parsed dicts apply_parsed understands, in order."""
    heard = _short_heard(text)
    steps: list[dict] = []
    for act in acts:
        kind = act["type"]
        if kind in {"add", "unknown_item"}:
            item = _item(act, by_id, catalogue) if kind == "add" else None
            if kind == "add" and item is None and act.get("item_id") is None and act.get("name") and not _said(act["name"], text):
                continue
            name = item.name if item is not None else (act.get("name") or "")
            if not name:
                continue
            steps.append({"action": "add", "items": [_entry(name, heard, act["qty"], act["unit"], act, item.id if item else None)]})
        elif kind in {"set_qty", "change_qty_by"}:
            line = _line(bill, act, by_id)
            if line is None and act.get("line_id") is None and not act.get("item_id") and not act.get("name") and bill.lines:
                line = bill.lines[-1]
            if kind == "change_qty_by":
                delta = act["delta"]
                if line is None:
                    item = _item(act, by_id, catalogue)
                    if item is not None and delta > 0:
                        steps.append({"action": "add", "items": [_entry(item.name, heard, delta, act["unit"], None, item.id)]})
                    else:
                        steps.append({"_effect": {"type": "not_found", "name": act.get("name") or "", "heard": heard}})
                    continue
                change, _ = convert_qty(delta, act["unit"], line.unit)
                new_qty = D(line.qty) + change
                if new_qty <= 0:
                    steps.append({"action": "remove", "items": [{"name": line.name, "qty": Decimal(1), "unit": None, "heard": heard, "_line_id": line.id}]})
                    continue
                steps.append({"action": "update", "items": [{"name": line.name, "qty": new_qty, "unit": line.unit, "heard": heard, "qty_given": True, "_line_id": line.id}]})
                continue
            qty = act["qty"]
            if line is None:
                item = _item(act, by_id, catalogue)
                name = item.name if item is not None else (act.get("name") or "")
                if not name or qty == 0:
                    steps.append({"_effect": {"type": "not_found", "name": name, "heard": heard}})
                    continue
                steps.append({"action": "add", "items": [_entry(name, heard, qty, act["unit"], act, item.id if item else None)]})
                continue
            if qty == 0:
                steps.append({"action": "remove", "items": [{"name": line.name, "qty": Decimal(1), "unit": None, "heard": heard, "_line_id": line.id}]})
                continue
            entry = _entry(line.name, heard, qty, act["unit"], act)
            entry["_line_id"] = line.id
            steps.append({"action": "update", "items": [entry]})
        elif kind == "remove":
            line = _line(bill, act, by_id)
            if line is None:
                # The line may be added earlier in this same utterance: look it up when the step runs.
                item = _item(act, by_id, catalogue)
                name = item.name if item is not None else (act.get("name") or "")
                if name and any(step.get("action") in {"add", "update"} for step in steps):
                    steps.append({"action": "remove", "items": [{"name": name, "qty": Decimal(1), "unit": None, "heard": heard}],
                                  "_later": True, "_item_id": item.id if item is not None else None})
                    continue
                steps.append({"_effect": {"type": "not_found", "name": name, "heard": heard}})
                continue
            steps.append({"action": "remove", "items": [{"name": line.name, "qty": Decimal(1), "unit": None, "heard": heard, "_line_id": line.id}]})
        elif kind == "swap":
            old = _line(bill, act, by_id)
            new_item = _item(act, by_id, catalogue, "to_item_id", "to_name")
            new_name = new_item.name if new_item is not None else (act.get("to_name") or "")
            if not new_name or (new_item is None and not _said(new_name, text)):
                steps.append({"_effect": _clarify_effect(t("ask_items"), [])})
                continue
            qty, unit = act["qty"], act["unit"]
            if qty is None and old is not None and (new_item is None or canonical_unit(new_item.unit) == canonical_unit(old.unit)):
                qty, unit = D(old.qty), old.unit
            if old is not None:
                steps.append({"action": "remove", "items": [{"name": old.name, "qty": Decimal(1), "unit": None, "heard": heard, "_line_id": old.id}]})
            steps.append({"action": "add", "items": [_entry(new_name, heard, qty, unit, None, new_item.id if new_item else None)]})
        elif kind == "set_rate":
            line = _line(bill, act, by_id)
            item = _item(act, by_id, catalogue)
            if line is not None and line.item_id:
                item = by_id.get(line.item_id) or item
            name = item.name if item is not None else (line.name if line is not None else act.get("name") or "")
            if not name:
                continue
            entry = _entry(name, heard, None, None, act, item.id if item else None)
            steps.append({"action": "add", "items": [entry]})
        elif kind == "set_discount":
            value = act["discount_value"]
            kind_value = "" if act["discount_kind"] == "none" else act["discount_kind"]
            steps.append({"action": "discount", "discount": {"kind": kind_value, "value": format(value or Decimal(0), "f")}, "items": []})
        elif kind == "set_gst":
            steps.append({"_gst": {"gst_mode": act["gst_mode"], "tax_split": act["tax_split"]}})
        elif kind == "set_customer":
            fields = {
                key: act[f"customer_{key}"]
                for key in ("name", "phone", "gstin", "state")
                if act.get(f"customer_{key}")
            }
            if fields:
                steps.append({"action": "customer", "customer": fields, "items": []})
        elif kind in {"query", "share"}:
            steps.append({"action": kind, "items": []})
        elif kind == "clear_bill":
            steps.append({"action": "clear", "items": []})
        elif kind == "clarify":
            options = [opt for opt in act["options"]]
            steps.append({"_effect": _clarify_effect(act["question"], options, catalogue)})
    return steps


def _clarify_effect(question: str, options: list[str], catalogue: list[Item] | None = None) -> dict:
    from app.billing import _candidate

    picks: list[Item] = []
    for opt in options:
        if not catalogue:
            break
        found = match_item(opt, catalogue)
        if found.status == "match" and found.item not in picks:
            picks.append(found.item)
    if picks:
        return {"type": "ambiguous", "name": question, "qty": "1", "unit": None, "heard": question,
                "candidates": [_candidate(item, 100.0) for item in picks], "question": question}
    return {"type": "clarify", "kind": "llm_question", "question": question,
            "context": {"kind": "llm_question", "question": question, "options": options}}


def execute(db: Session, bill: Bill, steps: list[dict], text: str) -> dict:
    """Apply the planned steps in order through apply_parsed. One combined result, like apply_parsed's."""
    from app.billing import _speech, apply_parsed, set_adjustments

    effects: list[dict] = []
    result = None
    kinds: list[str] = []
    for step in steps:
        if "_effect" in step:
            effects.append(step["_effect"])
            kinds.append(step["_effect"]["type"])
            continue
        if "_gst" in step:
            gst = step["_gst"]
            try:
                set_adjustments(db, bill, gst_mode=gst["gst_mode"], tax_split=gst["tax_split"])
                db.flush()
                speech = t("gst_set_exclusive") if gst["gst_mode"] == "exclusive" else t("gst_set_inclusive") if gst["gst_mode"] == "inclusive" else t("gst_set_split")
                effects.append({"type": "gst", "speech": speech, **{k: v for k, v in gst.items() if v}})
            except ValueError as exc:
                effects.append({"type": "gst_error", "speech": str(exc)})
            kinds.append("gst")
            continue
        parsed = dict(step)
        if parsed.pop("_later", False):
            # "2 parle G, 1 packet rice, remove Parle G": find the line on the bill as it is now.
            item_id = parsed.pop("_item_id", None)
            name = (parsed.get("items") or [{}])[0].get("name") or ""
            line = None
            if item_id is not None:
                found = [ln for ln in bill.lines if ln.item_id == item_id]
                line = found[-1] if found else None
            if line is None and name:
                from app.billing import acting_user_id
                from app.catalogue import shop_items

                line = find_bill_line(name, list(bill.lines), {it.id: it for it in shop_items(db, acting_user_id(db))})
            if line is None:
                effects.append({"type": "not_found", "name": name, "heard": name})
                kinds.append("remove")
                continue
            parsed["items"] = [{"name": line.name, "qty": Decimal(1), "unit": None, "heard": line.name}]
        # Address the exact line: a unique name for the moment the step runs.
        parsed["items"] = [{k: v for k, v in entry.items() if k != "_line_id"} for entry in parsed.get("items") or []]
        result = apply_parsed(db, bill, parsed, None, text)
        bill = result["bill"]
        effects.extend(result["effects"])
        kinds.append(parsed["action"])
    long_input = len(text.strip()) > LONG_INPUT_CHARS and any(kind in {"add", "update", "remove"} for kind in kinds)
    if long_input:
        effects.insert(0, {"type": "long_input"})
    if len(kinds) == 1 and result is not None and not long_input:
        result["effects"] = effects
        return result
    clarifies = [e for e in effects if e["type"] == "clarify"]
    if len(clarifies) > 1:
        first = clarifies[0]
        effects = [e for e in effects if e["type"] != "clarify" or e is first]
    if not kinds:
        action = "add"
    elif all(kind == kinds[0] for kind in kinds):
        action = kinds[0]
    elif "add" in kinds or "unknown_item" in kinds:
        action = "add"
    else:
        action = "update"
    if action in {"discount", "customer", "clear", "share"} and result is not None and len(kinds) == 1:
        return result
    speech = _speech(action if action in {"add", "update", "remove", "query"} else "add", effects, bill)
    for effect in effects:
        if effect["type"] in {"gst", "gst_error", "discount", "discount_error", "customer", "customer_error", "clear", "share"} and effect.get("speech") and effect["speech"] not in speech:
            speech = f"{speech} {effect['speech']}".strip() if speech != t("didnt_get") else effect["speech"]
    if not effects:
        speech = t("didnt_get")
    return {"bill": bill, "effects": effects, "speech": speech, "action": action}


def run(db: Session, bill: Bill, text: str, lang: str, context: dict | None = None, caller=None) -> tuple[dict, dict]:
    """Parse with the model and apply. Raises ActionParseError to ask the caller to fall back to rules."""
    from app.billing import acting_user_id
    from app.catalogue import shop_items

    every = shop_items(db, acting_user_id(db))
    catalogue = [item for item in every if item.active == 1]
    by_id = {item.id: item for item in every}
    items = catalogue_context(text, catalogue, bill)
    previous = (context or {}).get("question") if (context or {}).get("kind") == "llm_question" else None
    payload = build_request(text, lang, bill, items, previous)
    started = time.monotonic()
    raw = (caller or call_model)(payload)
    elapsed = int((time.monotonic() - started) * 1000)
    acts, notes = validate_actions(raw, text, bill, {item.id for item in catalogue})
    log.info("parser=llm-actions model=%s ms=%d actions=%s dropped=%s", llm_model(), elapsed, [a["type"] for a in acts], notes)
    steps = plan(acts, bill, catalogue, by_id, text)
    result = execute(db, bill, steps, text)
    shown = [{k: (float(v) if isinstance(v, Decimal) else v) for k, v in act.items() if v not in (None, [])} for act in acts]
    return result, {"action": result["action"], "actions": shown, "ms": elapsed}
