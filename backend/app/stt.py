"""Pluggable speech-to-text. Browser mode never calls this."""

from __future__ import annotations

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import stt_model, stt_provider
from app.i18n import current_lang
from app.models import Item

log = logging.getLogger("billbolo.stt")


def _brand_hints(db: Session | None) -> list[str]:
    if db is None:
        return ["Parle-G", "Amul", "Aashirvaad", "Lifebuoy", "Maggi"]
    names = [item.name for item in db.scalars(select(Item).where(Item.active == 1)).all()]
    # Saaras v4 allows up to 50 keyterms.
    return names[:50]


def transcribe(audio: bytes, filename: str, content_type: str | None, db: Session | None = None) -> str:
    provider = stt_provider()
    if provider == "browser":
        raise RuntimeError("Browser speech recognition runs on the device")
    if provider == "sarvam":
        return _sarvam(audio, filename, content_type, _brand_hints(db))
    if provider == "openai":
        return _openai(audio, filename, content_type, _brand_hints(db))
    raise RuntimeError(f"Unknown STT provider {provider}")


def _sarvam(audio: bytes, filename: str, content_type: str | None, hints: list[str]) -> str:
    import os

    key = os.environ["SARVAM_API_KEY"].strip()
    files = {"file": (filename or "audio.webm", audio, content_type or "application/octet-stream")}
    data = {
        "model": stt_model() or "saaras:v4",
        "mode": "transcribe",
        "language_code": "en-IN" if current_lang() == "en" else "hi-IN",
    }
    # keyterms is a JSON list on Saaras v4.
    if hints:
        import json

        data["keyterms"] = json.dumps(hints[:50])
    response = httpx.post(
        "https://api.sarvam.ai/speech-to-text",
        headers={"api-subscription-key": key},
        data=data,
        files=files,
        timeout=30.0,
    )
    if response.status_code >= 400:
        log.warning("Sarvam STT HTTP %s", response.status_code)
        raise RuntimeError(f"Sarvam STT failed ({response.status_code})")
    body = response.json()
    text = body.get("transcript") or body.get("text") or ""
    return str(text).strip()


def _openai(audio: bytes, filename: str, content_type: str | None, hints: list[str]) -> str:
    import os

    key = os.environ["OPENAI_API_KEY"].strip()
    files = {"file": (filename or "audio.webm", audio, content_type or "audio/webm")}
    data = [
        ("model", stt_model() or "gpt-transcribe"),
        ("response_format", "json"),
        *([("languages[]", "en"), ("languages[]", "hi")] if current_lang() == "en" else [("languages[]", "hi"), ("languages[]", "en")]),
    ]
    for hint in hints[:20]:
        # gpt-transcribe keyword hints. One term per field, no newlines.
        clean = hint.replace("\n", " ").replace("<", "").replace(">", "")[:64]
        if clean:
            data.append(("keywords[]", clean))
    response = httpx.post(
        "https://api.openai.com/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}"},
        data=data,
        files=files,
        timeout=45.0,
    )
    if response.status_code >= 400:
        log.warning("OpenAI STT HTTP %s", response.status_code)
        raise RuntimeError(f"OpenAI STT failed ({response.status_code})")
    body = response.json()
    return str(body.get("text") or "").strip()
