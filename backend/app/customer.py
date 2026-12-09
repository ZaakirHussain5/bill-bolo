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
