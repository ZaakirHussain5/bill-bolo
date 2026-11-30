"""Romanise Hinglish and Devanagari so parsing and matching share one form."""

from __future__ import annotations

import re

DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Whole tokens only. Longer keys are applied by exact token match.
PHRASES: dict[str, str] = {
    "आधा": "aadha",
    "आधी": "aadha",
    "सवा": "sawa",
    "डेढ़": "dedh",
    "ढाई": "dhai",
    "पौने": "paune",
    "साढ़े": "saade",
    "एक": "ek",
    "दो": "do",
    "तीन": "teen",
    "चार": "char",
    "पाँच": "paanch",
    "पांच": "paanch",
    "छह": "chhe",
    "सात": "saat",
    "आठ": "aath",
    "नौ": "nau",
    "दस": "das",
    "किलो": "kilo",
    "ग्राम": "gram",
    "लीटर": "litre",
    "पैकेट": "packet",
    "दर्जन": "darjan",
    "आटा": "atta",
    "दूध": "doodh",
    "चीनी": "chini",
    "साबुन": "sabun",
    "अंडे": "ande",
    "अंडा": "anda",
    "अण्डे": "ande",
    "और": "aur",
    "नहीं": "nahi",
    "हटाओ": "hatao",
    "कितना": "kitna",
    "हुआ": "hua",
    "हुवा": "hua",
    "बिल": "bill",
    "भेजो": "bhejo",
    "अमूल": "amul",
    "मैगी": "maggi",
    "लाइफबॉय": "lifebuoy",
}

VOWELS = {
    "अ": "a",
    "आ": "a",
    "इ": "i",
    "ई": "i",
    "उ": "u",
    "ऊ": "u",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
    "ऋ": "ri",
    "ऑ": "o",
}
MATRAS = {
    "ा": "a",
    "ि": "i",
    "ी": "i",
    "ु": "u",
    "ू": "u",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
    "ृ": "ri",
    "ॉ": "o",
    "ं": "n",
    "ँ": "n",
    "ः": "",
    "्": "",
}
CONS = {
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "ङ": "n",
    "च": "ch",
    "छ": "chh",
    "ज": "j",
    "झ": "jh",
    "ञ": "n",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "प": "p",
    "फ": "f",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ल": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
    "क़": "q",
    "फ़": "f",
    "ज़": "z",
    "ड़": "d",
    "ढ़": "dh",
    "ळ": "l",
}


def transliterate(text: str) -> str:
    """Best-effort Devanagari to Latin. Inherent schwa is dropped at word end."""
    out: list[str] = []
    chars = list(text)
    i = 0
    n = len(chars)
    while i < n:
        ch = chars[i]
        if ch in VOWELS:
            out.append(VOWELS[ch])
            i += 1
            continue
        if ch in CONS:
            nxt = chars[i + 1] if i + 1 < n else ""
            if nxt == "्":
                out.append(CONS[ch])
                i += 2
                continue
            if nxt in MATRAS:
                out.append(CONS[ch] + MATRAS[nxt])
                i += 2
                if i < n and chars[i] in ("ं", "ँ"):
                    out.append("n")
                    i += 1
                continue
            end = nxt == "" or not ("\u0900" <= nxt <= "\u097F")
            out.append(CONS[ch] if end else CONS[ch] + "a")
            i += 1
            continue
        if ch in MATRAS:
            if MATRAS[ch]:
                out.append(MATRAS[ch])
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def romanize(text: str) -> str:
    text = (text or "").translate(DEV_DIGITS)
    parts = re.split(r"(\s+)", text)
    text = "".join(PHRASES.get(part, part) for part in parts)
    return transliterate(text)


def for_parse(text: str) -> str:
    """Lowercase Latin string for the rule parser. Keeps decimal points."""
    text = romanize(text).lower()
    text = re.sub(r"(?<=\d)\.(?=\d)", "∯", text)
    text = text.replace("-", " ")
    text = re.sub(r"[^a-z0-9\s∯]", " ", text)
    text = text.replace("∯", ".")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize(text: str) -> str:
    """Matching key: roman, lower, punctuation and hyphens removed."""
    return for_parse(text)


def compact(text: str) -> str:
    return normalize(text).replace(" ", "")
