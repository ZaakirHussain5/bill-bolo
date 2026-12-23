"""Short replies in the shop's language. Customer name is never requested."""

from __future__ import annotations

from decimal import Decimal

from app.config import upi_vpa
from app.gst import D, money_str
from app.i18n import t, unit_word

_SKIP = {
    "en": "Say skip to leave it out.",
    "hinglish": "Nahi chahiye to skip likhiye.",
    "hi": "नहीं चाहिए तो skip लिखिए।",
}
_PRICE = {
    "en": "What is the rate for {name}? For example, 80.",
    "hinglish": "{name} ka rate kya hai? Jaise 80.",
    "hi": "{name} का रेट क्या है? जैसे 80.",
}
_COULD_NOT = {
    "en": "I couldn't make a bill from that. Send the items again, for example: two kilo atta, one Parle-G.",
    "hinglish": "Isse bill nahi bana. Items dobara boliye, jaise: do kilo atta, ek Parle-G.",
    "hi": "इससे बिल नहीं बना। सामान दोबारा बोलिए, जैसे: दो किलो आटा, एक पारले-जी।",
}
_DIDNT_HEAR = {
    "en": "I couldn't hear that. Send the voice note again, or type the items.",
    "hinglish": "Awaaz saaf nahi aayi. Voice note dobara bhejiye, ya items type kijiye.",
    "hi": "आवाज़ साफ़ नहीं थी। वॉइस नोट दोबारा भेजिए, या सामान टाइप कीजिए।",
}
_SEND_VOICE = {
    "en": "Send a voice note or type the items.",
    "hinglish": "Voice note bhejiye, ya items type kijiye.",
    "hi": "वॉइस नोट भेजिए, या सामान टाइप कीजिए।",
}
_WENT_WRONG = {
    "en": "Something went wrong. Please send that again.",
    "hinglish": "Kuch gadbad ho gayi. Dobara bhejiye.",
    "hi": "कुछ गड़बड़ हो गई। दोबारा भेजिए।",
}
_PDF_FAILED = {
    "en": "I couldn't attach the PDF. The bill is in the message above.",
    "hinglish": "PDF attach nahi ho paya. Bill upar wale message mein hai.",
    "hi": "PDF अटैच नहीं हो पाया। बिल ऊपर वाले संदेश में है।",
}
_LABELS = {
    "en": {
        "brand": "Bill Bolo",
        "bill": "Bill",
        "total": "Total",
        "taxable": "taxable",
        "gst": "GST",
        "round": "Round off",
        "left": "Left off, no rate",
        "upi": "UPI",
        "footer": "Made from a voice note",
    },
    "hinglish": {
        "brand": "Bill Bolo",
        "bill": "Bill",
        "total": "Kul",
        "taxable": "taxable",
        "gst": "GST",
        "round": "Round off",
        "left": "Rate nahi mila, hata diya",
        "upi": "UPI",
        "footer": "Awaaz se bana bill",
    },
    "hi": {
        "brand": "बिल बोलो",
        "bill": "बिल",
        "total": "कुल",
        "taxable": "कर योग्य",
        "gst": "GST",
        "round": "राउंड ऑफ",
        "left": "रेट नहीं मिला, हटा दिया",
        "upi": "UPI",
        "footer": "आवाज़ से बना पक्का बिल",
    },
}


def labels(lang: str) -> dict[str, str]:
    return _LABELS.get(lang) or _LABELS["en"]


def say(table: dict[str, str], lang: str, **kwargs) -> str:
    text = table.get(lang) or table["en"]
    for key, value in kwargs.items():
        text = text.replace("{" + key + "}", str(value))
    return text


def skip_hint(lang: str) -> str:
    return say(_SKIP, lang)


def with_hint(question: str, lang: str) -> str:
    hint = skip_hint(lang)
    if hint in question:
        return question
    return f"{question}\n{hint}"


def price_question(name: str, lang: str) -> str:
    return with_hint(say(_PRICE, lang, name=name), lang)


def which_question(candidates: list[dict], lang: str) -> str:
    lines = [ask("which", lang)]
    for index, candidate in enumerate(candidates, start=1):
        lines.append(f"{index}. {candidate['name']} (₹{candidate['price']})")
    lines.append(skip_hint(lang))
    return "\n".join(lines)


def could_not(lang: str) -> str:
    return say(_COULD_NOT, lang)


def didnt_hear(lang: str) -> str:
    return say(_DIDNT_HEAR, lang)


def send_voice_or_text(lang: str) -> str:
    return say(_SEND_VOICE, lang)


def went_wrong(lang: str) -> str:
    return say(_WENT_WRONG, lang)


