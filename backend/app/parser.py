"""Deterministic parser for English, Hinglish and Hindi. No network, no prices."""

from __future__ import annotations

import re
from decimal import Decimal

from app.textnorm import for_parse

NUMBER_WORDS: dict[str, Decimal] = {
    "ek": Decimal(1),
    "ik": Decimal(1),
    "one": Decimal(1),
    "do": Decimal(2),
    "doh": Decimal(2),
    "two": Decimal(2),
    "teen": Decimal(3),
    "tin": Decimal(3),
    "three": Decimal(3),
    "char": Decimal(4),
    "chaar": Decimal(4),
    "four": Decimal(4),
    "paanch": Decimal(5),
    "panch": Decimal(5),
    "paach": Decimal(5),
    "five": Decimal(5),
    "chhe": Decimal(6),
    "cheh": Decimal(6),
    "chhah": Decimal(6),
    "che": Decimal(6),
    "six": Decimal(6),
    "saat": Decimal(7),
    "sat": Decimal(7),
    "seven": Decimal(7),
    "aath": Decimal(8),
    "aat": Decimal(8),
    "ath": Decimal(8),
    "eight": Decimal(8),
    "nau": Decimal(9),
    "nao": Decimal(9),
    "nine": Decimal(9),
    "das": Decimal(10),
    "dus": Decimal(10),
    "ten": Decimal(10),
    "gyarah": Decimal(11),
    "gyara": Decimal(11),
    "eleven": Decimal(11),
    "barah": Decimal(12),
    "bara": Decimal(12),
    "twelve": Decimal(12),
    "terah": Decimal(13),
    "chaudah": Decimal(14),
    "pandrah": Decimal(15),
    "pandra": Decimal(15),
    "solah": Decimal(16),
    "satrah": Decimal(17),
    "atharah": Decimal(18),
    "unnis": Decimal(19),
    "bees": Decimal(20),
    "thirteen": Decimal(13),
    "fourteen": Decimal(14),
    "fifteen": Decimal(15),
    "sixteen": Decimal(16),
    "seventeen": Decimal(17),
    "eighteen": Decimal(18),
    "nineteen": Decimal(19),
    "twenty": Decimal(20),
    "a": Decimal(1),
    "an": Decimal(1),
    "single": Decimal(1),
    "couple": Decimal(2),
    "aadha": Decimal("0.5"),
    "adha": Decimal("0.5"),
    "aada": Decimal("0.5"),
    "half": Decimal("0.5"),
    "dedh": Decimal("1.5"),
    "derh": Decimal("1.5"),
    "dhedh": Decimal("1.5"),
    "dhai": Decimal("2.5"),
    "dhay": Decimal("2.5"),
    "dhaai": Decimal("2.5"),
}

UNIT_MAP: dict[str, str] = {
    "kilo": "kg",
    "kilos": "kg",
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "gram": "g",
    "grams": "g",
    "gm": "g",
    "g": "g",
    "litre": "l",
    "litres": "l",
    "liter": "l",
    "liters": "l",
    "ltr": "l",
    "l": "l",
    "ml": "ml",
    "millilitre": "ml",
    "packet": "packet",
    "packets": "packet",
    "pack": "packet",
    "packs": "packet",
    "pkt": "packet",
    "pouch": "packet",
    "pouches": "packet",
    "piece": "piece",
    "pieces": "piece",
    "pc": "piece",
    "pcs": "piece",
    "darjan": "dozen",
    "dozen": "dozen",
    "bottle": "piece",
    "bottles": "piece",
    "cup": "piece",
    "cups": "piece",
}

# Single-letter units are only units when they follow a number ("500 g"),
# so "Parle-G" keeps its G.
SHORT_UNITS = {"g", "l"}

SAWA = {"sawa", "sauva", "savva"}
SAADE = {"saade", "sade", "saadhe", "sadhe"}
PAUNE = {"paune", "pauneh"}

FILLER_RE = re.compile(
    r"\b(i want|i need|i d like|i would like|give me|can i have|can i get|add|also|some|more|"
    r"mujhe|mujhko|humko|humein|chahiye|chaiye|please|pls|ji|bhaiya|bhai|"
    r"dena|lena|lelo|bas|sirf|de do|dedo|kar do|kardo|kar de|karde)\b"
)

