"""Spoken replies. The OpenAI key stays on the server and is never logged.

The voice follows the language of the phrase (or an explicit ``lang``), not the
on-screen language. Ambiguous phrases fall back to ``X-Bill-Lang``.
"""

from __future__ import annotations

import logging
from collections import OrderedDict

import httpx

from app.config import env
from app.i18n import current_lang, normalize_lang
from app.langdetect import detect_lang

log = logging.getLogger("billbolo.tts")

_CACHE: OrderedDict[tuple[str, str], bytes] = OrderedDict()
_CACHE_MAX = 64

INSTRUCTIONS = {
    "en": "Speak as a warm, calm Indian shopkeeper. Indian English, friendly and clear, short and natural, never rushed.",
    "hinglish": "Speak as a warm kirana shopkeeper in Hinglish. Friendly, unhurried, and easy to follow.",
    "hi": "एक दुकानदार की तरह गर्मजोशी से बोलें। साफ, धीमी, स्वाभाविक हिंदी।",
}


def _remember(key: tuple[str, str], audio: bytes) -> bytes:
    _CACHE[key] = audio
    _CACHE.move_to_end(key)
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)
    return audio


def synthesize(text: str, lang: str | None = None) -> bytes:
    phrase = " ".join(text.split())
    if not phrase:
        raise RuntimeError("Nothing to say")
    phrase = phrase[:600]
    lang = normalize_lang(lang) or detect_lang(phrase, fallback=current_lang())
    key = (lang, phrase)
    cached = _CACHE.get(key)
    if cached is not None:
        _CACHE.move_to_end(key)
        return cached
    token = env("OPENAI_API_KEY")
    if not token:
        raise RuntimeError("Speech is not configured")
    model = env("TTS_MODEL", "gpt-4o-mini-tts")
    voice = env("TTS_VOICE", "nova")
    audio = _request(token, model, voice, phrase, INSTRUCTIONS.get(lang, INSTRUCTIONS["en"]))
    if audio is None and model != "tts-1":
        audio = _request(token, "tts-1", voice if voice in {"nova", "shimmer", "alloy", "echo", "fable", "onyx"} else "nova", phrase, None)
    if not audio:
        raise RuntimeError("Speech could not be made")
    return _remember(key, audio)


def _request(token: str, model: str, voice: str, phrase: str, instructions: str | None) -> bytes | None:
    body: dict[str, str] = {"model": model, "voice": voice, "input": phrase, "response_format": "mp3"}
    if instructions and model != "tts-1":
        body["instructions"] = instructions
    try:
        response = httpx.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
            timeout=20,
        )
    except httpx.HTTPError:
        log.warning("TTS request failed model=%s", model)
        return None
    if response.status_code >= 400:
        log.warning("TTS rejected model=%s status=%s", model, response.status_code)
        return None
    if not response.content:
        return None
    return response.content
