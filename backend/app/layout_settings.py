"""Bill-layout text. The logo stays in the browser; this is the part a database can keep."""

from __future__ import annotations

import json

from app.customer import GSTIN_RE

PAPERS = {"58", "80", "a4"}


def default_layout() -> dict:
    return {
        "businessName": "",
        "address": "",
        "phone": "",
        "gstin": "",
        "footer": "Thank you, visit again",
        "showLogo": True,
        "showAddress": True,
        "showPhone": True,
        "showGstin": True,
        "showFooter": True,
        "paper": "a4",
    }


def _text(value: object, limit: int) -> str:
    return str(value or "").strip()[:limit]


def sanitize_layout(data: dict | None) -> dict:
    raw = data or {}
    gstin = _text(raw.get("gstin"), 15).upper()
    if gstin and GSTIN_RE.fullmatch(gstin) is None:
        raise ValueError("GSTIN should be 15 characters, like 29ABCDE1234F1Z5.")
    paper = raw.get("paper")
    if paper not in PAPERS:
        paper = "a4"
    base = default_layout()
    return {
        "businessName": _text(raw.get("businessName"), 80),
        "address": _text(raw.get("address"), 240),
        "phone": _text(raw.get("phone"), 20),
        "gstin": gstin,
        "footer": _text(raw.get("footer"), 160) or base["footer"],
        "showLogo": bool(raw.get("showLogo", True)),
        "showAddress": bool(raw.get("showAddress", True)),
        "showPhone": bool(raw.get("showPhone", True)),
        "showGstin": bool(raw.get("showGstin", True)),
        "showFooter": bool(raw.get("showFooter", True)),
        "paper": paper,
    }


def dumps_layout(data: dict) -> str:
    return json.dumps(sanitize_layout(data), ensure_ascii=False)


def loads_layout(raw: str | None) -> dict:
    if not raw:
        return default_layout()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return default_layout()
    if not isinstance(parsed, dict):
        return default_layout()
    try:
        return sanitize_layout(parsed)
    except ValueError:
        cleaned = dict(parsed)
        cleaned["gstin"] = ""
        return sanitize_layout(cleaned)