QUERY_RE = re.compile(
    r"\b(kitna hua|kitna huva|kitna huaa|kitne ka hua|kitne ki|total kya|total bata|"
    r"bill kitna|kul kitna|kitna bana|kitna pada|how much|what is the total|"
    r"whats the total|what s the total|how much is it|how much now|total please|tell me the total|"
    r"kitna hai)\b"
)
SHARE_RE = re.compile(
    r"\b(bill bhejo|bill bhej do|bill bhej|whatsapp|whats app|share karo|"
    r"share the bill|bill share|send bill|send the bill|send it|share bill|bill send|"
    r"send on whatsapp|print bill)\b"
)
CLEAR_RE = re.compile(
    r"\b(naya bill|new bill|clear bill|reset|sab hatao|bill khatam|start over)\b"
)
REMOVE_RE = re.compile(
    r"\b(hatao|hata do|hatado|hata de|nikaal do|nikal do|nikaalo|nikalo|remove|delete|take out|"
    r"cancel|drop)\b"
)
UPDATE_RE = re.compile(r"^(nahi|nahin|nai|galat|sorry|no|nope|actually|wait)\b")
CHANGE_RE = re.compile(r"\b(badal do|badal|change kar|ki jagah|make it|make that|make|change it to|change to|change|instead)\b")

# Small talk and off-topic requests. A chunk like this is not an item.
CHATTER_RE = re.compile(
    r"\b(hello|hellow|hi|hey|hii|namaste|namaskar|good morning|good evening|good night|thank you|thanks|"
    r"shukriya|dhanyavad|dhanyawad|how are you|kaise ho|kya haal|weather|mausam|temperature|news|cricket|"
    r"score|joke|song|gaana|music|movie|what time|time kya|kitne baje|who are you|tum kaun|aap kaun|"
    r"your name|tumhara naam|ok|okay|theek hai|haan|yes|test|testing|mic check)\b"
)

EDGE_WORDS = {"of", "the", "a", "an", "ka", "ki", "ke", "wala", "wali", "wale", "to", "it", "please", "more"}


def canonical_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    key = unit.strip().lower()
    if not key:
        return None
    return UNIT_MAP.get(key, key if key in {"kg", "g", "l", "ml", "packet", "piece", "dozen"} else None)


def convert_qty(qty: Decimal, spoken_unit: str | None, item_unit: str) -> tuple[Decimal, str]:
    su = canonical_unit(spoken_unit) if spoken_unit else None
    iu = canonical_unit(item_unit) or item_unit
    if su == "g" and iu == "kg":
        return qty / Decimal(1000), iu
    if su == "ml" and iu == "l":
        return qty / Decimal(1000), iu
    if su == "dozen" and iu == "piece":
        return qty * Decimal(12), iu
    return qty, iu


def _number_value(token: str) -> Decimal | None:
    if re.fullmatch(r"\d+(?:\.\d+)?", token):
        return Decimal(token)
    return NUMBER_WORDS.get(token)


def detect_action(text: str) -> str:
    roman = for_parse(text)
    if QUERY_RE.search(roman):
        return "query"
    if SHARE_RE.search(roman):
        return "share"
    if CLEAR_RE.search(roman):
        return "clear"
    has_remove = REMOVE_RE.search(roman) is not None
    starts_update = UPDATE_RE.match(roman) is not None
    has_change = CHANGE_RE.search(roman) is not None
    if has_remove and not starts_update:
        return "remove"
    if starts_update or has_change:
        return "update"
    return "add"


