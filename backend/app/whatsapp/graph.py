"""WhatsApp Cloud API client. The access token stays in the Authorization header."""

from __future__ import annotations

import logging
import re

import httpx

log = logging.getLogger("billbolo.whatsapp")

_SECRETISH = (
    re.compile(r"(access_token=)[^&\s\"']+", re.I),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.I),
    re.compile(r"()EAA[A-Za-z0-9]{20,}"),
)


class GraphError(RuntimeError):
    """A Graph call that failed. code and detail come from Meta's error body, redacted."""

    def __init__(self, message: str, *, status: int = 0, code: str = "", detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.detail = detail

    def short(self) -> str:
        """One line for the orders view. Never contains the token."""
        if self.code and self.detail:
            return f"Meta error {self.code}: {self.detail}"[:300]
        if self.code:
            return f"Meta error {self.code}"
        return str(self)[:300]


def redact(text: str, token: str = "") -> str:
    out = str(text or "")
    if token:
        out = out.replace(token, "[redacted]")
    for pattern in _SECRETISH:
        out = pattern.sub(lambda m: m.group(1) + "[redacted]", out)
    return out


def meta_error(response: httpx.Response, token: str = "") -> tuple[str, str, str]:
    """(code, detail, redacted body) from a Graph error response."""
    try:
        body = response.json()
    except ValueError:
        return "", "", redact(response.text[:600], token)
    error = (body or {}).get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return "", "", redact(str(body)[:600], token)
    code = str(error.get("code") or "")
    sub = error.get("error_subcode")
    if sub:
        code = f"{code}/{sub}" if code else str(sub)
    data = error.get("error_data") if isinstance(error.get("error_data"), dict) else {}
    detail = str(error.get("error_user_msg") or (data or {}).get("details") or error.get("message") or "")
    trimmed = {
        key: error.get(key)
        for key in ("message", "type", "code", "error_subcode", "error_user_title", "error_user_msg", "fbtrace_id")
        if error.get(key) not in (None, "")
    }
    if data:
        trimmed["error_data"] = data
    return code, redact(detail, token)[:240], redact(str(trimmed), token)[:800]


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
        # Meta's error body helps debugging. Anything token-shaped is redacted first.
        code, detail, body = meta_error(response, self._token)
        log.warning("WhatsApp %s HTTP %s error=%s", what, response.status_code, body)
        raise GraphError(
            f"WhatsApp {what} failed ({response.status_code})",
            status=response.status_code,
            code=code,
            detail=detail,
        )

    def send_text(self, to: str, body: str) -> str:
        return self._messages(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                "text": {"preview_url": False, "body": body[:4096]},
            }
        )

    def send_document(self, to: str, data: bytes, filename: str, caption: str) -> str:
        media_id = self._upload(data, filename)
        return self._messages(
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

    def _messages(self, payload: dict) -> str:
        """POST /messages. Returns Meta's message id (wamid) when it accepts the message."""
        response = self._client.post(
            self._url(f"{self._phone_number_id}/messages"),
            headers={**self._auth(), "Content-Type": "application/json"},
            json=payload,
            timeout=30.0,
        )
        what = "mark-as-read" if payload.get("status") == "read" else "send"
        self._raise(response, what)
        if what != "send":
            return ""
        try:
            messages = (response.json() or {}).get("messages") or []
        except ValueError:
            messages = []
        wamid = str((messages[0] or {}).get("id") or "") if messages else ""
        log.info("WhatsApp %s accepted by Meta id=%s", payload.get("type") or "message", wamid or "?")
        return wamid

    def send_buttons(self, to: str, body: str, buttons: list) -> str:
        rows = [{"type": "reply", "reply": {"id": bid, "title": title[:20]}} for bid, title in buttons[:3]]
        return self._messages(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "body": {"text": body[:1024]},
                    "action": {"buttons": rows},
                },
            }
        )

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

    def send_text(self, to: str, body: str) -> str:
        raise GraphError("WhatsApp is not configured")

    def send_buttons(self, to: str, body: str, buttons: list) -> str:
        raise GraphError("WhatsApp is not configured")

    def send_document(self, to: str, data: bytes, filename: str, caption: str) -> str:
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

    def _wamid(self) -> str:
        return f"wamid.capture.{len(self.sent)}"

    def send_text(self, to: str, body: str) -> str:
        wamid = self._wamid()
        self.sent.append({"type": "text", "to": to, "body": body, "id": wamid})
        return wamid

    def send_buttons(self, to: str, body: str, buttons: list) -> str:
        wamid = self._wamid()
        self.sent.append({"type": "buttons", "to": to, "body": body, "buttons": list(buttons), "id": wamid})
        return wamid

    def send_document(self, to: str, data: bytes, filename: str, caption: str) -> str:
        wamid = self._wamid()
        self.sent.append(
            {"type": "document", "to": to, "filename": filename, "caption": caption, "pdf": data, "id": wamid}
        )
        return wamid
