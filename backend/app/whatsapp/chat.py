"""WhatsApp-only beta chat: greeting, language, draft, confirm, edit, reports, trial."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.gst import D, money_str
from app.whatsapp import beta
from app.whatsapp.machine import Outcome, Outgoing, bill_outcome, new_conversation, step

IST = ZoneInfo("Asia/Kolkata")

_GREETINGS = {
    "hi", "hii", "hiii", "hello", "hey", "namaste", "namaskar", "salaam", "salam", "start",
    "नमस्ते", "नमस्कार", "हाय", "हेलो",
}
_YES = {"yes", "y", "haan", "ha", "han", "ok", "okay", "theek", "theek hai", "confirm", "pakka", "हाँ", "हां", "जी", "ठीक", "पक्का"}
_LANG = {
    "lang_en": "en",
    "english": "en",
    "en": "en",
    "lang_hi": "hi",
    "hindi": "hi",
    "हिन्दी": "hi",
    "हिंदी": "hi",
    "lang_hinglish": "hinglish",
    "hinglish": "hinglish",
}


def is_greeting(text: str) -> bool:
    raw = (text or "").strip().lower().strip(".!।")
    return raw in _GREETINGS


def chosen_lang(text: str) -> str | None:
    raw = (text or "").strip().lower().strip(".!।")
    return _LANG.get(raw)


def is_yes(text: str) -> bool:
    raw = (text or "").strip().lower().strip(".!।")
    return raw in _YES


def wants_language(text: str) -> bool:
    raw = (text or "").strip().lower()
    return raw in {"language", "lang", "bhasha", "भाषा", "change language"}


def wants_edit(text: str) -> bool:
    raw = (text or "").strip().lower()
    return raw in {"edit", "edit bill", "change bill", "bill badlo", "बिल बदलो", "edit last bill"}


def wants_report(text: str) -> bool:
    raw = (text or "").lower()
    keys = (
        "today", "aaj", "आज", "week", "hafte", "हफ्ते", "sales", "bikri", "बिक्री",
        "top item", "top items", "history", "report", "kitni bikri", "कितनी बिक्री",
    )
    return any(key in raw for key in keys)


def language_prompt() -> Outcome:
    return Outcome(
        [
            Outgoing(
                "buttons",
                body="Namaste. Bill Bolo makes a bill from a voice note.\nChoose a language.",
                buttons=[("lang_en", "English"), ("lang_hi", "हिन्दी"), ("lang_hinglish", "Hinglish")],
            )
        ]
    )


def instructions(lang: str) -> str:
    if lang == "hi":
        return (
            "बिल बनाने के लिए बिक्री का वॉइस नोट भेजिए। जैसे: दो किलो आटा, एक पारले-जी। टाइप भी कर सकते हैं।\n"
            "पहले ड्राफ्ट बिल आएगा। सही हो तो हाँ लिखिए। बदलना हो तो सुधार भेजिए।\n"
            "आपके पहले 5 बिल मुफ़्त हैं।\n"
            "बाद में भाषा बदलनी हो तो language लिखिए।"
        )
    if lang == "hinglish":
        return (
            "Bill ke liye sale ka voice note bhejiye. Jaise: do kilo atta, ek Parle-G. Type bhi kar sakte ho.\n"
            "Pehle draft bill aayega. Sahi ho to haan likhiye. Badalna ho to correction bhejiye.\n"
            "Aapke pehle 5 bill free hain.\n"
            "Baad mein language badalni ho to language likhiye."
        )
    return (
        "To make a bill, send a voice note of the sale. For example: two kilo atta, one Parle-G. You can also type it.\n"
        "You will get a draft bill first. Reply yes if it is right, or send a correction.\n"
        "Your first 5 bills are free.\n"
        "Send language later if you want to change it."
    )


def ask_hi(lang: str = "en") -> str:
    if lang == "hi":
        return "शुरू करने के लिए hi लिखिए।"
    if lang == "hinglish":
        return "Shuru karne ke liye hi likhiye."
    return "Send hi to start."


def confirm_prompt(lang: str) -> str:
    if lang == "hi":
        return "यह ड्राफ्ट बिल है। सही हो तो हाँ लिखिए, या सुधार भेजिए।"
    if lang == "hinglish":
        return "Yeh draft bill hai. Sahi ho to haan likhiye, ya correction bhejiye."
    return "This is a draft bill. Reply yes if it is right, or send a correction."


def trial_over(lang: str) -> str:
    # Payment collection is not built. This sentence is the placeholder for that later step.
    if lang == "hi":
        return "मुफ़्त ट्रायल खत्म हो गया है। पेमेंट अभी चालू नहीं है। और बिल के लिए सपोर्ट से पूछिए।"
    if lang == "hinglish":
        return "Free trial khatam ho gaya hai. Payment abhi on nahi hai. Aur bill ke liye support se poochiye."
    return "Your free trial is over. Payment is not open yet. Ask support if you need more bills."


def handle(conv: dict, phone: str, text: str, next_number) -> Outcome:
    customer = beta.touch_customer(phone)
    lang = customer.lang or conv.get("lang") or "en"
    raw = (text or "").strip()

    if not customer.onboarded:
        picked = chosen_lang(raw)
        if conv.get("greeted") and picked:
            return _set_language(conv, phone, picked)
        if is_greeting(raw):
            conv["greeted"] = True
            return language_prompt()
        if conv.get("greeted"):
            return language_prompt()
        return Outcome([Outgoing("text", ask_hi())])

    if wants_language(raw):
        conv["awaiting_lang"] = True
        return language_prompt()
    picked = chosen_lang(raw)
    if picked and conv.get("awaiting_lang"):
        return _set_language(conv, phone, picked)

    if wants_report(raw):
        return Outcome([Outgoing("text", report_answer(phone, raw, lang))])

    if wants_edit(raw):
        last = beta.last_bill(phone)
        if last is None:
            return Outcome([Outgoing("text", _say(lang, "No bill yet.", "Abhi koi bill nahi.", "अभी कोई बिल नहीं है।"))])
        conv["editing"] = last.number
        conv["edit_bill"] = json.loads(last.bill_json or "{}")
        return Outcome([Outgoing("text", _edit_help(lang, last.number))])

    if conv.get("editing"):
        return _edit(conv, phone, raw, lang)

    if conv.get("draft") and is_yes(raw):
        return _confirm(conv, phone, lang, next_number)

    if conv.get("phase") == "asking" or not conv.get("draft") or not is_yes(raw):
        if conv.get("draft"):
            conv["lines"] = [dict(line) for line in (conv["draft"].get("lines") or [])]
            conv["customer"] = dict(conv["draft"].get("customer") or conv.get("customer") or {})
            conv["keep_lines"] = True
        outcome = step(conv, raw, lang, lambda: 0)
        conv.pop("keep_lines", None)
        if not conv.get("lines") and not outcome.bill and not conv.get("pending"):
            conv["draft"] = None
        if outcome.bill:
            conv["draft"] = outcome.bill
            conv["phase"] = "confirm"
            summary = next((m.body for m in outcome.messages if m.kind == "text"), "")
            summary = summary.replace("Bill 0", "Draft bill").replace("बिल 0", "ड्राफ्ट बिल")
            return Outcome([Outgoing("text", summary), Outgoing("text", confirm_prompt(lang))])
        return outcome

    return Outcome([Outgoing("text", confirm_prompt(lang))])


def _set_language(conv: dict, phone: str, lang: str) -> Outcome:
    beta.save_customer(phone, lang=lang, onboarded=1)
    conv["lang"] = lang
    conv["awaiting_lang"] = False
    conv["phase"] = "ready"
    beta.log_activity(phone, "language", lang)
    return Outcome([Outgoing("text", instructions(lang))])


def _confirm(conv: dict, phone: str, lang: str, next_number) -> Outcome:
    customer = beta.touch_customer(phone)
    if beta.trial_left(customer) <= 0:
        beta.log_activity(phone, "trial", beta.PAYMENT_PLACEHOLDER)
        return Outcome([Outgoing("text", trial_over(lang))])
    draft = conv.get("draft") or {}
    number = int(next_number())
    outcome = bill_outcome(
        list(draft.get("lines") or []),
        unpriced=list(draft.get("unpriced") or []),
        created=draft.get("created") or "",
        customer=dict(draft.get("customer") or {}),
        discount_kind=draft.get("discount_kind") or "",
        discount_value=str(draft.get("discount_value") or "0"),
        gst_mode=draft.get("gst_mode") or "inclusive",
        lang=lang,
        number=number,
    )
    total = (outcome.order or {}).get("total") or "0.00"
    beta.record_confirmed_bill(phone, outcome.bill or draft, total)
    beta.log_activity(phone, "bill", f"Confirmed bill {number}, total {total}")
    conv["draft"] = None
    conv["phase"] = "ready"
    conv["lines"] = []
    return outcome


def _edit(conv: dict, phone: str, text: str, lang: str) -> Outcome:
    bill = dict(conv.get("edit_bill") or {})
    lines = [dict(line) for line in bill.get("lines") or []]
    raw = text.strip()
    if is_yes(raw) or raw.lower() in {"done", "send", "bhejo", "भेजो"}:
        number = int(bill.get("number") or conv.get("editing") or 0)
        outcome = bill_outcome(
            lines,
            unpriced=list(bill.get("unpriced") or []),
            created=bill.get("created") or "",
            customer=dict(bill.get("customer") or {}),
            discount_kind=bill.get("discount_kind") or "",
            discount_value=str(bill.get("discount_value") or "0"),
            gst_mode=bill.get("gst_mode") or "inclusive",
            lang=lang,
            number=number,
        )
        bill["lines"] = lines
        total = (outcome.order or {}).get("total") or "0.00"
        beta.replace_bill(phone, number, {**bill, "lines": lines, "number": number}, total)
        beta.log_activity(phone, "edit", f"Updated bill {number}, total {total}")
        conv["editing"] = None
        conv["edit_bill"] = None
        return outcome

    changed = _apply_edit(lines, bill, raw)
    if not changed:
        return Outcome([Outgoing("text", _edit_help(lang, int(bill.get("number") or 0)))])
    conv["edit_bill"] = bill
    preview = bill_outcome(
        lines,
        unpriced=[],
        created=bill.get("created") or "",
        customer=dict(bill.get("customer") or {}),
        discount_kind=bill.get("discount_kind") or "",
        discount_value=str(bill.get("discount_value") or "0"),
        gst_mode=bill.get("gst_mode") or "inclusive",
        lang=lang,
        number=int(bill.get("number") or 0),
    )
    summary = next((m.body for m in preview.messages if m.kind == "text"), "")
    return Outcome([Outgoing("text", summary), Outgoing("text", _say(lang, "Reply yes to send the updated bill.", "Updated bill bhejne ke liye haan likhiye.", "अपडेट बिल भेजने के लिए हाँ लिखिए।"))])


def _apply_edit(lines: list[dict], bill: dict, text: str) -> bool:
    raw = text.strip()
    lower = raw.lower()
    name_match = re.search(r"(?:customer(?: name)?|grahak|ग्राहक)\s+(.+)", raw, re.I)
    if name_match:
        bill["customer"] = {**(bill.get("customer") or {}), "name": name_match.group(1).strip()[:160]}
        return True
    remove = re.search(r"(?:remove|hatao|हटाओ|delete)\s+(.+)", raw, re.I)
    if not remove:
        remove = re.search(r"(.+?)\s+(?:hatao|हटाओ|hata do|remove|nikaal do)", raw, re.I)
    if remove:
        needle = remove.group(1).strip().lower().replace("-", " ")
        needle = re.sub(r"^(?:no|nahi|nahin)\s+", "", needle)
        kept = [
            line
            for line in lines
            if needle not in str(line.get("name") or "").lower().replace("-", " ")
            and needle not in str(line.get("heard") or "").lower().replace("-", " ")
        ]
        if len(kept) != len(lines):
            lines[:] = kept
            bill["lines"] = lines
            return True
    qty = re.search(r"(?:change|qty|quantity)?\s*(.+?)\s+(?:quantity|qty)?\s*(?:to|=)?\s*(\d+(?:\.\d+)?)\s*$", lower)
    price = re.search(r"(?:price|rate|daam)\s+(?:of\s+)?(.+?)\s+(\d+(?:\.\d+)?)\s*$", lower)
    if price:
        needle, amount = price.group(1).strip(), price.group(2)
        for line in lines:
            if needle in str(line.get("name") or "").lower():
                line["unit_price"] = money_str(D(amount))
                bill["lines"] = lines
                return True
    if qty:
        needle, amount = qty.group(1).strip(), qty.group(2)
        needle = re.sub(r"\b(change|quantity|qty|to)\b", "", needle).strip()
        for line in lines:
            if needle and needle in str(line.get("name") or "").lower():
                line["qty"] = amount
                bill["lines"] = lines
                return True
    rename = re.search(r"(?:rename|item)\s+(.+?)\s+(?:to)\s+(.+)", raw, re.I)
    if rename:
        needle, new_name = rename.group(1).strip().lower(), rename.group(2).strip()
        for line in lines:
            if needle in str(line.get("name") or "").lower():
                line["name"] = new_name[:160]
                bill["lines"] = lines
                return True
    return False


def report_answer(phone: str, question: str, lang: str) -> str:
    rows = beta.bills_for(phone)
    today = datetime.now(IST).date()
    raw = question.lower()
    if "history" in raw or "पिछले बिल" in question or "pichle bill" in raw:
        if not rows:
            return _say(lang, "No bills yet.", "Abhi koi bill nahi.", "अभी कोई बिल नहीं है।")
        lines = [f"#{row.number}  ₹{row.total}  {row.created_at[:16]}" for row in rows[:8]]
        return _say(lang, "Recent bills:", "Haal ke bill:", "हाल के बिल:") + "\n" + "\n".join(lines)
    if "top" in raw:
        counts: dict[str, float] = {}
        for row in rows:
            for line in json.loads(row.lines_json or "[]"):
                name = str(line.get("name") or "Item")
                counts[name] = counts.get(name, 0) + float(line.get("qty") or 0)
        top = sorted(counts.items(), key=lambda item: item[1], reverse=True)[:5]
        if not top:
            return _say(lang, "No items sold yet.", "Abhi koi item nahi bika.", "अभी कोई सामान नहीं बिका।")
        body = "\n".join(f"{name}: {qty:g}" for name, qty in top)
        return _say(lang, "Top items:", "Top items:", "सबसे ज़्यादा बिके:") + "\n" + body
    start = today
    label_en, label_hg, label_hi = "Today", "Aaj", "आज"
    if "week" in raw or "hafte" in raw or "हफ्ते" in question:
        start = today - timedelta(days=today.weekday())
        label_en, label_hg, label_hi = "This week", "Is hafte", "इस हफ़्ते"
    total = D(0)
    count = 0
    for row in rows:
        try:
            day = datetime.fromisoformat(row.created_at).date()
        except ValueError:
            continue
        if day >= start:
            total += D(row.total or "0")
            count += 1
    amount = money_str(total)
    if lang == "hi":
        return f"{label_hi}: {count} बिल, कुल ₹{amount}"
    if lang == "hinglish":
        return f"{label_hg}: {count} bill, kul ₹{amount}"
    return f"{label_en}: {count} bills, total ₹{amount}"


def _edit_help(lang: str, number: int) -> str:
    if lang == "hi":
        return f"बिल {number} बदल रहे हैं। लिखिए: atta quantity 3, price of atta 50, remove Parle-G, customer name Ramesh. फिर हाँ लिखिए।"
    if lang == "hinglish":
        return f"Bill {number} badal rahe ho. Likhiye: atta quantity 3, price of atta 50, remove Parle-G, customer name Ramesh. Phir haan likhiye."
    return f"Editing bill {number}. Send: atta quantity 3, price of atta 50, remove Parle-G, or customer name Ramesh. Then reply yes."


def _say(lang: str, en: str, hinglish: str, hi: str) -> str:
    return {"hi": hi, "hinglish": hinglish}.get(lang, en)