def _strip_action(original: str, action: str) -> str:
    text = original.strip()
    if action == "update":
        text = re.sub(
            r"^\s*((nahi|nahin|nai|galat|sorry|no|nope|actually|wait|नहीं|नही)\s*,?\s*)+",
            "",
            text,
            count=1,
            flags=re.I,
        )
        text = re.sub(
            r"\b(badal do|badal|change kar|ki jagah|make it|make that|make|change it to|change to|change|"
            r"instead|it should be|should be)\b",
            " ",
            text,
            flags=re.I,
        )
    if action == "remove":
        text = re.sub(
            r"(\b(hatao|hata do|hatado|hata de|nikaal do|nikal do|nikaalo|nikalo|remove|delete|take out|cancel|drop)\b|हटाओ|हटा दो|निकालो)",
            " ",
            text,
            flags=re.I,
        )
    text = re.sub(r"^\s*(aur|and|plus|also|add|और)\s+", "", text, count=1, flags=re.I)
    return text.strip(" ,")


def split_chunks(text: str) -> list[str]:
    # "one and a half kilo" is a quantity, not two items.
    text = re.sub(
        r"\b([a-z0-9.]+)\s+and\s+(?:a\s+)?half\b",
        lambda m: f"saade {m.group(1)}" if _number_value(m.group(1).lower()) is not None else m.group(0),
        text,
        flags=re.I,
    )
    text = re.sub(r"\s*(?:,|&|\||।)\s*", " | ", text)
    text = re.sub(r"\s+aur\s+", " | ", text, flags=re.I)
    text = re.sub(r"\s+and\s+", " | ", text, flags=re.I)
    text = re.sub(r"\s+plus\s+", " | ", text, flags=re.I)
    text = text.replace(" और ", " | ")
    parts = [part.strip(" ,") for part in text.split("|")]
    return [part for part in parts if part]


_QTY_STARTERS = {"aadha", "adha", "aada", "half", "dedh", "derh", "dhedh", "dhai", "dhay", "dhaai"}


def _starts_qty(token: str) -> bool:
    if _number_value(token) is not None or token in _QTY_STARTERS:
        return True
    if token in SAWA or token in SAADE or token in PAUNE:
        return True
    glued = re.fullmatch(r"(\d+(?:\.\d+)?)([a-z]+)", token)
    return bool(glued and glued.group(2) in UNIT_MAP)


def split_runon(chunk: str) -> list[str]:
    """Speech-to-text often drops commas: "two kilo atta one parle g three amul milk".
    Split before a new quantity when the current piece already has its own quantity
    and an item name. Conservative: "atta 2 kilo" stays one piece."""
    roman = re.sub(r"\s+", " ", FILLER_RE.sub(" ", for_parse(chunk))).strip()
    tokens = roman.split()
    if len(tokens) < 4:
        return [chunk]
    pieces: list[list[str]] = [[]]
    has_qty = has_name = False
    prev_qty = False
    for token in tokens:
        starter = _starts_qty(token)
        if starter and has_qty and has_name and not prev_qty:
            pieces.append([])
            has_qty = has_name = False
        pieces[-1].append(token)
        if starter:
            has_qty = True
            prev_qty = True
        elif token in UNIT_MAP and prev_qty:
            prev_qty = True
        elif token in {"hundred", "sau"} and prev_qty:
            prev_qty = True
        else:
            if token not in EDGE_WORDS:
                has_name = True
            prev_qty = False
    if len(pieces) == 1:
        return [chunk]
    return [" ".join(piece) for piece in pieces if piece]


def _cleanup_name(tokens: list[str]) -> str:
    while tokens and tokens[0] in EDGE_WORDS:
        tokens.pop(0)
    while tokens and tokens[-1] in EDGE_WORDS:
        tokens.pop()
    return " ".join(tokens).strip()


