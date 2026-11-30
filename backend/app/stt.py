"""Pluggable speech-to-text. Browser mode never calls this.

Verified against the providers' docs on 30 Nov 2026:
- OpenAI: POST /v1/audio/transcriptions, model ``gpt-transcribe`` (recommended;
  ``gpt-4o-transcribe`` / ``gpt-4o-mini-transcribe`` are deprecated, shut down
  26 Feb 2027 but still accepted via STT_MODEL). Supports ``prompt``,
  ``keywords[]`` and ``languages[]`` (which replaces ``language``). 25 MB max.
- Sarvam: POST /speech-to-text, model ``saaras:v4``, modes transcribe/translit/
  codemix/verbatim/translate, ``language_code`` incl. ``unknown``, ``keyterms``
  JSON list (max 50). REST is for audio under 30 s.
"""

from __future__ import annotations

import json
import logging
import os

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import env, stt_model, stt_provider
from app.i18n import current_lang
from app.models import Item

log = logging.getLogger("billbolo.stt")

DEFAULT_HINTS = ["Parle-G", "Amul", "Aashirvaad", "Lifebuoy", "Maggi"]

# Per-language context. English (Indian English) is first-class: it is the default.
PROMPTS = {
    "en": "A shopkeeper in India billing a customer in Indian English. Short orders with quantities and units, "
    "e.g. 'two kilo atta, one Parle-G, three Amul milk', 'no, two milk', 'and one soap', "
    "'what's the total', 'send the bill'. Numbers may be spoken as words.",
    "hinglish": "A kirana shopkeeper billing in Hinglish (Hindi and English mixed), e.g. "
    "'do kilo atta, ek Parle-G, teen Amul doodh', 'nahi, do doodh', 'aur ek soap', 'kitna hua', 'bill bhejo'. "
    "Write Hindi words in Roman script and brand names in English.",
    "hi": "एक दुकानदार हिंदी में बिल बना रहा है, जैसे 'दो किलो आटा, एक पारले-जी, तीन अमूल दूध', 'नहीं, दो दूध', "
    "'और एक साबुन', 'कितना हुआ', 'बिल भेजो'।",
}
OPENAI_LANGS = {"en": ["en", "hi"], "hinglish": ["hi", "en"], "hi": ["hi"]}
SARVAM_SETTINGS = {
    # (language_code, mode). Overridable with SARVAM_LANGUAGE / SARVAM_MODE.
    "en": ("en-IN", "transcribe"),
    "hinglish": ("hi-IN", "translit"),
    "hi": ("hi-IN", "transcribe"),
}


def _brand_hints(db: Session | None) -> list[str]:
    if db is None:
        return list(DEFAULT_HINTS)
    names: list[str] = []
    for item in db.scalars(select(Item).where(Item.active == 1)).all():
        if item.name and item.name not in names:
            names.append(item.name)
    return names or list(DEFAULT_HINTS)


def transcribe(audio: bytes, filename: str, content_type: str | None, db: Session | None = None) -> str:
    provider = stt_provider()
    if provider == "browser":
        raise RuntimeError("Browser speech recognition runs on the device")
    if provider == "sarvam":
        return _sarvam(audio, filename, content_type, _brand_hints(db))
    if provider == "openai":
        return _openai(audio, filename, content_type, _brand_hints(db))
    raise RuntimeError(f"Unknown STT provider {provider}")


def _clean_term(term: str) -> str:
    return term.replace("\r", " ").replace("\n", " ").replace("<", "").replace(">", "").strip()[:64]


def _sarvam(audio: bytes, filename: str, content_type: str | None, hints: list[str]) -> str:
    key = os.environ["SARVAM_API_KEY"].strip()
    lang = current_lang()
    code, mode = SARVAM_SETTINGS.get(lang, ("unknown", "transcribe"))
    files = {"file": (filename or "audio.webm", audio, content_type or "application/octet-stream")}
    data = {
        "model": stt_model() or "saaras:v4",
        "mode": env("SARVAM_MODE") or mode,
        "language_code": env("SARVAM_LANGUAGE") or code,
    }
    terms = [t for t in (_clean_term(h) for h in hints) if t][:50]
    if terms:
        data["keyterms"] = json.dumps(terms)
    response = httpx.post(
        "https://api.sarvam.ai/speech-to-text",
        headers={"api-subscription-key": key},
        data=data,
        files=files,
        timeout=30.0,
    )
    if response.status_code >= 400:
        log.warning("Sarvam STT HTTP %s: %s", response.status_code, response.text[:300])
        raise RuntimeError(f"Sarvam STT failed ({response.status_code})")
    body = response.json()
    return str(body.get("transcript") or "").strip()


def _openai(audio: bytes, filename: str, content_type: str | None, hints: list[str]) -> str:
    key = os.environ["OPENAI_API_KEY"].strip()
    lang = current_lang()
    model = stt_model() or "gpt-transcribe"
    files = {"file": (filename or "audio.webm", audio, content_type or "audio/webm")}
    terms = [t for t in (_clean_term(h) for h in hints) if t]
    prompt = PROMPTS.get(lang, PROMPTS["en"])
    data: dict[str, str | list[str]] = {"model": model, "response_format": "json"}
    if model.startswith("gpt-4o") or model == "whisper-1":
        # Older models: single `language`, vocabulary goes into the prompt.
        data["language"] = "en" if lang == "en" else "hi"
        data["prompt"] = f"{prompt} Items: {', '.join(terms[:40])}."
    else:
        data["prompt"] = prompt
        data["languages[]"] = OPENAI_LANGS.get(lang, ["en", "hi"])
        data["keywords[]"] = terms[:50]
    response = httpx.post(
        "https://api.openai.com/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}"},
        data=data,
        files=files,
        timeout=45.0,
    )
    if response.status_code >= 400:
        log.warning("OpenAI STT HTTP %s: %s", response.status_code, response.text[:300])
        raise RuntimeError(f"OpenAI STT failed ({response.status_code})")
    body = response.json()
    return str(body.get("text") or "").strip()
