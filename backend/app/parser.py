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
PAUNE = {"paune", "pauneh", "pauna", "paun"}
# "pav kilo chai patti": a pav is a quarter of a kilo or litre. Only before a unit,
# so "pav bhaji" and the bread pav are left alone.
PAV = {"pav", "paav", "pao", "paau"}
PAV_UNITS = {"kilo", "kilos", "kg", "kgs", "kilogram", "litre", "litres", "liter", "liters", "ltr"}

FILLER_RE = re.compile(
    r"\b(i want|i need|i d like|i would like|give me|can i have|can i get|add|also|some|more|"
    r"daalo|daal do|daal de|dal do|dalo|jod do|jodo|jod de|joda do|joda de|joda|include|"
    r"mujhe|mujhko|humko|humein|chahiye|chaiye|please|pls|ji|bhaiya|bhai|"
    r"dena|lena|lelo|bas|sirf|only|de do|dedo|kar do|kardo|kar de|karde|kar dijiye|kar dijie|"
    r"um|umm|uh|uhh|hmm|erm|matlab|haan|acha|accha|achha|achcha|arre|arey|yaar|"
    r"ok|okay|yes|theek hai|i mean|you know)\b"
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
SET_RE = re.compile(r"\b(kar do|kardo|kar de|karde|kar dijiye|kar dijie|set it to|set to)\b")
ADD_VERB_RE = re.compile(r"\b(add|jod do|jodo|jod de|joda do|joda de|daal do|daalo|dal do|include)\b")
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
    if not has_change and SET_RE.search(roman) and not ADD_VERB_RE.search(roman):
        has_change = True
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
    in_price: set[int] = set()
    span_start: set[int] = set()
    for start, end in price_spans(tokens):
        in_price.update(range(start, end))
        span_start.add(start)
    has_price = False
    after_price = False
    price_after_name = False
    for index, token in enumerate(tokens):
        if index in in_price:
            if index in span_start:
                # A second price in one piece starts the next item: "100 ka atta 50 ka doodh".
                if has_price and has_name:
                    pieces.append([])
                    has_qty = has_name = has_price = False
                    prev_qty = False
                price_after_name = has_name
                has_price = True
            pieces[-1].append(token)
            after_price = True
            prev_qty = False
            continue
        starter = _starts_qty(token) or (token in PAV and index + 1 < len(tokens) and tokens[index + 1] in PAV_UNITS)
        if after_price and price_after_name and not starter and token not in EDGE_WORDS and has_price:
            # "maggi 14 ka doodh 30 ka": a name after a trailing price is the next item.
            pieces.append([])
            has_qty = has_name = has_price = False
            prev_qty = False
            price_after_name = False
        after_price = False
        if starter and has_qty and has_name and not prev_qty:
            pieces.append([])
            has_qty = has_name = has_price = False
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



CURRENCY_WORDS = {"rupaye", "rupay", "rupee", "rupees", "rs", "rupiya", "rupiye", "rupaiye", "rupye", "rupaya", "inr"}
RATE_LEAD = {"at", "rate", "bhav", "bhaav", "bhaw", "price", "daam", "dam"}
TOTAL_LEAD = {"for", "total"}
LEAD_GLUE = {"to", "hai", "is", "of", "ho", "set"}
PER_WORDS = {"per", "prati", "har"}
KA_WORDS = {"ka", "ki", "ke"}
WALA_WORDS = {"wala", "wali", "wale"}
_PRICE_WORDS = {
    word: value
    for word, value in {**NUMBER_WORDS}.items()
    if value >= 1 and value == value.to_integral() and word not in {"a", "an", "single", "couple"}
}
_PRICE_WORDS.update(
    {
        "pachchis": Decimal(25), "pachis": Decimal(25), "pachees": Decimal(25), "tees": Decimal(30), "thirty": Decimal(30),
        "chalis": Decimal(40), "chaalis": Decimal(40), "forty": Decimal(40), "pachas": Decimal(50), "pachaas": Decimal(50),
        "fifty": Decimal(50), "sixty": Decimal(60), "sattar": Decimal(70), "seventy": Decimal(70), "assi": Decimal(80),
        "eighty": Decimal(80), "nabbe": Decimal(90), "ninety": Decimal(90), "sau": Decimal(100), "hundred": Decimal(100),
        "paintalis": Decimal(45), "pentalis": Decimal(45), "paintalees": Decimal(45), "fortyfive": Decimal(45),
        "ikkis": Decimal(21), "baees": Decimal(22), "teis": Decimal(23), "chaubis": Decimal(24),
        "chhabbis": Decimal(26), "sattais": Decimal(27), "atthais": Decimal(28), "untees": Decimal(29),
        "iktees": Decimal(31), "battis": Decimal(32), "paintis": Decimal(35), "chhattis": Decimal(36),
        "saintees": Decimal(37), "adtis": Decimal(38), "untalis": Decimal(39),
        "iktalis": Decimal(41), "bayalis": Decimal(42), "chavalis": Decimal(44),
        "chhiyalis": Decimal(46), "saintalis": Decimal(47), "adtalis": Decimal(48), "unchas": Decimal(49),
    }
)
_HUNDREDS = {"sau", "hundred"}
_THOUSANDS = {"hazaar", "hazar", "thousand"}
_RATE_TAIL_NOISE = ({"ke", "ki"}, {"hisaab", "hisab", "hisaabse"}, {"se"})


def _price_number(tokens: list[str], i: int) -> tuple[Decimal, int] | None:
    """A rupee amount at tokens[i]: 30, 12.5, "pachas", "do sau", "dedh sau", "ek hazaar"."""
    if i >= len(tokens):
        return None
    token = tokens[i]
    nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
    if re.fullmatch(r"\d+(?:\.\d+)?", token):
        value = Decimal(token)
        if nxt in _THOUSANDS:
            return value * 1000, i + 2
        return value, i + 1
    if token in {"dedh", "derh", "dhedh"} and nxt in _HUNDREDS | _THOUSANDS:
        return Decimal("1.5") * (100 if nxt in _HUNDREDS else 1000), i + 2
    if token in {"dhai", "dhay", "dhaai"} and nxt in _HUNDREDS | _THOUSANDS:
        return Decimal("2.5") * (100 if nxt in _HUNDREDS else 1000), i + 2
    value = _PRICE_WORDS.get(token)
    if value is None:
        return None
    if token not in _HUNDREDS and nxt in _HUNDREDS:
        return value * 100, i + 2
    if nxt in _THOUSANDS:
        return value * 1000, i + 2
    return value, i + 1


def _match_price(tokens: list[str], i: int) -> tuple[int, dict] | None:
    """A price expression starting at tokens[i]. Returns (end, info) or None.

    kind "rate":  a per-unit rate. "milk at 30", "doodh 30 rupaye", "40 wala", "45 rupaye kilo".
    kind "ka":    "100 ka atta", "maggi 14 ka". Billing decides: loose goods (kg, litre) read it
                  as rupees' worth, packed goods (packet, piece) as the pack price.
    kind "total": "2 milk for 60 rupees", "100 rupees worth of atta": the line total.
    """
    n = len(tokens)
    j = i
    kind: str | None = None
    token = tokens[j]
    if token in RATE_LEAD:
        kind = "rate"
        j += 1
    elif token in TOTAL_LEAD:
        kind = "total"
        j += 1
    if kind:
        while j < n and tokens[j] in LEAD_GLUE:
            j += 1
    cur_before = j < n and tokens[j] in CURRENCY_WORDS
    if cur_before:
        j += 1
    found = _price_number(tokens, j)
    if found is None:
        return None
    value, j = found
    cur_after = j < n and tokens[j] in CURRENCY_WORDS
    if cur_after:
        j += 1
    currency = cur_before or cur_after
    nxt = tokens[j] if j < n else ""
    unit: str | None = None
    explicit = kind
    if (
        nxt in PER_WORDS
        and j + 2 < n
        and re.fullmatch(r"\d+(?:\.\d+)?", tokens[j + 1])
        and tokens[j + 2] in UNIT_MAP
        and Decimal(tokens[j + 1]) > 0
    ):
        # "4 rupaye per 100 gram": the rate for one unit is value / 100.
        value = value / Decimal(tokens[j + 1])
        unit = UNIT_MAP[tokens[j + 2]]
        kind, j = "rate", j + 3
    elif nxt in PER_WORDS and j + 1 < n and (tokens[j + 1] in UNIT_MAP or tokens[j + 1] in {"ek", "one"}):
        k = j + 1
        if tokens[k] in {"ek", "one"} and k + 1 < n and tokens[k + 1] in UNIT_MAP:
            k += 1
        unit = UNIT_MAP.get(tokens[k])
        if unit is None:
            return None
        kind, j = "rate", k + 1
    elif nxt in KA_WORDS and currency and j + 1 < n and tokens[j + 1] in UNIT_MAP and tokens[j + 1] not in SHORT_UNITS:
        unit = UNIT_MAP[tokens[j + 1]]
        kind, j = "rate", j + 2
    elif nxt in KA_WORDS:
        kind, j = explicit or "ka", j + 1
    elif nxt in WALA_WORDS:
        kind, j = "rate", j + 1
    elif nxt in UNIT_MAP and nxt not in SHORT_UNITS and currency:
        unit = UNIT_MAP[nxt]
        kind, j = "rate", j + 1
    elif nxt in {"ek", "one"} and currency and j + 1 < n and tokens[j + 1] in UNIT_MAP:
        unit = UNIT_MAP[tokens[j + 1]]
        kind, j = "rate", j + 2
    elif nxt == "worth":
        kind, j = "total", j + 1
        if j < n and tokens[j] == "of":
            j += 1
    elif kind:
        if nxt in UNIT_MAP and not currency:
            return None  # "for 2 kilo": a quantity, not a price
    elif currency:
        kind = "rate"
    else:
        return None
    # "40 ka rate", "30 rupaye bhav"
    if j < n and tokens[j] in RATE_LEAD - {"at"}:
        j += 1
    # "... ke hisaab se"
    k = j
    for group in _RATE_TAIL_NOISE:
        if k < n and tokens[k] in group:
            k += 1
        else:
            break
    else:
        j = k
    return j, {"kind": kind, "value": value, "unit": unit}


def extract_price(tokens: list[str]) -> tuple[list[str], dict | None]:
    """Cut the first spoken price out of a chunk. Returns (remaining tokens, info or None)."""
    for i in range(len(tokens)):
        found = _match_price(tokens, i)
        if found is not None:
            end, info = found
            return tokens[:i] + tokens[end:], info
    return tokens, None


def price_spans(tokens: list[str]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(tokens):
        found = _match_price(tokens, i)
        if found is not None:
            spans.append((i, found[0]))
            i = found[0]
        else:
            i += 1
    return spans


# Words that start a "change the quantity of X" command. They are never part of a product name.
NAME_LEAD_WORDS = {
    "quantity", "qty", "quantiti", "kvantiti", "kwantiti", "matra", "matraa", "maatra", "miqdar", "miqdaar", "tadad",
    "change", "update", "set", "modify", "edit", "adjust",
}


def strip_command_words(name: str) -> tuple[str, bool]:
    """Drop "quantity of", "change", "set", "update" and friends from the front of a product name."""
    tokens = name.split()
    stripped = False
    while tokens and (tokens[0].lower() in NAME_LEAD_WORDS or (stripped and tokens[0].lower() in EDGE_WORDS)):
        tokens.pop(0)
        stripped = True
    return " ".join(tokens), stripped


def _cleanup_name(tokens: list[str]) -> str:
    while tokens and (tokens[0] in EDGE_WORDS or tokens[0] in NAME_LEAD_WORDS):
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
    tokens, price = extract_price(roman.split())
    qty: Decimal | None = None
    unit: str | None = None
    name_tokens: list[str] = []
    prev_was_number = False
    i = 0
    while i < len(tokens):
        token = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        nxt_num = _number_value(nxt) if nxt else None
        if token in PAV and nxt in PAV_UNITS and qty is None:
            qty = Decimal("0.25")
            unit = UNIT_MAP[nxt]
            prev_was_number = False
            i += 2
            continue
        if token in PAUNE and nxt in UNIT_MAP and nxt_num is None and qty is None:
            qty = Decimal("0.75")
            prev_was_number = True
            i += 1
            continue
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
    heard = _short_heard(heard)
    if not name:
        if qty is not None:
            # A quantity with no item ("do kilo", "two"): ask which item.
            return {"name": "", "qty": qty, "unit": unit, "heard": heard, "qty_given": True}
        return None
    qty_given = qty is not None
    if qty is None:
        qty = Decimal(1)
    out = {"name": name, "qty": qty, "unit": unit, "heard": heard, "qty_given": qty_given}
    if price is not None:
        if price["kind"] == "rate":
            out["rate"] = price["value"]
            out["rate_unit"] = price["unit"]
        else:
            out["amount"] = price["value"]
            out["amount_kind"] = price["kind"]
    return out


# --- "change the quantity of X to N" -------------------------------------------------------------
# English, Hinglish and Hindi (Devanagari is romanised first). The command is cleaned down to
# "X N unit" and read with parse_chunk, so numbers, units, fractions and rates work as everywhere else.
_QTY_WORDS = r"(?:quantity|qty|quantiti|kvantiti|kwantiti|matra|matraa|maatra|miqdar|miqdaar|tadad)"
_SET_LEAD_RE = re.compile(
    r"^(?:(?:please|pls|can you|could you|can u|you can|i want to|i want you to|i would like to|i d like to|i need to|"
    r"lets|let s|bhaiya|bhai|ok|okay|haan|acha|accha|ab|abhi|zara|toh)\s+)*"
    r"(?P<verb>change|update|set|make|modify|edit|adjust|correct|fix|reduce|decrease|increase|raise|lower)\b\s*"
)
_SET_TAIL_RE = re.compile(
    r"\s+(?:(?:kar|karo|kardo|karde|kijiye|kijie|badlo|badal|badli)(?:\s+(?:do|de|dijiye|dijie|dena|den|diijiye))?"
    r"|rakho|rakh\s+do|ho\s+jaye|ho\s+jaaye|hona\s+chahiye|hona\s+chahie)$"
)
_POLITE_TAIL_RE = re.compile(r"\s+(?:please|pls|ji|na|bhaiya|bhai|zara)$")
_QTY_OF_RE = re.compile(r"\b(?:(?:ki|ka|ke)\s+)?(?:the\s+)?" + _QTY_WORDS + r"(?:\s+(?:of|for|ki|ka|ke|ko))?\b")
_SET_GLUE = {"to", "ko", "into", "as", "mein", "me", "par", "hai", "is", "be", "should", "now", "ab", "the"}
_NEG_LEAD = {"nahi", "nahin", "nai", "galat", "sorry", "no", "nope", "actually", "wait", "aur", "and", "plus", "also"}


def parse_set_qty_chunk(original_chunk: str) -> dict | None:
    """One chunk of a set-quantity command, or None when the chunk is not one."""
    roman = for_parse(original_chunk)
    tokens = roman.split()
    while tokens and tokens[0] in _NEG_LEAD:
        tokens.pop(0)
    roman = " ".join(tokens)
    if not roman:
        return None
    lead = _SET_LEAD_RE.match(roman)
    if lead is None and ADD_VERB_RE.search(roman):
        return None  # "add parle g paanch kar do" stays an add
    if lead:
        if lead.group("verb") in {"increase", "decrease", "reduce", "raise", "lower"} and " by " in f" {roman} ":
            return None  # relative change ("increase atta by 2"): not a set
        roman = roman[lead.end():]
    roman = _POLITE_TAIL_RE.sub("", roman)
    tail = _SET_TAIL_RE.search(roman)
    if tail:
        roman = roman[: tail.start()]
    had_qty_word = _QTY_OF_RE.search(roman) is not None
    if had_qty_word:
        roman = _QTY_OF_RE.sub(" ", roman)
    if not (lead or tail or had_qty_word):
        return None
    cleaned = " ".join(tok for tok in roman.split() if tok not in _SET_GLUE)
    parsed = parse_chunk(cleaned)
    if not parsed or not parsed.get("qty_given"):
        return None
    name, _ = strip_command_words(parsed["name"])
    parsed["name"] = name
    if not name and not (lead or tail):
        return None
    parsed["heard"] = _short_heard(original_chunk.strip(" ,"))
    return parsed


def parse_set_qty(text: str) -> list[dict] | None:
    """Items for "change/set/make the quantity of X to N" style commands, else None.

    One set-quantity chunk makes the whole sentence a set-quantity command ("set atta to 10 and besan to 5")."""
    text = re.sub(r"^\s*((nahi|nahin|nai|galat|sorry|no|nope|actually|wait|नहीं|नही)\s*,?\s*)+", "", text, count=1, flags=re.I)
    chunks = [piece for part in split_chunks(text) for piece in split_runon(part)]
    found = [parse_set_qty_chunk(chunk) for chunk in chunks]
    if not any(found):
        return None
    items = []
    for chunk, parsed in zip(chunks, found):
        items.append(parsed or parse_chunk(chunk))
    return [item for item in items if item]


HEARD_MAX = 120


def _short_heard(heard: str) -> str:
    """The words kept on a bill line. A 1,000-character rant is not stored 12 times over."""
    heard = heard.strip()
    return heard if len(heard) <= HEARD_MAX else heard[: HEARD_MAX - 1].rstrip() + "…"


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


# Round numbers a shopkeeper says for a discount, beyond NUMBER_WORDS (which stops at 20).
DISCOUNT_NUMBER_WORDS: dict[str, Decimal] = {
    "twenty": Decimal(20),
    "pachchis": Decimal(25),
    "pachis": Decimal(25),
    "pachees": Decimal(25),
    "twenty five": Decimal(25),
    "thirty": Decimal(30),
    "tees": Decimal(30),
    "forty": Decimal(40),
    "chalis": Decimal(40),
    "chaalis": Decimal(40),
    "fifty": Decimal(50),
    "pachas": Decimal(50),
    "pachaas": Decimal(50),
    "pachaass": Decimal(50),
    "sixty": Decimal(60),
    "seventy": Decimal(70),
    "sattar": Decimal(70),
    "eighty": Decimal(80),
    "assi": Decimal(80),
    "ninety": Decimal(90),
    "nabbe": Decimal(90),
    "hundred": Decimal(100),
    "sau": Decimal(100),
}
_DISCOUNT_WORD = r"(?:discount|discaunt|chhoot|chhut|chhhoot|chhoo?t|off)"
_DISCOUNT_PCT = r"(?:percent|pratishat|percentage|pratishath)"
_DISCOUNT_RS = r"(?:rupaye|rupay|rupee|rupees|rs|rupye|rupiya|rupiye|rupaiye)"
_DISCOUNT_NUM = r"(?:\d+(?:[∯.]\d+)?|[a-z]+(?:\s+[a-z]+)?)"
_DISCOUNT_TAIL = r"(?:\s+(?:do|de|de do|dedo|dena|dijiye|dijie|lagao|laga do|lagado|kar do|kardo|karo|please|chahiye))*"
_DISCOUNT_PHRASES = (
    re.compile(
        rf"(?P<num>{_DISCOUNT_NUM})\s+(?P<unit>{_DISCOUNT_PCT}|{_DISCOUNT_RS})\s+(?:(?:ka|ki|ke|of)\s+)?{_DISCOUNT_WORD}{_DISCOUNT_TAIL}\b"
    ),
    re.compile(
        rf"\b{_DISCOUNT_WORD}\s+(?:(?:of|ka|ki)\s+)?(?P<num>{_DISCOUNT_NUM})\s+(?P<unit>{_DISCOUNT_PCT}|{_DISCOUNT_RS}){_DISCOUNT_TAIL}\b"
    ),
)
# Words that can sit around a discount without naming anything to sell.
_DISCOUNT_FILLER = {
    "aur", "and", "bhi", "also", "bill", "par", "pe", "on", "the", "total", "give", "apply",
    "do", "de", "dedo", "dena", "dijiye", "please", "karo", "kar", "lagao", "laga", "ji",
    "bhaiya", "is", "this", "us", "mein", "me", "a", "an", "uspe", "ispe", "pura", "poore",
}


def _discount_amount(phrase: str) -> str | None:
    """'10', 'das', 'fifty', 'two hundred', 'dedh sau' -> a plain number string, or None."""
    words = phrase.replace("∯", ".").split()
    if not words:
        return None
    value: Decimal | None = None
    if len(words) == 1:
        token = words[0]
        if re.fullmatch(r"\d+(?:\.\d+)?", token):
            value = Decimal(token)
        else:
            value = DISCOUNT_NUMBER_WORDS.get(token, NUMBER_WORDS.get(token))
    elif len(words) == 2:
        joined = " ".join(words)
        if joined in DISCOUNT_NUMBER_WORDS:
            value = DISCOUNT_NUMBER_WORDS[joined]
        elif words[1] in {"hundred", "sau"}:
            head = Decimal(words[0]) if re.fullmatch(r"\d+(?:\.\d+)?", words[0]) else NUMBER_WORDS.get(words[0])
            value = head * 100 if head is not None else None
    if value is None or value <= 0:
        return None
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or None


def split_discount(text: str) -> tuple[dict, str] | None:
    """Find "10 percent discount" or "fifty rupees discount do" anywhere in an utterance.

    Returns (discount, rest): the bill discount and whatever else was said, as
    romanised text ("" when the utterance was only the discount). None when no
    discount with an amount was said. The amount never becomes an item.
    """
    prepared = (text or "").replace("%", " percent ").replace("％", " percent ").replace("₹", " rs ")
    roman = re.sub(r"\s+", " ", for_parse(prepared)).strip()
    if not roman or not re.search(rf"\b{_DISCOUNT_WORD}\b", roman):
        return None
    for pattern in _DISCOUNT_PHRASES:
        for match in pattern.finditer(roman):
            num = match.group("num")
            words = num.split()
            # "kilo atta das percent": keep only the words that are part of the number.
            amount = _discount_amount(num)
            if amount is None and len(words) == 2:
                amount = _discount_amount(words[1])
                start = match.start("num") + len(words[0]) + 1
            else:
                start = match.start()
            if amount is None:
                continue
            kind = "percent" if re.fullmatch(_DISCOUNT_PCT, match.group("unit")) else "flat"
            rest = (roman[:start] + " " + roman[match.end():]).strip()
            rest = re.sub(r"\s+", " ", rest)
            rest = re.sub(r"^(?:aur|and|plus)\b\s*|\s*\b(?:aur|and|plus|with|saath|sath|ke saath|ke sath|along with)$", "", rest).strip()
            meaningful = [word for word in rest.split() if word not in _DISCOUNT_FILLER]
            return {"kind": kind, "value": amount}, (rest if meaningful else "")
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


NEG_START_RE = re.compile(r"^(nahi|nahin|nai|galat|no|nope)\b")


def _was_corrected(chunks: list[str], index: int) -> bool:
    return False


def clean_stt(text: str) -> str:
    """Speech-to-text adds sentence punctuation ("पाँच प्रतिशत छूट।", "two maggi."). Drop it.

    Decimal points stay ("2.5 kilo"); abbreviations like "kg." lose their dot only."""
    text = text or ""
    # Prices: "₹30", "milk @30", "atta 45/kg", "30rs" keep their meaning once symbols are dropped.
    text = text.replace("₹", " rs ").replace("@", " at ")
    text = re.sub(
        r"(\d)\s*/\s*(kg|kgs|kilo|kilos|l|ltr|litre|liter|packet|pkt|piece|pc|dozen)\b",
        r"\1 per \2",
        text,
        flags=re.I,
    )
    text = re.sub(r"(\d)(rs|rupaye|rupees|rupee|rupay)\b", r"\1 \2", text, flags=re.I)
    text = re.sub(r"[।!?;…]+", ", ", text)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(\s*,)+", ",", text)
    return text.strip(" ,")


_NEG_WORDS = {"nahi", "nahin", "nahee", "nai", "not", "no", "nope"}
_SOFT_NEG_WORDS = {"nahi", "nahin", "nahee", "nai", "not", "matlab"}
_NOT_WANTED = {"chahiye", "chaiye", "chahie", "hai", "hain", "hoga"}


def _tok(token: str) -> str:
    return for_parse(token.strip(" ,"))


def _is_qty(roman: str) -> bool:
    return bool(roman) and _starts_qty(roman)


def apply_corrections(text: str) -> tuple[str, list[str], bool]:
    """Spoken self-corrections. Returns (text, names_to_replace, corrected).

    "3 nahi 2 doodh"      -> "2 doodh"                 (the number is corrected)
    "3 doodh nahi 2 doodh" -> "2 doodh"
    "atta nahi chini"     -> "chini", replace ["atta"] (a different item)
    "chini nahi chahiye"  -> "chini hatao"             (not wanted)
    """
    tokens = text.split()
    replace: list[str] = []
    corrected = False
    guard = 0
    while guard < 8:
        guard += 1
        romans = [_tok(t) for t in tokens]
        hit = None
        for n, word in enumerate(romans):
            if n == 0 or n + 1 >= len(tokens) or word not in _NEG_WORDS | {"matlab"}:
                continue
            nxt = romans[n + 1]
            # Rule A: "<qty> [unit] nahi <qty>"
            if word in _NEG_WORDS | {"matlab"} and _is_qty(nxt):
                if _is_qty(romans[n - 1]):
                    hit = ("num", n - 1, n)
                elif romans[n - 1] in UNIT_MAP and n >= 2 and _is_qty(romans[n - 2]):
                    hit = ("num", n - 2, n)
                if hit:
                    break
            if word not in _SOFT_NEG_WORDS:
                continue
            # clause bounds: the previous comma / "aur" / "and"
            start = n - 1
            while start > 0 and not tokens[start - 1].endswith(",") and romans[start - 1] not in {"aur", "and", "plus"}:
                start -= 1
            end = n + 1
            while end < len(tokens) and not tokens[end - 1].endswith(",") and romans[end] not in {"aur", "and", "plus"}:
                end += 1
            left_text = " ".join(tokens[start:n])
            right_text = " ".join(tokens[n + 1 : end])
            left = parse_chunk(left_text)
            right = parse_chunk(right_text)
            if left and left.get("name") and (not right or romans[n + 1] in _NOT_WANTED):
                if right is None or right.get("name") in _NOT_WANTED:
                    hit = ("unwant", start, end, left["name"])
                    break
            elif left and left.get("name") and right and right.get("name"):
                same = for_parse(left["name"]) == for_parse(right["name"])
                hit = ("same" if same else "swap", start, n, left["name"], end)
                break
        if hit is None:
            break
        corrected = True
        if hit[0] == "num":
            tokens = tokens[: hit[1]] + tokens[hit[2] + 1 :]
        elif hit[0] == "same":
            tokens = tokens[: hit[1]] + tokens[hit[2] + 1 :]
        elif hit[0] == "swap":
            replace.append(hit[3])
            tokens = tokens[: hit[1]] + tokens[hit[2] + 1 :]
        else:
            replace.append(hit[3])
            tokens = tokens[: hit[1]] + tokens[hit[2] :]
    return " ".join(tokens), replace, corrected


_LEAD_NEG_RE = re.compile(
    r"^\s*((nahi|nahin|nai|galat|sorry|no|nope|actually|wait|नहीं|नही)\s*,?\s*)+", re.I
)


LONG_INPUT_CHARS = 300


def split_add_remove(text: str) -> tuple[str, list[str]] | None:
    """"2 maggi daalo, atta hatao" -> ("2 maggi daalo", ["atta"]).

    Only when the sentence really has both halves. A chunk with a remove verb removes.
    A chunk with a quantity, a rate or an add verb adds. A bare name ("atta" in
    "atta aur besan hatao") joins the remove next to it, so a plain remove list stays a remove.
    """
    if not REMOVE_RE.search(for_parse(text)):
        return None
    chunks = split_chunks(text)
    if len(chunks) < 2:
        return None
    kinds: list[str] = []
    for chunk in chunks:
        roman = for_parse(chunk)
        if REMOVE_RE.search(roman):
            kinds.append("remove")
            continue
        parsed = parse_chunk(chunk)
        if parsed and parsed.get("name") and (
            parsed.get("qty_given") or ADD_VERB_RE.search(roman) or "rate" in parsed or "amount" in parsed
        ):
            kinds.append("add")
        else:
            kinds.append("bare")
    for index, kind in enumerate(kinds):
        if kind != "bare":
            continue
        after = kinds[index + 1] if index + 1 < len(kinds) else ""
        before = kinds[index - 1] if index else ""
        starts_with_verb = index > 0 and REMOVE_RE.match(for_parse(chunks[index - 1])) is not None
        kinds[index] = "remove" if after == "remove" or (before == "remove" and starts_with_verb) else "add"
    if "add" not in kinds or "remove" not in kinds:
        return None
    add_text = ", ".join(chunk for chunk, kind in zip(chunks, kinds) if kind == "add")
    names: list[str] = []
    for chunk, kind in zip(chunks, kinds):
        if kind != "remove":
            continue
        piece = parse_chunk(_strip_action(chunk, "remove"))
        if piece and piece.get("name"):
            names.append(piece["name"])
    if not names:
        return None
    return add_text, names


# --- Retractions: "no I don't want Parle G", "Parle G mat do", "not Parle G" -------------------------
# A clause that says an item is not wanted becomes "<item> hatao", so the existing remove path
# handles it (standalone, or mixed with adds in the same utterance).
_RETRACT_LEAD = r"(?:(?:no|nope|nahi|nahin|nai|sorry|actually|wait|arre|please|and|aur)\s+)*"
_DONT_WANT_RE = re.compile(
    r"^" + _RETRACT_LEAD +
    r"(?:(?:i|we)\s+)?(?:don['\u2019\s]?t|dont|do\s+not|doesn\s*t|does\s+not)\s+(?:want|need)\s+(?:to\s+(?:buy|add)\s+)?(?:any\s+|the\s+)?(?P<name>.+)$"
)
_DONT_ADD_RE = re.compile(
    r"^" + _RETRACT_LEAD + r"(?:(?:i|we)\s+)?(?:don['\u2019\s]?t|dont|do\s+not)\s+(?:add|include|put)\s+(?:any\s+|the\s+)?(?P<name>.+)$"
)
_NOT_LEAD_RE = re.compile(r"^not\s+(?:the\s+)?(?P<name>.+)$")
_NO_LEAD_RE = re.compile(r"^(?:no|nope)\s+(?:the\s+)?(?P<name>.+)$")
_NAHI_LEAD_RE = re.compile(r"^(?:nahi|nahin|nai)\s+(?P<name>.+)$")
_SKIP_RE = re.compile(r"^(?:skip|cancel)\s+(?:the\s+)?(?P<name>.+)$")
_MAT_TAIL_RE = re.compile(
    r"^(?P<name>.+?)\s+(?:mat|nahi|nahin|nai)\s+(?:do|dena|dijiye|dijie|lena|daalo|dalo|daalna|chahiye|chaiye|chahie)$"
)
_MAT_ONLY_TAIL_RE = re.compile(r"^(?P<name>.+?)\s+mat\s+(?:karo|kar|lo)$")
_NAHI_TAIL_RE = re.compile(r"^(?P<name>.+?)\s+(?:nahi|nahin|nai)(?:\s+(?:ji|please|bhaiya))?$")
_CANCEL_TAIL_RE = re.compile(r"^(?P<name>.+?)\s+(?:cancel|cancell|kainsal|kensal)(?:\s+(?:karo|kar\s+do|kardo|kar\s+de|kar\s+dena|kar\s+dijiye|kar))?$")
_NO_LEAD_SKIP = {"discount", "problem", "issue", "thanks", "thank", "worries", "need", "more", "one", "gst", "customer"}
_RETRACT_NAME_STRIP = re.compile(
    r"^(?:(?:any|the|ko|wala|wali|please|mujhe|mujhko|humein|humko|nahi|nahin|nai|no)\s+)+|\s+(?:ko|wala|wali|please|ji|bhaiya)$"
)
_QTY_CORRECTION_WORDS = {"only", "sirf", "bas", "just", "make", "it", "instead"}


def _retraction_name(name: str) -> str | None:
    name = " ".join(name.split())
    prev = None
    while prev != name:
        prev = name
        name = _RETRACT_NAME_STRIP.sub("", name).strip()
    if not name:
        return None
    words = name.split()
    if any(_number_value(w) is not None for w in words) or any(w in _QTY_CORRECTION_WORDS for w in words):
        return None  # "no, only 1 Parle G" / "no 2 parle g": a quantity correction, not a retraction
    if words[0] in _NO_LEAD_SKIP or name in {"it", "that", "this", "them"}:
        return None
    if not any(ch.isalpha() for ch in name):
        return None
    return name


def retraction_target(chunk: str) -> str | None:
    """The item a clause retracts ("no I don't want Parle G" -> "parle g"), or None."""
    roman = for_parse(chunk)
    if not roman:
        return None
    for pattern in (_DONT_WANT_RE, _DONT_ADD_RE, _MAT_TAIL_RE, _MAT_ONLY_TAIL_RE, _CANCEL_TAIL_RE, _NOT_LEAD_RE,
                    _NO_LEAD_RE, _NAHI_LEAD_RE, _SKIP_RE, _NAHI_TAIL_RE):
        m = pattern.match(roman)
        if not m:
            continue
        name = _retraction_name(m.group("name"))
        if name is None:
            return None
        if pattern in (_NAHI_TAIL_RE, _NAHI_LEAD_RE) and name in _NOT_WANTED:
            return None
        return name
    return None


_CLAUSE_SPLIT_RE = re.compile(r"(\s*(?:,|&|\||।)\s*|\s+aur\s+|\s+and\s+|\s+plus\s+|\s+और\s+)", re.I)


# Speech-to-text often writes no punctuation at all. A retraction that starts with one of these
# phrases is still its own clause, so start a new clause in front of it.
_RUNON_RETRACT_RE = re.compile(
    r"(?<=\S)\s+(?P<phrase>(?:(?:no|nope|nahi|nahin)\s*,?\s+)?(?:(?:i|we)\s+)?(?:don['\u2019\s]?t|dont|do\s+not)\s+(?:want|need|add|include)\b"
    r"|(?:remove|delete|cancel)\s+(?!karo\b|kar\b|kardo\b|kar\s+do\b)\S)",
    re.I,
)
_TRAILING_NO_RE = re.compile(r"(?:^|\s)(?:no|nope)$", re.I)


def _split_runon_retractions(text: str) -> str:
    out = []
    pos = 0
    for m in _RUNON_RETRACT_RE.finditer(text):
        if m.start() < pos:
            continue
        phrase = m.group("phrase")
        if not REMOVE_RE.match(for_parse(phrase)) and retraction_target(text[m.start("phrase"):]) is None:
            continue  # "don't want it", "cancel karo": not a named retraction
        before = text[pos:m.start()]
        # Already a clause boundary just before, or nothing said yet: leave it.
        if not before.strip(" ,") or text[:m.start()].rstrip().endswith((",", "|", "।")):
            continue
        # "I don't want Parle G": the subject or a leading "no" belongs to the retraction itself.
        if re.fullmatch(r"(?:(?:no|nope|nahi|nahin)\s*,?\s*)?(?:i|we)?\s*", for_parse(before)):
            continue
        out.append(before)
        out.append(", ")
        pos = m.start()
    out.append(text[pos:])
    return "".join(out)


# "1 packet rice. No, I don't want Parle G." A full stop is dropped by clean_stt, so turn it into a
# comma first, but only when what follows is a retraction. Elsewhere a full stop still becomes a space.
_SENTENCE_BEFORE_RETRACT_RE = re.compile(
    r"(?<=\w)\.\s+(?=(?:(?:no|nope|nahi|nahin|nahiं)\s*,?\s*)?(?:(?:i|we)\s+)?(?:don['\u2019\s]?t|dont|do\s+not)\s+(?:want|need|add|include)\b"
    r"|(?:no|nope|nahi|nahin)\s*,"
    r"|(?:remove|delete|cancel|skip|not)\s+\S"
    r"|\S+(?:\s+\S+){0,3}?\s+(?:nahi|nahin|mat)\s+(?:chahiye|chaiye|do|dena|dijiye)\b"
    r"|\S+(?:\s+\S+){0,3}?\s+(?:hatao|hata\s+do|nikaal\s+do|nikal\s+do)\b"
    r"|\S+(?:\s+\S+){0,3}?\s+cancel\s+kar)",
    re.I,
)


def sentence_breaks_before_retractions(text: str) -> str:
    return _SENTENCE_BEFORE_RETRACT_RE.sub(", ", text or "")


def rewrite_retractions(text: str) -> str:
    text = _split_runon_retractions(text)
    parts = _CLAUSE_SPLIT_RE.split(text)
    changed = False
    for i in range(0, len(parts), 2):
        target = retraction_target(parts[i])
        if target:
            if i >= 2 and _TRAILING_NO_RE.search(for_parse(parts[i - 2])):
                stripped = _TRAILING_NO_RE.sub("", parts[i - 2].rstrip())
                parts[i - 2] = stripped if stripped.strip(" ,") else ""
            parts[i] = f"{target} hatao"
            changed = True
    return "".join(parts) if changed else text


_CANCEL_ONLY = re.compile(
    r"^(?:(?:bill|order)\s+)?(?:cancel|cancelled|cancel karo|cancel kar do|rehne do|rehne de|chhod do|chhodo)(?:\s+(?:bill|order|karo|kar do))?$"
)


def _whole_bill_cancel(text: str) -> bool:
    """"do kilo atta, rehne do" or "do kilo atta, cancel" drops the whole note."""
    chunks = [for_parse(piece) for piece in split_chunks(text) if for_parse(piece)]
    if not chunks:
        return False
    if len(chunks) == 1:
        return bool(_CANCEL_ONLY.match(chunks[0]))
    return bool(_CANCEL_ONLY.match(chunks[-1])) and any(parse_chunk(piece) for piece in split_chunks(text)[:-1])


def _apply_bare_qty_correction(raw_chunks: list[str], items: list[dict]) -> list[dict]:
    """"paanch ande, nahi chhe" sets the previous item to 6."""
    if len(items) < 2:
        return items
    last = items[-1]
    if last.get("name") or not last.get("qty_given"):
        return items
    lead = for_parse(raw_chunks[-1] if raw_chunks else "")
    if not re.match(r"^(?:nahi|nahin|nai|no|nope)\b", lead) and not re.fullmatch(r"\d+(?:\.\d+)?", lead):
        # The chunk list can be shorter than the item list after empty parses. Check the heard words.
        heard = for_parse(str(last.get("heard") or ""))
        if not re.fullmatch(r"(?:nahi|nahin|nai|no)?\s*\d+(?:\.\d+)?", heard) and _number_value(heard.split()[-1] if heard else "") is None:
            return items
    previous = items[-2]
    if not previous.get("name"):
        return items
    previous["qty"] = last["qty"]
    previous["qty_given"] = True
    previous["heard"] = f"{previous.get('heard') or previous['name']} · {last.get('heard') or ''}".strip(" ·")
    return items[:-1]


def split_sale_customer(text: str) -> tuple[dict, str]:
    """Pull a customer name, phone, or address out of a sale note. The rest stays a sale."""
    original = (text or "").strip()
    roman = for_parse(original)
    fields: dict[str, str] = {}
    phone = re.search(r"\b(?:phone|mobile|fon|mobail|number|nambar)\s*(?:\+?91\s*)?([6-9]\d{9})\b", roman)
    if phone:
        fields["phone"] = phone.group(1)
    address = re.search(r"\b(?:address|pata|पता)\s+(.+?)(?=,|$|\b(?:phone|mobile|\d+\s*(?:kg|kilo))\b)", original, flags=re.I)
    if address:
        fields["address"] = address.group(1).strip(" ,.")[:160]
    name = None
    named = re.search(
        r"(?:bill\s+for|for)\s+([A-Za-z\u0900-\u097F][A-Za-z\u0900-\u097F .]{1,40}?)(?=\s*,|\s+phone|\s+address|$)",
        original,
        flags=re.I,
    )
    if not named:
        named = re.search(
            r"^([A-Za-z\u0900-\u097F][A-Za-z\u0900-\u097F .]{1,40}?)\s+(?:ke liye|के लिए)\b",
            original,
            flags=re.I,
        )
    if named:
        name = named.group(1).strip(" ,.")
        name = re.sub(r"\b(?:bill|banao)\b", "", name, flags=re.I).strip(" ,.")
        if name and name.lower() not in {"bill", "the"}:
            fields["name"] = name[:160]
    if not fields:
        return {}, original
    rest = original
    rest = re.sub(r"(?:bill\s+for|for)\s+[A-Za-z\u0900-\u097F][A-Za-z\u0900-\u097F .]{1,40}", " ", rest, flags=re.I)
    rest = re.sub(r"^[A-Za-z\u0900-\u097F][A-Za-z\u0900-\u097F .]{1,40}?\s+(?:ke liye|के लिए)(?:\s+bill)?(?:\s+banao)?", " ", rest, flags=re.I)
    rest = re.sub(r"\b(?:phone|mobile|fon|mobail|number|nambar)\s*(?:\+?91\s*)?[6-9]\d{9}\b", " ", rest, flags=re.I)
    rest = re.sub(r"\b(?:address|pata|पता)\s+.+?(?=,|$)", " ", rest, flags=re.I)
    rest = re.sub(r"\s*,\s*", ", ", rest)
    rest = re.sub(r"\s+", " ", rest).strip(" ,")
    return fields, rest


def parse(text: str) -> dict:
    out = _parse(text)
    if len(clean_stt((text or "").strip())) > LONG_INPUT_CHARS and out.get("action") in {"add", "update", "remove"}:
        out["long_input"] = True
    return out


def _parse(text: str) -> dict:
    raw = clean_stt(sentence_breaks_before_retractions((text or "").strip()))
    if not raw:
        return {"action": "add", "items": []}
    raw = rewrite_retractions(raw)
    found = split_discount(raw)
    if found is not None:
        discount, rest = found
        if rest:
            parsed = parse(rest)
            if parsed.get("action") == "add" and parsed.get("items"):
                parsed["discount"] = discount
                return parsed
        return {"action": "discount", "discount": discount, "items": []}
    discount = parse_discount(raw)
    if discount:
        return discount
    customer = parse_customer(raw)
    if customer:
        return customer
    sale_customer, rest = split_sale_customer(raw)
    if sale_customer and rest:
        parsed = _parse(rest)
        if parsed.get("action") in {"add", "update", "remove"}:
            parsed["customer"] = sale_customer
            return parsed
    if _whole_bill_cancel(raw):
        return {"action": "clear", "items": []}
    action = detect_action(raw)
    if action in {"query", "share", "clear"}:
        return {"action": action, "items": []}
    if action == "remove":
        mixed = split_add_remove(raw)
        if mixed is not None:
            added = parse(mixed[0])
            if added.get("action") == "add" and added.get("items"):
                added["remove"] = mixed[1]
                return added
    corrective = any(
        NEG_START_RE.match(for_parse(piece)) for part in split_chunks(raw) for piece in [part]
    ) or UPDATE_RE.match(for_parse(raw)) is not None
    if action in {"add", "update"} and (not corrective or _QTY_OF_RE.search(for_parse(raw))):
        # "nahi, make it two lux soap" keeps its older correction path; a quantity word makes it a set command.
        set_items = parse_set_qty(raw)
        if set_items:
            chunks = [piece for part in split_chunks(raw) for piece in split_runon(part)]
            plain = []
            for chunk in chunks:
                if parse_set_qty_chunk(chunk) is not None:
                    continue
                roman = for_parse(chunk)
                if SET_RE.search(roman) or CHANGE_RE.search(roman) or re.search(r"\bto\s+\d", roman):
                    continue
                if parse_chunk(chunk):
                    plain.append(chunk)
            if plain:
                # "do kilo atta, ek Maggi, atta teen kilo kar do": the last quantity wins, and the note is still a sale.
                merged: dict[str, dict] = {}
                order: list[str] = []
                for item in set_items:
                    key = (item.get("name") or "").strip().lower()
                    if not key:
                        continue
                    if key not in merged:
                        order.append(key)
                    merged[key] = item
                return {"action": "add", "items": [merged[key] for key in order]}
            return {"action": "update", "items": set_items, "set_qty": True}
    body = _strip_action(raw, action)
    replace: list[str] = []
    if action in {"add", "update"}:
        body, replace, corrected = apply_corrections(body)
        if corrected and action == "add" and not replace:
            action = "update"
        if replace and not any(piece.strip() for piece in split_chunks(body)):
            action = "remove"
            body = " ".join(replace)
            replace = []
    items = []
    chatter = False
    raw_chunks = [piece for part in split_chunks(body) for piece in split_runon(part)]
    chunks = [_LEAD_NEG_RE.sub("", piece).strip(" ,") for piece in raw_chunks]
    for index, chunk in enumerate(chunks):
        parsed = parse_chunk(chunk)
        if not parsed:
            continue
        if not parsed["name"] and parsed.get("qty_given") and index + 1 < len(chunks):
            # "um one, no make it two lux soap": the lone quantity is the thing being corrected.
            if NEG_START_RE.match(for_parse(raw_chunks[index + 1])):
                continue
        if not parsed["unit"] and CHATTER_RE.search(FILLER_RE.sub(" ", for_parse(chunk))):
            chatter = True
            continue
        items.append(parsed)
    items = _apply_bare_qty_correction(raw_chunks, items)
    if action == "update" and items and _QTY_OF_RE.search(for_parse(raw)) and not any(
        item.get("qty_given") or "rate" in item or "amount" in item for item in items
    ):
        # "change the quantity of atta" with no number: ask how many, never set the line to 1.
        action = "add"
    out = {"action": action, "items": items}
    if replace:
        out["replace"] = replace
    if chatter:
        out["chatter"] = True
    return out
