"""Guardrails for discounts and quantities that should not go on a bill silently.

Big discounts (over 50%, or a flat amount of half the bill or more) and huge
quantities ("500 kilo atta") wait for a yes. The question goes back as a
``clarify`` effect, and the screen sends its ``context`` with the next utterance,
the same way "How many kilos of atta?" is answered. Negative quantities are
refused; zero removes the item.

The voice parser is left alone: signs and "minus"/"zero" words that it drops are
read back from each item's ``heard`` text here.
"""

from __future__ import annotations

import re
from decimal import Decimal

from app.gst import D
from app.i18n import t, unit_word
from app.parser import canonical_unit, convert_qty
from app.textnorm import for_parse, romanize

BIG_PERCENT = Decimal(50)  # over this percent asks first
BIG_FLAT_SHARE = Decimal(1)  # a flat discount at or above the bill asks first (more than the bill is refused)

# Largest quantity of one item that goes on without asking, in the line's unit.
HUGE_QTY = {
    "kg": Decimal(50),
    "g": Decimal(50000),
    "l": Decimal(50),
    "ml": Decimal(50000),
    "dozen": Decimal(50),
    "packet": Decimal(100),
    "piece": Decimal(100),
}
# Never allowed, even after a yes (manual edits included).
MAX_QTY = {
    "kg": Decimal(1000),
    "g": Decimal(1000000),
    "l": Decimal(1000),
    "ml": Decimal(1000000),
    "dozen": Decimal(1000),
    "packet": Decimal(10000),
    "piece": Decimal(10000),
}


def huge_limit(unit: str | None) -> Decimal:
    return HUGE_QTY.get(canonical_unit(unit) if unit else "piece", HUGE_QTY["piece"]) if unit else HUGE_QTY["piece"]


def max_qty(unit: str | None) -> Decimal:
    key = (canonical_unit(unit) if unit else None) or "piece"
    return MAX_QTY.get(key, MAX_QTY["piece"])


def is_huge(qty: Decimal, unit: str | None) -> bool:
    return qty > huge_limit(unit)


def check_manual_qty(qty: Decimal, unit: str | None) -> None:
    """Bounds for typed or tapped quantities. Raises ValueError with a friendly message."""
    if not qty.is_finite() or qty < 0:
        raise ValueError(t("qty_negative"))
    if qty == 0:
        raise ValueError(t("qty_zero_manual"))
    if qty > max_qty(unit):
        raise ValueError(t("qty_too_big", max=_num(max_qty(unit)), unit=unit_word(unit) or "").replace("  ", " "))


def _num(value) -> str:
    text = format(D(value), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


# ---- what was said about a quantity -------------------------------------------

_MINUS_WORD = re.compile(r"(?:^|\s)(?:minus|negative|rinatmak|rinaatmak|renatmak)\s+(?=\S)")
_ZERO_WORD = re.compile(r"(?:^|\s)(?:zero|shunya|shoonya|sunya|cipher)(?=\s|$)")


def heard_sign(heard: str) -> str | None:
    """"negative" or "zero" when the heard text says so, else None."""
    raw = romanize(heard or "").lower()
    if re.search(r"(?:^|[\s(])[-−–]\s*\d", raw):
        return "negative"
    roman = for_parse(heard or "")
    if _MINUS_WORD.search(roman) and re.search(r"\d|\b(?:ek|do|teen|one|two|three|char|four|paanch|five)\b", roman):
        return "negative"
    if _ZERO_WORD.search(roman):
        return "zero"
    return None


def entry_qty_flag(entry: dict) -> str | None:
    """"negative", "zero" or None for a parsed item."""
    try:
        qty = D(entry.get("qty") if entry.get("qty") is not None else "1")
    except Exception:  # noqa: BLE001
        qty = Decimal(1)
    if qty < 0:
        return "negative"
    sign = heard_sign(entry.get("heard") or "")
    if sign == "negative":
        return "negative"
    if entry.get("qty_given", True) and qty == 0:
        return "zero"
    if sign == "zero" and not entry.get("qty_given", True):
        return "zero"
    return None


def strip_zero_word(name: str) -> str:
    words = [w for w in (name or "").split() if for_parse(w) not in {"zero", "shunya", "shoonya", "sunya", "cipher"}]
    return " ".join(words)


def entry_in_unit(entry: dict, item_unit: str | None) -> tuple[Decimal, str]:
    qty = D(entry.get("qty") if entry.get("qty") is not None else "1")
    unit = entry.get("unit")
    if item_unit:
        return convert_qty(qty, unit, item_unit)
    spoken = canonical_unit(unit) if unit else None
    if spoken == "g":
        return qty / Decimal(1000), "kg"
    if spoken == "ml":
        return qty / Decimal(1000), "l"
    if spoken == "dozen":
        return qty * Decimal(12), "piece"
    return qty, spoken or "piece"


# ---- discounts ----------------------------------------------------------------


def discount_is_big(kind: str, value: str, subtotal: Decimal) -> bool:
    amount = D(value)
    if kind == "percent":
        return amount > BIG_PERCENT
    if kind == "flat":
        if amount <= 0:
            return False
        if subtotal <= 0:
            return False  # nothing on the bill yet: the amount is capped when it is priced
        return amount >= subtotal * BIG_FLAT_SHARE
    return False


def discount_label(kind: str, value: str, lang: str | None = None) -> str:
    if kind == "percent":
        return f"{_num(value)}%"
    return f"₹{_num(value)}"


def confirm_discount_question(kind: str, value: str, lang: str | None = None) -> str:
    if kind == "percent" and D(value) >= 100:
        return t("confirm_discount_full", lang)
    if kind == "percent":
        return t("confirm_discount_percent", lang, n=_num(value))
    return t("confirm_discount_flat", lang, n=_num(value))


def confirm_qty_question(qty: str, unit: str | None, name: str, lang: str | None = None) -> str:
    label = f"{_num(qty)} {unit_word(unit, lang)}".strip()
    return t("confirm_qty", lang, qty=label, name=name)


# ---- yes / no -----------------------------------------------------------------

_YES = {
    "haan", "ha", "han", "haanji", "hanji", "ji", "yes", "yeah", "yep", "yup", "ok", "okay", "theek", "thik",
    "sahi", "bilkul", "confirm", "lagao", "laga", "karo", "kardo", "sure", "add",
}
_NO = {
    "nahi", "nahin", "nai", "na", "no", "nope", "mat", "dont", "cancel", "rehne", "never", "ruko",
}
_FILLER = {"do", "deejiye", "dijiye", "ji", "please", "kar", "hai", "thanks", "thank", "you", "sir", "bhai"}


def yes_no(text: str) -> str | None:
    """"yes", "no" or None for a short answer to a confirmation question."""
    roman = for_parse((text or "").replace("'", ""))
    words = roman.split()
    if not words or len(words) > 4:
        return None
    core = [w for w in words if w not in _FILLER or w == "ji"]
    if any(w in _NO for w in words):
        rest = [w for w in words if w not in _NO and w not in _FILLER and w not in _YES]
        return "no" if not rest else None
    if core and all(w in _YES or w in _FILLER for w in core) and any(w in _YES for w in core):
        return "yes"
    if words == ["do", "it"]:
        return "yes"
    return None
