"""Which language one utterance was in.

Devanagari is Hindi. Roman text is Hinglish when it has Hindi words, and
English when it has English words. ``do`` is weak: it is the Hindi number 2,
and also the English auxiliary in “which item do you want”. A bare number,
“skip”, or a brand name with no other cue is ambiguous and keeps ``fallback``
(the on-screen language, or the last language understood on WhatsApp).
"""

from __future__ import annotations

import re

from app.i18n import normalize_lang

_DEV_LETTER = re.compile(r"[\u0900-\u0965\u0970-\u097F]")
_DEV_DIGIT = re.compile(r"[\u0966-\u096F]")
_LATIN = re.compile(r"[A-Za-z]+")

# Hindi in Roman script. Not product words the English examples also use (atta, kilo).
_STRONG = {
    "aadha",
    "aath",
    "aaya",
    "adha",
    "aur",
    "bhej",
    "bhejo",
    "bolo",
    "boliye",
    "chahiye",
    "chahie",
    "char",
    "chaar",
    "chhe",
    "cheez",
    "cheezein",
    "chini",
    "chawal",
    "chhod",
    "chhodo",
    "daal",
    "das",
    "dedh",
    "dena",
    "dhai",
    "dijiye",
    "diya",
    "dobara",
    "doodh",
    "dudh",
    "dono",
    "ek",
    "gaya",
    "grahak",
    "gyarah",
    "haan",
    "hai",
    "hain",
    "hata",
    "hatao",
    "ho",
    "hua",
    "huwa",
    "jod",
    "jodo",
    "ka",
    "kar",
    "karo",
    "karun",
    "kaun",
    "kaunsa",
    "kaunsi",
    "ke",
    "ki",
    "kijiye",
    "kitna",
    "kitne",
    "kitni",
    "ko",
    "koi",
    "kul",
    "kya",
    "maaf",
    "mein",
    "nahi",
    "nahin",
    "naam",
    "namak",
    "nau",
    "naya",
    "nikalo",
    "paanch",
    "panch",
    "par",
    "paune",
    "rehne",
    "rupaya",
    "rupaye",
    "saade",
    "saat",
    "sabun",
    "samaan",
    "samajh",
    "sava",
    "sawa",
    "se",
    "shuru",
    "taiyar",
    "teen",
    "wala",
    "wale",
    "wali",
}

# English auxiliary. Counts only when English words do not outnumber it.
_WEAK = {"do"}

_ENGLISH = {
    "a",
    "add",
    "added",
    "again",
    "an",
    "and",
    "bill",
    "catch",
    "customer",
    "discount",
    "dozen",
    "eight",
    "enter",
    "five",
    "for",
    "four",
    "half",
    "hello",
    "how",
    "item",
    "items",
    "its",
    "many",
    "milk",
    "name",
    "new",
    "nine",
    "no",
    "not",
    "of",
    "off",
    "one",
    "percent",
    "phone",
    "please",
    "rate",
    "remove",
    "removed",
    "rupee",
    "rupees",
    "saved",
    "send",
    "set",
    "seven",
    "share",
    "six",
    "soap",
    "sorry",
    "started",
    "ten",
    "the",
    "three",
    "to",
    "total",
    "two",
    "want",
    "what",
    "whats",
    "which",
    "with",
    "you",
}


def detect_lang(text: str, fallback: str | None = None) -> str:
    """``en``, ``hinglish``, or ``hi``. Ambiguous text returns ``fallback`` (default English)."""
    chosen = normalize_lang(fallback) or "en"
    raw = (text or "").strip()
    if not raw:
        return chosen
    dev_letters = len(_DEV_LETTER.findall(raw))
    latin = len(re.findall(r"[A-Za-z]", raw))
    if dev_letters >= 2:
        return "hi"
    if _DEV_DIGIT.search(raw) and latin == 0:
        return "hi"
    strong = 0
    weak = 0
    english = 0
    for token in _LATIN.findall(raw.lower()):
        if token in _STRONG:
            strong += 1
        elif token in _WEAK:
            weak += 1
        elif token in _ENGLISH:
            english += 1
    if strong:
        return "hinglish"
    if english and english >= weak:
        return "en"
    if weak:
        return "hinglish"
    return chosen
