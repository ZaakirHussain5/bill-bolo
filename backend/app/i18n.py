"""Reply language: English (default), Hinglish, or Hindi (Devanagari).

The parser accepts all three; this only changes what the app says back.
The client sends ``X-Bill-Lang`` (or ``?lang=``); otherwise ``APP_LANGUAGE`` wins.
"""

from __future__ import annotations

from contextvars import ContextVar

LANGUAGES = ("en", "hinglish", "hi")

_ALIASES = {
    "en": "en",
    "en-in": "en",
    "english": "en",
    "hinglish": "hinglish",
    "hi-latn": "hinglish",
    "hi": "hi",
    "hi-in": "hi",
    "hindi": "hi",
}

_current: ContextVar[str | None] = ContextVar("bill_lang", default=None)


def normalize_lang(value: str | None) -> str | None:
    if not value:
        return None
    return _ALIASES.get(value.strip().lower())


def default_lang() -> str:
    from app.config import app_language

    return app_language()


def current_lang() -> str:
    return _current.get() or default_lang()


def set_lang(value: str | None):
    return _current.set(normalize_lang(value))


def reset_lang(token) -> None:
    _current.reset(token)


MESSAGES: dict[str, dict[str, str]] = {
    "total": {"en": "Total {n} rupees", "hinglish": "Kul {n} rupaye", "hi": "कुल {n} रुपये"},
    "total_label": {"en": "Total", "hinglish": "Kul", "hi": "कुल"},
    "share": {"en": "Bill is ready", "hinglish": "Bill taiyar hai", "hi": "बिल तैयार है"},
    "clear": {"en": "New bill started", "hinglish": "Naya bill shuru", "hi": "नया बिल शुरू"},
    "which": {"en": "Which one?", "hinglish": "Kaunsa wala?", "hi": "कौन सा वाला?"},
    "updated": {"en": "{name} set to {qty}", "hinglish": "{name} {qty} kar diya", "hi": "{name} {qty} कर दिया"},
    "removed": {"en": "Removed {name}", "hinglish": "{name} hata diya", "hi": "{name} हटा दिया"},
    "unknown": {
        "en": "{name} is not in the catalogue",
        "hinglish": "{name} catalogue mein nahi hai",
        "hi": "{name} कैटलॉग में नहीं है",
    },
    "added_1": {"en": "Added one item", "hinglish": "Ek cheez jod di", "hi": "एक चीज़ जोड़ दी"},
    "added_n": {"en": "Added {n} items", "hinglish": "{word} jod di", "hi": "{n} चीज़ें जोड़ दीं"},
    "didnt_get": {
        "en": "Sorry, I didn't catch that. Please say it again.",
        "hinglish": "Samajh nahi aaya. Dobara boliye.",
        "hi": "समझ नहीं आया। दोबारा बोलिए।",
    },
}

_HINGLISH_COUNTS = {2: "Do cheezein", 3: "Teen cheezein", 4: "Char cheezein"}


def t(key: str, lang: str | None = None, **kwargs) -> str:
    lang = lang or current_lang()
    table = MESSAGES[key]
    template = table.get(lang) or table["en"]
    if key == "added_n" and lang == "hinglish":
        n = int(kwargs.get("n", 0))
        kwargs["word"] = _HINGLISH_COUNTS.get(n, f"{n} cheezein")
    return template.format(**kwargs)