def pdf_failed(lang: str) -> str:
    return say(_PDF_FAILED, lang)


def rupee(value: Decimal | str) -> str:
    return f"₹{money_str(D(value))}"


def line_title(line: dict, lang: str) -> str:
    english = line["name"]
    hindi = (line.get("name_hi") or "").strip()
    if lang == "hi" and hindi and hindi.casefold() != english.casefold():
        return f"{hindi} — {english}"
    return english


def qty_label(line: dict, lang: str) -> str:
    word = unit_word(line.get("unit"), lang)
    qty = line["qty"]
    if word:
        return f"{qty} {word}"
    return str(qty)


def customer_rows(customer: dict | None) -> list[str]:
    buyer = customer or {}
    rows: list[str] = []
    if buyer.get("name"):
        rows.append(str(buyer["name"]))
    if buyer.get("phone"):
        rows.append(str(buyer["phone"]))
    if buyer.get("address"):
        rows.append(str(buyer["address"]))
    if buyer.get("gstin"):
        rows.append(f"GSTIN {buyer['gstin']}")
    if buyer.get("state"):
        rows.append(str(buyer["state"]))
    return rows


def summary_text(
    *,
    number: int,
    when: str,
    detailed: list[dict],
    totals: dict,
    unpriced: list[str],
    lang: str,
    business_name: str = "",
    customer: dict | None = None,
) -> str:
    lab = labels(lang)
    title = business_name.strip() or lab["brand"]
    rows = [title, f"{lab['bill']} #{number} · {when}"]
    who = customer_rows(customer)
    if who:
        rows.append("")
        rows.extend(who)
    rows.append("")
    for line in detailed:
        rows.append(line_title(line, lang))
        rows.append(f"{qty_label(line, lang)} × {rupee(line['unit_price'])} = {rupee(line['gross'])}")
    rows.append("")
    if D(totals.get("discount_total") or 0) != 0:
        rows.append(f"Discount {rupee(totals['discount_total'])}")
    igst = totals.get("tax_split") == "igst"
    for bucket in totals["breakup"]:
        rate = str(int(bucket["rate"]))
        if igst:
            rows.append(
                f"{lab['gst']} {rate}%  {lab['taxable']} {rupee(bucket['taxable'])}  IGST {rupee(bucket['igst'])}"
            )
        else:
            tax = bucket["cgst"] + bucket["sgst"]
            rows.append(
                f"{lab['gst']} {rate}%  {lab['taxable']} {rupee(bucket['taxable'])}"
                f"  CGST {rupee(bucket['cgst'])}  SGST {rupee(bucket['sgst'])}  ({rupee(tax)})"
            )
    if D(totals["round_off"]) != 0:
        rows.append(f"{lab['round']} {rupee(totals['round_off'])}")
    rows.append(f"{lab['total']} {rupee(totals['payable'])}")
    if unpriced:
        rows.append(f"{lab['left']}: {', '.join(unpriced)}")
    vpa = upi_vpa()
    if vpa:
        rows.append(f"{lab['upi']}: {vpa}")
    return "\n".join(rows)


def caption(number: int, payable: Decimal, lang: str) -> str:
    lab = labels(lang)
    return f"{lab['bill']} #{number} · {rupee(payable)}"


# Follow-up questions the billing parser writes, reworded for a WhatsApp customer.
_ASK = {
    "ask_items": {
        "en": "Sorry, I didn't catch an item. Which items should I add?",
        "hinglish": "Koi item samajh nahi aaya. Kaunse items bhejne hain?",
        "hi": "कोई सामान समझ नहीं आया। कौन से सामान भेजने हैं?",
    },
    "ask_item": {
        "en": "Which item do you want {qty} of?",
        "hinglish": "{qty} kaunsa item chahiye?",
        "hi": "{qty} कौन सा सामान चाहिए?",
    },
    "which": {
        "en": "Which one?",
        "hinglish": "Kaunsa chahiye?",
        "hi": "कौन सा चाहिए?",
    },
}


def ask(key: str, lang: str, **kwargs) -> str:
    return say(_ASK[key], lang, **kwargs)


def clarify_question(effect: dict, lang: str) -> str:
    """A clarify question from the parser, in WhatsApp wording for this language."""
    from app.billing import _clarify_text

    ctx = effect.get("context") or {}
    kind = effect.get("kind") or ctx.get("kind")
    if kind == "no_item":
        return ask("ask_items", lang)
    if kind == "need_item":
        from app.i18n import unit_word

        qty = str(ctx.get("qty") or "")
        label = f"{qty} {unit_word(ctx.get('unit'), lang)}".strip()
        return ask("ask_item", lang, qty=label)
    return _clarify_text(effect, lang)
