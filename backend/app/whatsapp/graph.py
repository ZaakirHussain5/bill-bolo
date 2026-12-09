"""WhatsApp Cloud API client. The access token stays in the Authorization header."""

from __future__ import annotations

import logging

import httpx

log = logging.getLogger("billbolo.whatsapp")


class GraphError(RuntimeError):
    pass


class WhatsAppGraph:
    def __init__(self, token: str, phone_number_id: str, version: str, client: httpx.Client | None = None) -> None:
        self._token = token
        self._phone_number_id = phone_number_id
        self._version = version
        self._client = client or httpx.Client(timeout=30.0)

    def _url(self, suffix: str) -> str:
        return f"https://graph.facebook.com/{self._version}/{suffix}"

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _raise(self, response: httpx.Response, what: str) -> None:
        if response.status_code < 400:
            return
        # Status only. The body can echo request details; the token must not be logged.
        log.warning("WhatsApp %s HTTP %s", what, response.status_code)
        raise GraphError(f"WhatsApp {what} failed ({response.status_code})")

    def send_text(self, to: str, body: str) -> None:
        self._messages(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                "text": {"preview_url": False, "body": body[:4096]},
            }
        )

    def send_document(self, to: str, data: bytes, filename: str, caption: str) -> None:
        media_id = self._upload(data, filename)
        self._messages(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "document",
                "document": {"id": media_id, "filename": filename, "caption": caption[:1024]},
            }
        )

    def download_media(self, media_id: str) -> tuple[bytes, str]:
        meta = self._client.get(self._url(media_id), headers=self._auth(), timeout=20.0)
        self._raise(meta, "media lookup")
        body = meta.json()
        url = body.get("url")
        if not url:
            raise GraphError("WhatsApp media lookup returned no url")
        mime = str(body.get("mime_type") or "application/octet-stream")
        blob = self._client.get(url, headers=self._auth(), timeout=45.0)
        self._raise(blob, "media download")
        if not blob.content:
            raise GraphError("WhatsApp media download was empty")
        return blob.content, mime

    def mark_read(self, message_id: str) -> None:
        if not message_id:
            return
        try:
            self._messages({"messaging_product": "whatsapp", "status": "read", "message_id": message_id})
        except GraphError:
            log.warning("WhatsApp mark-as-read failed")

    def _messages(self, payload: dict) -> None:
        response = self._client.post(
            self._url(f"{self._phone_number_id}/messages"),
            headers={**self._auth(), "Content-Type": "application/json"},
            json=payload,
            timeout=30.0,
        )
        self._raise(response, "send")

    def _upload(self, data: bytes, filename: str) -> str:
        response = self._client.post(
            self._url(f"{self._phone_number_id}/media"),
            headers=self._auth(),
            data={"messaging_product": "whatsapp", "type": "application/pdf"},
            files={"file": (filename, data, "application/pdf")},
            timeout=45.0,
        )
        self._raise(response, "upload")
        media_id = response.json().get("id")
        if not media_id:
            raise GraphError("WhatsApp upload returned no media id")
        return str(media_id)


class UnconfiguredGraph:
    """Used when the token or phone number id is missing. Sends fail loudly."""

    def mark_read(self, message_id: str) -> None:
        return None

    def download_media(self, media_id: str) -> tuple[bytes, str]:
        raise GraphError("WhatsApp is not configured")

    def send_text(self, to: str, body: str) -> None:
        raise GraphError("WhatsApp is not configured")

    def send_document(self, to: str, data: bytes, filename: str, caption: str) -> None:
        raise GraphError("WhatsApp is not configured")


class CaptureGraph:
    """Records outgoing messages. The simulator and the tests use this instead of Meta."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.media: dict[str, tuple[bytes, str]] = {}

    def mark_read(self, message_id: str) -> None:
        self.sent.append({"type": "read", "id": message_id})

    def download_media(self, media_id: str) -> tuple[bytes, str]:
        if media_id not in self.media:
            raise GraphError("unknown media id")
        return self.media[media_id]

    def send_text(self, to: str, body: str) -> None:
        self.sent.append({"type": "text", "to": to, "body": body})

    def send_document(self, to: str, data: bytes, filename: str, caption: str) -> None:
        self.sent.append(
            {"type": "document", "to": to, "filename": filename, "caption": caption, "pdf": data}
        )
