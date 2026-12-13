"""On-screen reply language: English (default), Hinglish, or Hindi (Devanagari).

The parser accepts all three. ``X-Bill-Lang`` (or ``?lang=``) chooses the words
on screen. Spoken replies use the language detected for that utterance.
``APP_LANGUAGE`` is the default when the client sends nothing.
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
    "updated_n": {"en": "Updated {n} items", "hinglish": "{n} cheezein badal di", "hi": "{n} चीज़ें बदल दीं"},
    "gst_set_exclusive": {"en": "GST added on top", "hinglish": "GST upar se lagega", "hi": "GST ऊपर से लगेगा"},
    "gst_set_inclusive": {"en": "Prices include GST", "hinglish": "GST daam mein shaamil", "hi": "GST दाम में शामिल"},
    "gst_set_split": {"en": "GST split updated", "hinglish": "GST split badal diya", "hi": "GST बंटवारा बदल दिया"},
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
    "ask_items": {
        "en": "Sorry, I didn't catch an item. Which items should I add?",
        "hinglish": "Maaf kijiye, koi item samajh nahi aaya. Kya add karun?",
        "hi": "माफ़ कीजिए, कोई सामान समझ नहीं आया। क्या जोड़ूँ?",
    },
    "ask_qty": {"en": "How many {name}?", "hinglish": "Kitne {name}?", "hi": "कितने {name}?"},
    "ask_qty_kg": {"en": "How many kilos of {name}?", "hinglish": "Kitne kilo {name}?", "hi": "कितने किलो {name}?"},
    "ask_qty_l": {"en": "How many litres of {name}?", "hinglish": "Kitne litre {name}?", "hi": "कितने लीटर {name}?"},
    "ask_item": {
        "en": "Which item do you want {qty} of?",
        "hinglish": "{qty} kaunsi cheez chahiye?",
        "hi": "{qty} कौन सी चीज़ चाहिए?",
    },
    "added_unknown": {
        "en": "{name} added. Please enter its rate.",
        "hinglish": "{name} jod diya. Rate daal dijiye.",
        "hi": "{name} जोड़ दिया। रेट डाल दीजिए।",
    },
    "share_blocked": {
        "en": "Enter the rate for {name} before sending the bill.",
        "hinglish": "Bill bhejne se pehle {name} ka rate daaliye.",
        "hi": "बिल भेजने से पहले {name} का रेट डालिए।",
    },
    "customer_saved": {
        "en": "Customer saved",
        "hinglish": "Grahak save ho gaya",
        "hi": "ग्राहक सेव हो गया",
    },
    "bad_phone": {
        "en": "Phone needs 10 digits, starting with 6, 7, 8 or 9.",
        "hinglish": "Phone 10 digit ka hona chahiye, 6, 7, 8 ya 9 se.",
        "hi": "फ़ोन 10 अंक का होना चाहिए, 6, 7, 8 या 9 से।",
    },
    "bad_gstin": {
        "en": "GSTIN should be 15 characters, like 29ABCDE1234F1Z5.",
        "hinglish": "GSTIN 15 akshar ka hona chahiye, jaise 29ABCDE1234F1Z5.",
        "hi": "GSTIN 15 अक्षर का होना चाहिए, जैसे 29ABCDE1234F1Z5।",
    },
    "bad_state": {
        "en": "That is not a state or union territory.",
        "hinglish": "Yeh koi state ya union territory nahi hai.",
        "hi": "यह कोई राज्य या केंद्र शासित प्रदेश नहीं है।",
    },
    "bad_discount": {
        "en": "Discount must be a percent from 0 to 100, or a flat amount that is not negative.",
        "hinglish": "Discount 0 se 100 percent, ya flat amount zero se upar hona chahiye.",
        "hi": "छूट 0 से 100 प्रतिशत हो, या फ्लैट रकम शून्य से कम न हो।",
    },
    "bad_gst_mode": {
        "en": "GST must be inclusive or exclusive.",
        "hinglish": "GST inclusive ya exclusive hona chahiye.",
        "hi": "GST inclusive या exclusive होना चाहिए।",
    },
    "bad_tax_split": {
        "en": "Tax must be auto, CGST+SGST, or IGST.",
        "hinglish": "Tax auto, CGST+SGST, ya IGST hona chahiye.",
        "hi": "टैक्स auto, CGST+SGST, या IGST होना चाहिए।",
    },
    "discount_percent": {
        "en": "{n} percent discount applied",
        "hinglish": "{n} percent discount laga diya",
        "hi": "{n} प्रतिशत छूट लगा दी",
    },
    "discount_flat": {
        "en": "{n} rupees discount applied",
        "hinglish": "{n} rupaye discount laga diya",
        "hi": "{n} रुपये की छूट लगा दी",
    },
    "discount_cleared": {
        "en": "Discount removed",
        "hinglish": "Discount hata diya",
        "hi": "छूट हटा दी",
    },
    "rate_set": {
        "en": "{name} rate set to {rate} rupees",
        "hinglish": "{name} ka rate {rate} rupaye kar diya",
        "hi": "{name} का रेट {rate} रुपये कर दिया",
    },
    "bad_rate": {
        "en": "That rate doesn't look right, so I kept the usual rate.",
        "hinglish": "Yeh rate theek nahi lag raha, isliye purana rate rakha.",
        "hi": "यह रेट ठीक नहीं लग रहा, इसलिए पुराना रेट रखा।",
    },
    "not_on_bill": {
        "en": "{name} is not on the bill",
        "hinglish": "{name} bill mein nahi hai",
        "hi": "{name} बिल में नहीं है",
    },
    "removed_n": {
        "en": "Removed {n} items",
        "hinglish": "{n} cheezein hata di",
        "hi": "{n} चीज़ें हटा दीं",
    },
    "long_summary": {
        "en": "Added {n} items, bill total {total} rupees: {names}",
        "hinglish": "{n} cheezein jod di, bill kul {total} rupaye: {names}",
        "hi": "{n} चीज़ें जोड़ दीं, बिल कुल {total} रुपये: {names}",
    },
    "long_summary_one": {
        "en": "Added one item, bill total {total} rupees: {names}",
        "hinglish": "Ek cheez jod di, bill kul {total} rupaye: {names}",
        "hi": "एक चीज़ जोड़ दी, बिल कुल {total} रुपये: {names}",
    },
    "and_more": {"en": "and {more} more", "hinglish": "aur {more} aur", "hi": "और {more} और"},
    "confirm_discount_full": {
        "en": "A full 100% discount? Say yes to apply it.",
        "hinglish": "Poora 100% discount? Haan bolo to lagaun.",
        "hi": "पूरा 100% छूट? हाँ बोलिए तो लगाऊँ।",
    },
    "confirm_discount_percent": {
        "en": "{n}% discount is a big discount. Say yes to apply it.",
        "hinglish": "{n}% discount kaafi zyada hai. Haan bolo to lagaun.",
        "hi": "{n}% छूट काफ़ी ज़्यादा है। हाँ बोलिए तो लगाऊँ।",
    },
    "confirm_discount_flat": {
        "en": "₹{n} discount is a big part of this bill. Say yes to apply it.",
        "hinglish": "₹{n} discount bill ka bada hissa hai. Haan bolo to lagaun.",
        "hi": "₹{n} की छूट बिल का बड़ा हिस्सा है। हाँ बोलिए तो लगाऊँ।",
    },
    "discount_not_applied": {
        "en": "Okay, no discount applied",
        "hinglish": "Theek hai, discount nahi lagaya",
        "hi": "ठीक है, छूट नहीं लगाई",
    },
    "discount_over_bill": {
        "en": "The discount can't be more than the bill total of ₹{n}.",
        "hinglish": "Discount bill ke kul ₹{n} se zyada nahi ho sakta.",
        "hi": "छूट बिल के कुल ₹{n} से ज़्यादा नहीं हो सकती।",
    },
    "confirm_qty": {
        "en": "{qty} {name}? That's a lot. Say yes to add it.",
        "hinglish": "{qty} {name}? Bahut zyada hai. Haan bolo to jodun.",
        "hi": "{qty} {name}? बहुत ज़्यादा है। हाँ बोलिए तो जोड़ूँ।",
    },
    "qty_not_added": {
        "en": "Okay, {name} not added",
        "hinglish": "Theek hai, {name} nahi joda",
        "hi": "ठीक है, {name} नहीं जोड़ा",
    },
    "qty_negative": {
        "en": "Quantity can't be negative. Please say how many to add.",
        "hinglish": "Quantity minus mein nahi ho sakti. Kitna jodna hai, woh boliye.",
        "hi": "मात्रा ऋणात्मक नहीं हो सकती। कितना जोड़ना है, वह बोलिए।",
    },
    "qty_zero_none": {
        "en": "Zero {name}? It isn't on the bill. Say how many to add.",
        "hinglish": "Zero {name}? Yeh bill mein nahi hai. Kitna jodna hai, woh boliye.",
        "hi": "शून्य {name}? यह बिल में नहीं है। कितना जोड़ना है, वह बोलिए।",
    },
    "qty_zero_manual": {
        "en": "Quantity must be more than zero. Use remove to delete the item.",
        "hinglish": "Quantity zero se zyada honi chahiye. Item hatane ke liye remove dabaiye.",
        "hi": "मात्रा शून्य से ज़्यादा होनी चाहिए। सामान हटाने के लिए remove दबाइए।",
    },
    "qty_too_big": {
        "en": "Quantity is too large. The most is {max} {unit}.",
        "hinglish": "Quantity bahut zyada hai. Zyada se zyada {max} {unit}.",
        "hi": "मात्रा बहुत ज़्यादा है। ज़्यादा से ज़्यादा {max} {unit}।",
    },
}

_UNIT_WORDS = {
    "kg": {"en": "kg", "hinglish": "kilo", "hi": "किलो"},
    "g": {"en": "g", "hinglish": "gram", "hi": "ग्राम"},
    "l": {"en": "litre", "hinglish": "litre", "hi": "लीटर"},
    "ml": {"en": "ml", "hinglish": "ml", "hi": "ml"},
    "packet": {"en": "packets", "hinglish": "packet", "hi": "पैकेट"},
    "dozen": {"en": "dozen", "hinglish": "darjan", "hi": "दर्जन"},
    "piece": {"en": "", "hinglish": "", "hi": ""},
}


def unit_word(unit: str | None, lang: str | None = None) -> str:
    lang = lang or current_lang()
    if not unit:
        return ""
    return _UNIT_WORDS.get(unit, {}).get(lang, unit)


_HINGLISH_COUNTS = {2: "Do cheezein", 3: "Teen cheezein", 4: "Char cheezein"}


def t(key: str, lang: str | None = None, **kwargs) -> str:
    lang = lang or current_lang()
    table = MESSAGES[key]
    template = table.get(lang) or table["en"]
    if key == "added_n" and lang == "hinglish":
        n = int(kwargs.get("n", 0))
        kwargs["word"] = _HINGLISH_COUNTS.get(n, f"{n} cheezein")
    return template.format(**kwargs)
