"""Read Cloud API webhook bodies, and build the same shape for the simulator."""

from __future__ import annotations


def iter_messages(payload: dict) -> list[dict]:
    """User messages only. Status callbacks (sent/delivered/read) are ignored."""
    found: list[dict] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            metadata = value.get("metadata") or {}
            number_id = str(metadata.get("phone_number_id") or "")
            for message in value.get("messages") or []:
                if isinstance(message, dict) and message.get("id"):
                    found.append({**message, "_phone_number_id": number_id})
    return found


def iter_statuses(payload: dict) -> list[dict]:
    """Delivery reports for messages we sent: sent, delivered, read, failed."""
    found: list[dict] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for status in value.get("statuses") or []:
                if isinstance(status, dict) and status.get("id"):
                    found.append(status)
    return found


def status_payload(wamid: str, status: str, errors: list[dict] | None = None) -> dict:
    """A status callback in Meta's shape, for tests."""
    item: dict = {"id": wamid, "status": status, "timestamp": "1765370000", "recipient_id": "919800011122"}
    if errors:
        item["errors"] = errors
    payload = _envelope("919800011122", {})
    value = payload["entry"][0]["changes"][0]["value"]
    value.pop("messages", None)
    value.pop("contacts", None)
    value["statuses"] = [item]
    return payload


def _envelope(phone: str, message: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550001111",
                                "phone_number_id": "PHONE_NUMBER_ID",
                            },
                            "contacts": [{"profile": {"name": "Shopkeeper"}, "wa_id": phone}],
                            "messages": [message],
                        },
                    }
                ],
            }
        ],
    }


def voice_message(phone: str, media_id: str, message_id: str, mime: str = "audio/ogg; codecs=opus") -> dict:
    return {
        "from": phone,
        "id": message_id,
        "timestamp": "1765200000",
        "type": "audio",
        "audio": {
            "mime_type": mime,
            "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
            "id": media_id,
            "voice": True,
        },
    }


def text_message(phone: str, text: str, message_id: str) -> dict:
    return {
        "from": phone,
        "id": message_id,
        "timestamp": "1765200001",
        "type": "text",
        "text": {"body": text},
    }


def voice_payload(phone: str, media_id: str, message_id: str, mime: str = "audio/ogg; codecs=opus") -> dict:
    return _envelope(phone, voice_message(phone, media_id, message_id, mime))


def text_payload(phone: str, text: str, message_id: str) -> dict:
    return _envelope(phone, text_message(phone, text, message_id))
