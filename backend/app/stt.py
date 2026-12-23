"""Pluggable speech-to-text. Browser mode never calls this.

Every clip accepts Indian English, Hinglish and Hindi. The on-screen language
(``X-Bill-Lang``) is not consulted, so a shopkeeper can switch mid-session.

Verified against the providers' docs on 11 Dec 2026:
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
from app.models import Item

log = logging.getLogger("billbolo.stt")

DEFAULT_HINTS = ["Parle-G", "Amul", "Aashirvaad", "Lifebuoy", "Maggi"]

# Both languages on every request. Hinglish is Hindi and English in one breath.
OPENAI_LANGS = ["en", "hi"]

PROMPT = (
    "A kirana shopkeeper in India billing a customer. They may speak Indian English, "
    "Hinglish (Hindi words in Roman script), or Hindi, and may switch language mid-sentence. "
    "Write the transcript in the script they used: English in English, Hinglish in Roman script, "
    "Hindi in Devanagari. Short orders with quantities and units, for example "
    "'two kilo atta, one Parle-G, three Amul milk', "
    "'do kilo atta, ek Parle-G, teen Amul doodh', "
    "'दो किलो आटा, एक पारले-जी, तीन अमूल दूध'. "
    "Numbers may be words. Keep brand names in their usual spelling."
)


def _brand_hints(db: Session | None) -> list[str]:
    if db is None:
        return list(DEFAULT_HINTS)
    names: list[str] = []
    from app.billing import acting_user_id
    from app.catalogue import shop_items

    for item in shop_items(db, acting_user_id(db), active_only=True):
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


def _legacy_model(model: str) -> bool:
    """Models that take one ``language`` code. We omit it so they auto-detect."""
    return model.startswith("gpt-4o") or model == "whisper-1"


def _sarvam(audio: bytes, filename: str, content_type: str | None, hints: list[str]) -> str:
    key = os.environ["SARVAM_API_KEY"].strip()
    # unknown + transcribe: any supported language, in the script that was spoken.
    # SARVAM_LANGUAGE / SARVAM_MODE still override this for an operator who needs to pin it.
    files = {"file": (filename or "audio.webm", audio, content_type or "application/octet-stream")}
    data = {
        "model": stt_model() or "saaras:v4",
        "mode": env("SARVAM_MODE") or "transcribe",
        "language_code": env("SARVAM_LANGUAGE") or "unknown",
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
    model = stt_model() or "gpt-transcribe"
    files = {"file": (filename or "audio.webm", audio, content_type or "audio/webm")}
    terms = [t for t in (_clean_term(h) for h in hints) if t]
    data: dict[str, str | list[str]] = {"model": model, "response_format": "json"}
    if _legacy_model(model):
        # No single `language`: pinning en or hi would drop the other.
        data["prompt"] = f"{PROMPT} Items: {', '.join(terms[:40])}."
    else:
        data["prompt"] = PROMPT
        data["languages[]"] = list(OPENAI_LANGS)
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
