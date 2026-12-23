"""Put a test phone through hi and language, and confirm a draft when one is waiting."""

import json

from app.whatsapp.payloads import text_payload
from app.whatsapp.signature import sign

_ready: set[str] = set()


def reset_ready() -> None:
    _ready.clear()


def post_signed(client, payload):
    body = json.dumps(payload).encode()
    return client.post(
        "/api/whatsapp/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(body, "app-secret")},
    )


def ready_phone(client, phone: str) -> None:
    if phone in _ready:
        return
    post_signed(client, text_payload(phone, "hi", f"wamid.ready.hi.{phone}.{len(_ready)}"))
    post_signed(client, text_payload(phone, "lang_en", f"wamid.ready.lang.{phone}.{len(_ready)}"))
    _ready.add(phone)


def post_order(client, payload, graph=None):
    phone = ""
    try:
        phone = payload["entry"][0]["changes"][0]["value"]["messages"][0]["from"]
    except (KeyError, IndexError, TypeError):
        phone = ""
    if phone:
        fresh = str(phone) not in _ready
        ready_phone(client, str(phone))
        if fresh and graph is not None:
            graph.sent.clear()
    response = post_signed(client, payload)
    if graph is not None:
        bodies = " ".join(item.get("body") or "" for item in graph.sent if item.get("type") == "text")
        if "draft bill" in bodies.lower() or "ड्राफ्ट बिल" in bodies or "draft bill" in bodies.lower():
            post_signed(client, text_payload(str(phone), "yes", f"wamid.ready.yes.{phone}.{len(graph.sent)}"))
    return response