def parse_chunk(original_chunk: str) -> dict | None:
    heard = original_chunk.strip(" ,")
    roman = FILLER_RE.sub(" ", for_parse(heard))
    roman = re.sub(r"\s+", " ", roman).strip()
    if not roman:
        return None
    tokens = roman.split()
    qty: Decimal | None = None
    unit: str | None = None
    name_tokens: list[str] = []
    prev_was_number = False
    i = 0
    while i < len(tokens):
        token = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        nxt_num = _number_value(nxt) if nxt else None
        if token in SAWA and nxt_num is not None and qty is None:
            qty = nxt_num + Decimal("0.25")
            prev_was_number = True
            i += 2
            continue
        if token in SAADE and nxt_num is not None and qty is None:
            qty = nxt_num + Decimal("0.5")
            prev_was_number = True
            i += 2
            continue
        if token in PAUNE and nxt_num is not None and qty is None:
            qty = nxt_num - Decimal("0.25")
            prev_was_number = True
            i += 2
            continue
        if token in SAWA and qty is None:
            qty = Decimal("1.25")
            prev_was_number = True
            i += 1
            continue
        if token in {"aadha", "adha", "aada", "half"} and qty is None:
            qty = Decimal("0.5")
            prev_was_number = True
            i += 1
            continue
        if token in {"dedh", "derh", "dhedh"} and qty is None:
            qty = Decimal("1.5")
            prev_was_number = True
            i += 1
            continue
        if token in {"dhai", "dhay", "dhaai"} and qty is None:
            qty = Decimal("2.5")
            prev_was_number = True
            i += 1
            continue
        if token in {"hundred", "sau"} and qty is not None and prev_was_number:
            qty = qty * Decimal(100)
            i += 1
            continue
        glued = re.fullmatch(r"(\d+(?:\.\d+)?)([a-z]+)", token)
        if glued and glued.group(2) in UNIT_MAP and qty is None:
            qty = Decimal(glued.group(1))
            unit = UNIT_MAP[glued.group(2)]
            prev_was_number = True
            i += 1
            continue
        number = _number_value(token)
        if number is not None and qty is None:
            qty = number
            prev_was_number = True
            i += 1
            continue
        if token in UNIT_MAP:
            if token in SHORT_UNITS and not prev_was_number:
                name_tokens.append(token)
                prev_was_number = False
                i += 1
                continue
            unit = UNIT_MAP[token]
            prev_was_number = False
            i += 1
            continue
        name_tokens.append(token)
        prev_was_number = False
        i += 1
    name = _cleanup_name(name_tokens)
    if not name:
        if qty is not None:
            # A quantity with no item ("do kilo", "two"): ask which item.
            return {"name": "", "qty": qty, "unit": unit, "heard": heard, "qty_given": True}
        return None
    qty_given = qty is not None
    if qty is None:
        qty = Decimal(1)
    return {"name": name, "qty": qty, "unit": unit, "heard": heard, "qty_given": qty_given}


def parse_discount(text: str) -> dict | None:
    """A bill-level discount, said on its own. A sale with a unit is left to the item parser."""
    prepared = (text or "").replace("%", " percent ").replace("％", " percent ")
    roman = for_parse(prepared)
    if not roman or not re.search(r"\b(discount|chhoot|chhut|chhhoot|off)\b", roman):
        return None
    if re.search(r"\b(kilo|kg|gram|litre|liter|packet|piece|darjan|dozen)\b", roman):
        return None
    if re.search(r"\b(hatao|hata do|hatado|remove|delete|mat|no discount|zero discount)\b", roman):
        return {"action": "discount", "discount": {"kind": "", "value": "0"}, "items": []}

    def amount_of(token: str) -> str | None:
        if re.fullmatch(r"\d+(?:\.\d+)?", token):
            return token
        number = NUMBER_WORDS.get(token)
        if number is None:
            return None
        rendered = format(number, "f")
        if "." in rendered:
            rendered = rendered.rstrip("0").rstrip(".")
        return rendered or None

    percent = re.search(r"\b(?P<num>\d+(?:\.\d+)?|[a-z]+)\s+(?:percent|pratishat|percentage)\b", roman)
    if percent:
        value = amount_of(percent.group("num"))
        if value is not None:
            return {"action": "discount", "discount": {"kind": "percent", "value": value}, "items": []}
    flat = re.search(r"\b(?P<num>\d+(?:\.\d+)?|[a-z]+)\s+(?:rupaye|rupay|rupee|rupees|rs|rupye)\b", roman)
    if flat:
        value = amount_of(flat.group("num"))
        if value is not None:
            return {"action": "discount", "discount": {"kind": "flat", "value": value}, "items": []}
    return None


