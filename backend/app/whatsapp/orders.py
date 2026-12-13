"""WhatsApp orders: bills that came in on WhatsApp, kept for the web view.

An order is written as soon as the bill is priced, before any reply goes out,
then its delivery state moves along: `sending` -> `accepted` (Meta took the
reply) -> `sent` / `delivered` / `read` from Meta's status callbacks, or
`failed`. Only a masked sender is stored on the order row. The editable draft
(drafts.py, table wa_drafts) keeps the full number, to send the bill, and what
was heard, for the signed-in WhatsApp tab only. The billing screen never shows it.
"""

from __future__ import annotations

import json

DELIVERY_RANK = {"sending": 0, "accepted": 1, "sent": 2, "delivered": 3, "read": 4}
DELIVERY_STATES = set(DELIVERY_RANK) | {"failed"}


def mask_phone(value: str) -> str:
    """919845725232 -> +91 98••• ••232. Keeps the country code, two lead and three tail digits."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if not digits:
        return "Unknown sender"
    if len(digits) > 10:
        country, local = digits[:-10], digits[-10:]
    else:
        country, local = "", digits
    if len(local) <= 5:
        body = "•" * max(len(local) - 2, 1) + local[-2:]
    else:
        masked = local[:2] + "•" * (len(local) - 5) + local[-3:]
        body = masked[:5] + " " + masked[5:]
    return f"+{country} {body}" if country else body


def order_items(detailed: list[dict]) -> list[dict]:
    """Display fields only. The heard text (what was said) is dropped on purpose."""
    from app.gst import D, money_str

    out = []
    for line in detailed:
        gross = line.get("gross")
        out.append(
            {
                "name": str(line.get("name") or ""),
                "name_hi": str(line.get("name_hi") or ""),
                "qty": format(D(line.get("qty") or 0).normalize(), "f"),
                "unit": str(line.get("unit") or ""),
                "unit_price": money_str(D(line.get("unit_price") or 0)),
                "amount": money_str(D(gross if gross is not None else 0)),
            }
        )
    return out


def next_state(current: str, incoming: str) -> str:
    """Status callbacks can arrive out of order. Never step backwards; failed always wins."""
    if incoming not in DELIVERY_STATES:
        return current
    if incoming == "failed":
        return "failed"
    if current == "failed":
        return current
    if DELIVERY_RANK.get(incoming, -1) > DELIVERY_RANK.get(current, -1):
        return incoming
    return current


def _json_list(value) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def public_order(row: dict) -> dict:
    """The JSON the web view reads. No full phone number, no transcript."""
    return {
        "id": row.get("id"),
        "source": "whatsapp",
        "sender": row.get("sender_masked") or "Unknown sender",
        "kind": row.get("kind") or "voice",
        "created_at": row.get("created_at") or "",
        "bill_number": row.get("bill_number"),
        "items": _json_list(row.get("items")),
        "unpriced": _json_list(row.get("unpriced")),
        "total": row.get("total") or "0.00",
        "customer_name": row.get("customer_name") or "",
        "delivery": {
            "status": row.get("delivery") or "sending",
            "error": row.get("delivery_error") or "",
            "updated_at": row.get("delivery_at") or "",
        },
    }