def parse_customer(text: str) -> dict | None:
    """A customer detail, when the utterance is clearly about the buyer and not a sale.

    Returns an action of ``customer`` or None. A quantity with a unit stays a sale,
    so "two kilo atta" is never captured here.
    """
    original = (text or "").strip()
    roman = for_parse(original)
    if not roman:
        return None
    if re.search(r"\b(kilo|kg|gram|litre|liter|packet|piece|darjan|dozen)\b", roman):
        return None
    marked = bool(
        re.search(r"\b(customer|grahak|graahak|gstin)\b", roman)
        or re.search(r"\bgst\s+(number|no|num)\b", roman)
        or re.search(r"\b(phone|mobile|fon|mobail)\b", roman)
    )
    if not marked:
        return None

    fields: dict[str, str] = {}
    working = roman
    gst = re.search(r"\b(\d{2}[a-z]{5}\d{4}[a-z][0-9a-z]z[0-9a-z])\b", working)
    if gst and re.search(r"\bgst", working):
        fields["gstin"] = gst.group(1).upper()
        working = working.replace(gst.group(1), " ")

    phone = re.search(r"(?:\+?91\s*)?([6-9]\d{9})\b", working)
    if phone and re.search(r"\b(phone|mobile|fon|mobail|number|nambar|customer|grahak|graahak)\b", working):
        fields["phone"] = phone.group(1)

    name = _customer_name(original)
    if name:
        fields["name"] = name

    state, invalid_state = _customer_state(original, working)
    if state:
        fields["state"] = state

    if not fields and not invalid_state:
        return None
    out: dict = {"action": "customer", "customer": fields, "items": []}
    if invalid_state:
        out["state_invalid"] = True
    return out


def _customer_name(original: str) -> str | None:
    """Keep the name in the script it was spoken in."""
    match = re.search(
        r"(?:customer|grahak|graahak|ग्राहक)\s+(?:का\s*|की\s*|के\s*|ka\s+|ki\s+|ke\s+)?(?:name|naam|नाम)\s+(?:hai\s+|है\s+)?(.+)",
        original,
        flags=re.I,
    )
    if not match:
        return None
    chunk = re.split(
        r"(?:phone|mobile|fon|mobail|number|nambar|gstin|gst|state|rajya|फ़ोन|फोन|राज्य|स्टेट)\b",
        match.group(1),
        maxsplit=1,
        flags=re.I,
    )[0]
    words: list[str] = []
    for word in chunk.split():
        if word.isupper() or word.islower():
            words.append(word[:1].upper() + word[1:].lower())
        else:
            words.append(word)
    cleaned = " ".join(words).strip(" ,.")
    return cleaned[:160] or None


def _customer_state(original: str, roman: str) -> tuple[str | None, bool]:
    from app.states import ALIASES, STATES, match_state

    mentioned = bool(re.search(r"\b(state|rajya|rajy)\b", roman) or "राज्य" in original)
    if not mentioned:
        return None, False
    captured = re.search(r"\b(?:state|rajya|rajy)\s+(?:hai\s+)?([a-z][a-z ]*)", roman)
    if captured:
        chunk = re.split(r"\b(?:phone|mobile|fon|mobail|number|nambar|gstin|gst|naam|name)\b", captured.group(1))[0]
        found = match_state(chunk)
        if found:
            return found, False
    hay = original.lower()
    for alias, label in sorted(ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        if alias.lower() in hay:
            return label, False
    for label in sorted(STATES, key=len, reverse=True):
        if label.lower() in hay or label.lower() in roman:
            return label, False
    return None, True


def parse(text: str) -> dict:
    raw = (text or "").strip()
    if not raw:
        return {"action": "add", "items": []}
    discount = parse_discount(raw)
    if discount:
        return discount
    customer = parse_customer(raw)
    if customer:
        return customer
    action = detect_action(raw)
    if action in {"query", "share", "clear"}:
        return {"action": action, "items": []}
    body = _strip_action(raw, action)
    items = []
    chatter = False
    for chunk in (piece for part in split_chunks(body) for piece in split_runon(part)):
        parsed = parse_chunk(chunk)
        if not parsed:
            continue
        if not parsed["unit"] and CHATTER_RE.search(for_parse(chunk)):
            chatter = True
            continue
        items.append(parsed)
    out = {"action": action, "items": items}
    if chatter:
        out["chatter"] = True
    return out
