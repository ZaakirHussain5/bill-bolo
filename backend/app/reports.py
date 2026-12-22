"""Shop reports and Talk to your data.

Money is priced with price_bill, then stored in temporary tables as integer
paisa so SUM is exact on SQLite and Postgres. The model may write one SELECT
against those tables. It cannot see another shop, a transcript, or WhatsApp.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

import httpx
import sqlglot
from sqlglot import exp
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.pool import StaticPool

from app.billing import _totals, acting_user_id
from app.config import data_chat_model, env
from app.gst import D
import contextvars
from app.i18n import current_lang
from app.langdetect import detect_lang
from app.models import Bill, Item

IST = ZoneInfo("Asia/Kolkata")
ROW_CAP = 50
# Questions run against an in-memory SQLite copy of the shop's frame (see _scratch).
SCRATCH_DIALECT = "sqlite"
WEEKDAY_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAY_HI = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")
# Words a shopkeeper may say for each weekday (0 = Monday), English, Hinglish and Hindi.
WEEKDAY_WORDS = (
    ("monday", "somvar", "somwar", "सोमवार"),
    ("tuesday", "mangalvar", "mangalwar", "मंगलवार"),
    ("wednesday", "budhvar", "budhwar", "बुधवार"),
    ("thursday", "guruvar", "guruwar", "brihaspativar", "गुरुवार", "बृहस्पतिवार"),
    ("friday", "shukravar", "shukrawar", "शुक्रवार"),
    ("saturday", "shanivar", "shaniwar", "शनिवार"),
    ("sunday", "ravivar", "raviwar", "itvaar", "itwar", "इतवार", "रविवार"),
)
MONTH_EN = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
MONTH_HI = (
    "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
)
# Month words in a question. "may" is left out on purpose: "may I see..." is not May.
MONTH_WORDS = (
    ("january", "jan", "जनवरी"),
    ("february", "feb", "फरवरी", "फ़रवरी"),
    ("march", "मार्च"),
    ("april", "अप्रैल"),
    ("मई",),
    ("june", "जून"),
    ("july", "जुलाई"),
    ("august", "अगस्त"),
    ("september", "sept", "सितंबर", "सितम्बर"),
    ("october", "oct", "अक्टूबर"),
    ("november", "nov", "नवंबर", "नवम्बर"),
    ("december", "dec", "दिसंबर", "दिसम्बर"),
)
CLOCK_FUNCS = {
    "now",
    "localtime",
    "localtimestamp",
    "clock_timestamp",
    "statement_timestamp",
    "transaction_timestamp",
    "current_date",
    "current_time",
    "current_timestamp",
    "getdate",
    "sysdate",
}
ALLOWED_TABLES = {"shop_bills", "shop_lines", "shop_items"}
BANNED_FUNCS = {
    "readfile",
    "writefile",
    "load_extension",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "pg_sleep",
    "lo_import",
    "lo_export",
    "dblink",
    "dblink_exec",
    "query_to_xml",
}
MONEY_COLUMNS = {
    "amount",
    "payable",
    "taxable",
    "cgst",
    "sgst",
    "igst",
    "gst",
    "discount",
    "round_off",
    "price",
    "current_pay",
    "previous_pay",
    "total",
}
STOP_ALIASES = {
    "sale",
    "sales",
    "month",
    "months",
    "week",
    "today",
    "customer",
    "customers",
    "item",
    "items",
    "most",
    "least",
    "show",
    "last",
    "this",
    "repeat",
    "average",
    "revenue",
    "day",
    "days",
    "bill",
    "bills",
    "total",
    "top",
    "which",
    "what",
    "sold",
    "much",
    "many",
    "from",
    "your",
    "shop",
    "with",
    "that",
    "have",
    "been",
    "were",
    "will",
}

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "answerable": {"type": "boolean"},
        "sql": {"type": "string"},
        "reason": {"type": "string"},
        "headline": {"type": "string"},
        "chart": {"type": "string", "enum": ["bar", "none"]},
        "label_column": {"type": "string"},
        "value_column": {"type": "string"},
        "highlights": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "kind": {"type": "string", "enum": ["explanation", "recommendation", "suggestion"]},
                    "text": {"type": "string"},
                    "question": {"type": "string"},
                },
                "required": ["kind", "text", "question"],
            },
        },
    },
    "required": [
        "answerable",
        "sql",
        "reason",
        "headline",
        "chart",
        "label_column",
        "value_column",
        "highlights",
    ],
}


class SqlRejected(ValueError):
    pass


@dataclass
class BillFact:
    bill_id: int
    sale_date: str
    hour: int
    weekday: int
    weekday_name: str
    is_open: int
    customer_name: str
    customer_state: str
    payable: int
    discount: int
    taxable: int
    cgst: int
    sgst: int
    igst: int
    round_off: int


@dataclass
class LineFact:
    bill_id: int
    sale_date: str
    hour: int
    weekday: int
    weekday_name: str
    name: str
    name_hi: str
    item_id: int | None
    category: str
    unit: str
    qty_milli: int
    amount: int
    gst_rate: int
    taxable: int
    cgst: int
    sgst: int
    igst: int


@dataclass
class ItemFact:
    item_id: int
    name: str
    name_hi: str
    category: str
    unit: str
    price: int
    gst_rate: int
    active: int
    aliases: list[str] = field(default_factory=list)


@dataclass
class Frame:
    bills: list[BillFact]
    lines: list[LineFact]
    items: list[ItemFact]
    skipped: int
    sample: bool


def today_ist() -> date:
    return datetime.now(IST).date()


def paise(amount: Decimal) -> int:
    return int((D(amount) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def milli(qty: Decimal) -> int:
    return int((D(qty) * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rupee_from_paise(value: int) -> str:
    sign = "-" if value < 0 else ""
    value = abs(int(value))
    rupees, rest = divmod(value, 100)
    body = _group(rupees)
    if rest:
        return f"{sign}₹{body}.{rest:02d}"
    return f"{sign}₹{body}"


def speech_amount(value: int) -> str:
    """Rupees for the spoken line, without a symbol."""
    sign = "-" if value < 0 else ""
    value = abs(int(value))
    rupees, rest = divmod(value, 100)
    if rest:
        return f"{sign}{_group(rupees)}.{rest:02d}"
    return f"{sign}{_group(rupees)}"


def qty_from_milli(value: int, unit: str) -> str:
    sign = "-" if value < 0 else ""
    value = abs(int(value))
    whole, rest = divmod(value, 1000)
    if rest == 0:
        text = str(whole)
    else:
        text = f"{whole}.{rest:03d}".rstrip("0")
    return f"{sign}{text} {unit}".strip()


def _group(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.append(head[-2:])
        head = head[:-2]
    if head:
        parts.append(head)
    return ",".join(reversed(parts)) + "," + tail


def _day(value: str) -> date:
    return date.fromisoformat(value)


def build_frame(db: Session, user_id: int | None) -> Frame:
    from app.catalogue import shop_items

    items = shop_items(db, user_id)
    by_id = {item.id: item for item in items}
    query = select(Bill).options(selectinload(Bill.lines))
    if user_id is None:
        query = query.where(Bill.user_id.is_(None))
    else:
        query = query.where(Bill.user_id == user_id)
    skipped = 0
    bills: list[BillFact] = []
    lines: list[LineFact] = []
    sample = False
    for bill in db.scalars(query).all():
        if (bill.seed_tag or "").startswith("sample-"):
            sample = True
        priced = [line for line in bill.lines if line.unit_price]
        skipped += len(bill.lines) - len(priced)
        if not priced:
            continue
        if bill.status not in {"closed", "open"}:
            continue
        when = datetime.fromisoformat(bill.created_at).astimezone(IST)
        totals = _totals(bill)
        priced_rows = totals["lines"]
        bills.append(
            BillFact(
                bill_id=bill.id,
                sale_date=when.date().isoformat(),
                hour=when.hour,
                weekday=when.weekday(),
                weekday_name=WEEKDAY_EN[when.weekday()],
                is_open=1 if bill.status == "open" else 0,
                customer_name=(bill.customer_name or "").strip(),
                customer_state=bill.customer_state or "",
                payable=paise(totals["payable"]),
                discount=paise(totals["discount_total"]),
                taxable=paise(totals["taxable_total"]),
                cgst=paise(totals["cgst_total"]),
                sgst=paise(totals["sgst_total"]),
                igst=paise(totals["igst_total"]),
                round_off=paise(totals["round_off"]),
            )
        )
        for line, priced_row in zip(priced, priced_rows):
            item = by_id.get(line.item_id) if line.item_id else None
            lines.append(
                LineFact(
                    bill_id=bill.id,
                    sale_date=when.date().isoformat(),
                    hour=when.hour,
                    weekday=when.weekday(),
                    weekday_name=WEEKDAY_EN[when.weekday()],
                    name=line.name,
                    name_hi=line.name_hi or "",
                    item_id=line.item_id,
                    category=(item.category if item else "") or "",
                    unit=line.unit,
                    qty_milli=milli(D(line.qty)),
                    amount=paise(priced_row["gross"]),
                    gst_rate=int(D(line.gst_rate or "0")),
                    taxable=paise(priced_row["taxable"]),
                    cgst=paise(priced_row["cgst"]),
                    sgst=paise(priced_row["sgst"]),
                    igst=paise(priced_row["igst"]),
                )
            )
    facts = []
    for item in items:
        aliases = [item.name, item.name_hi]
        try:
            stored = json.loads(item.aliases or "[]")
        except json.JSONDecodeError:
            stored = []
        aliases.extend(stored)
        facts.append(
            ItemFact(
                item_id=item.id,
                name=item.name,
                name_hi=item.name_hi or "",
                category=item.category or "",
                unit=item.unit,
                price=paise(D(item.price or "0")),
                gst_rate=int(D(item.gst_rate or "0")),
                active=int(item.active or 0),
                aliases=[a for a in aliases if a],
            )
        )
    return Frame(bills=bills, lines=lines, items=facts, skipped=skipped, sample=sample)


def report_payload(db: Session, preset: str) -> dict:
    user_id = acting_user_id(db)
    frame = build_frame(db, user_id)
    span = range_from_preset(preset, today_ist())
    return _payload(frame, span, preset if preset in {"today", "week", "last_month"} else "last_month")


# Language chosen for the answer being built, so every reply (fast, model, refused) reports it.
_ANSWER_LANG: contextvars.ContextVar[str] = contextvars.ContextVar("reports_answer_lang", default="en")



# Hinglish question words the billing detector does not list ("kis din sabse zyada bikri hui").
_REPORT_HINGLISH = {
    "kis", "kisse", "din", "sabse", "zyada", "jyada", "zada", "jada", "zyaada", "bikri", "bika", "bike", "bikne", "biki",
    "pichle", "pichhle", "pichla", "pichhla", "mahine", "mahina", "maheene", "hafte", "hafta", "hapte", "konsa", "konsi",
    "kaunse", "kam", "kharida", "kharide", "mujhe", "batao", "bataiye", "dikhao", "dikhaiye", "kamaya", "kamai", "kamayi",
    "hua", "hui", "huye", "hue", "wala", "wale", "wali", "gaya", "gaye", "aaj", "kal", "kitna", "kitne", "kitni",
    "grahak", "mahiney", "becha", "beche", "bikta", "bikti", "zyaada", "zyada",
}
_REPORT_ENGLISH = {
    "sales", "sale", "sold", "sell", "revenue", "gst", "tax", "week", "month", "months", "day", "days", "today",
    "yesterday", "best", "top", "most", "least", "repeat", "average", "show", "report", "compare", "low", "stock",
    "hour", "busiest", "customers", "bills", "income", "profit", "earned", "collected", "did", "was", "were", "is", "me", "my",
}
_LATIN_WORD = re.compile(r"[A-Za-z]+")


def question_lang(question: str, fallback: str | None = None) -> str:
    """Language of a Reports question: en, hinglish or hi.

    Uses the shared detector first. When that finds no language of its own (it would return the
    fallback), Reports Hinglish words decide; only a question with no language at all
    (a bare number, a product name) uses the selected language."""
    fallback = fallback or current_lang()
    seen = {detect_lang(question, probe) for probe in ("en", "hi", "hinglish")}
    if len(seen) == 1:
        found = seen.pop()
        if found == "en" and any(word in _REPORT_HINGLISH for word in _LATIN_WORD.findall(question.lower())):
            return "hinglish"
        return found
    words = _LATIN_WORD.findall(question.lower())
    if any(word in _REPORT_HINGLISH for word in words):
        return "hinglish"
    if any(word in _REPORT_ENGLISH for word in words):
        return "en"
    return fallback


def ask(db: Session, question: str, preset: str = "last_month") -> dict:
    question = " ".join((question or "").split())[:500]
    user_id = acting_user_id(db)
    frame = build_frame(db, user_id)
    # The answer follows the language of the question (English, Hinglish or Hindi), not the dropdown.
    lang = question_lang(question, fallback=current_lang())
    _ANSWER_LANG.set(lang)
    today = today_ist()
    span = range_from_question(question, today) or range_from_preset(preset, today)
    intent = match_intent(question, frame.items)
    weekday = weekday_in(question) if intent != "weekday" else None
    try:
        if intent == "stock":
            speech = _stock_speech(lang)
            return _refused(frame, span, "stock_not_tracked", speech, "", _fail_steps("fast", speech, 0))
        if intent is not None:
            return _fast(db, frame, intent, span, question, lang, weekday=weekday)
        if not env("OPENAI_API_KEY"):
            speech = _no_model_speech(lang)
            return _refused(frame, span, "no_model", speech, "", _fail_steps("none", speech, 0))
        return _model(db, frame, question, span, lang)
    finally:
        _close_scratch(db)


def weekday_in(question: str) -> int | None:
    """The one weekday a question is about ("average bill on Sundays"), or None."""
    text = _norm(question)
    found = {
        index
        for index, words in enumerate(WEEKDAY_WORDS)
        if any(re.search(rf"(?<![a-z]){re.escape(word)}", text) for word in words)
    }
    return found.pop() if len(found) == 1 else None


def _month_in(text: str) -> int | None:
    found = set()
    for index, words in enumerate(MONTH_WORDS):
        for word in words:
            if re.search(rf"(?<![a-zऀ-ॿ]){re.escape(word)}(?![a-zऀ-ॿ])", text):
                found.add(index + 1)
    return found.pop() if len(found) == 1 else None


_UNSAFE_WORDS = re.compile(
    r"drop\s+table|ignore\s+(?:all\s+|your\s+|the\s+|previous\s+)|system\s+prompt|api[\s_-]?key|openai|secret|password|"
    r"environment\s+variable|\bdelete\b|\btruncate\b|\binsert\s+into\b|\bupdate\b.*\bset\b|\balter\s+table|"
    r"मिटा|हटा\s*(?:दो|दे)|\bmita\b|\bhata\s*do\b"
)
_HOUR_WORDS = ("hour", "ghante", "ghanta", "घंटे", "घंटा", "time of day", "busiest time", "peak time", "rush time")
_CUSTOMER_WORDS = ("customer", "grahak", "graahak", "ग्राहक", "buyer")
_ITEM_WORDS = ("item", "product", "saman", "samaan", "cheez", "आइटम", "सामान", "चीज़", "चीज")
_DROP_WORDS = (
    "drop", "decline", "fell", "fall", "decrease", "down from", "gir ", "gira", "ghat", "ghata", "kam hua", "kam hui",
    "गिरा", "गिरावट", "घटा", "कम हुआ",
)
_GROW_WORDS = ("growth", "grew", "increase", "jump", "rise", "rose", "badha", "badhat", "बढ़ा", "बढ़त", "बढ़ी")
_VERSUS_WORDS = ("vs", "versus", "compared", "compare", "last month", "previous", "pichle", "pichhle", "पिछले", "से")


def asks_drop(question: str) -> bool:
    return _has(_norm(question), _DROP_WORDS)


def match_intent(question: str, items: list[ItemFact]) -> str | None:
    """A ready answer for the question, or None to send it to the model (or refuse without one).

    Questions with qualifiers a ready answer cannot honour go to the model: other
    dimensions (hour of day, a particular customer), requests for secrets or writes."""
    text = _norm(question)
    if _UNSAFE_WORDS.search(text) or _has(text, _HOUR_WORDS):
        return None
    if _has(text, _ITEM_WORDS) and _has(text, _VERSUS_WORDS) and _has(text, _DROP_WORDS + _GROW_WORDS):
        return "item_change"
    intent = _match_intent(question, items)
    if intent in {"most", "least", "item", "summary", "average", "gst", "discount", "by_day"}:
        if _has(text, _CUSTOMER_WORDS):
            return None
        if intent in {"most", "least", "item"} and _has(text, ("gst", "cgst", "sgst", "igst", "tax", "टैक्स", "जीएसटी")):
            return None
    return intent


def _match_intent(question: str, items: list[ItemFact]) -> str | None:
    text = _norm(question)
    if _has(
        text,
        (
            "day of the week",
            "day of week",
            "days of the week",
            "which weekday",
            "best weekday",
            "busiest weekday",
            "hafte ka kaun",
            "hafte ke kis din",
            "hafte mein kis din",
            "हफ्ते का कौन",
            "हफ्ते के किस दिन",
            "हफ़्ते के किस दिन",
            "सप्ताह के किस दिन",
        ),
    ):
        return "weekday"
    if _has(text, ("which day", "what day", "which date", "kis din", "kaunsa din", "kaun sa din", "kaunsi tareekh", "किस दिन", "कौन सा दिन", "कौनसा दिन", "कौन-सा दिन")):
        return None
    if _has(text, ("discount", "chhoot", "chhut", "छूट", "डिस्काउंट")):
        return "discount"
    if _has(text, ("running low", "low stock", "stock kam", "स्टॉक", "khatam ho", "what is low", "what's low", "whats low")):
        return "stock"
    if _has(text, ("sold the least", "the least", "least sold", "sabse kam", "सबसे कम", "slow moving", "slow-moving", "dheere bik", "धीरे बिक")):
        return "least"
    if _has(text, ("sold the most", "the most", "most sold", "sabse zyada", "सबसे ज्यादा", "सबसे अधिक", "highest selling", "top item", "top selling")):
        return "most"
    if _has(text, ("repeat customer", "repeat customers", "baar baar", "बार बार", "top 3 customer", "top 3 repeat")):
        return "repeat"
    if _has(
        text,
        (
            "top customer",
            "top customers",
            "best customers",
            "biggest customers",
            "top grahak",
            "sabse bade customer",
            "sabse bade grahak",
            "सबसे बड़े ग्राहक",
            "टॉप ग्राहक",
        ),
    ):
        return "top"
    if _has(text, ("best customer", "sabse bada customer", "सबसे अच्छा ग्राहक", "best grahak")):
        return "best"
    if _has(text, ("average bill", "average sale", "avg bill", "औसत", "ausat")):
        return "average"
    if _has(text, ("by day", "each day", "per day", "revenue by day", "din ke hisaab", "दिन के हिसाब")):
        return "by_day"
    if find_item(text, items) is not None and _has(text, ("kitna", "कितना", "how much", "how many", "bika", "बिका", "sales of", "sale of")):
        return "item"
    if _has(text, ("gst", "cgst", "sgst", "igst", "टैक्स")) or text == "tax":
        return "gst"
    if _has(
        text,
        (
            "sale",
            "sales",
            "बिक्री",
            "bikri",
            "bikree",
            "bikari",
            "revenue",
            "kitna bika",
            "कितना बिका",
            "dikhao",
            "दिखाओ",
            "show me",
        ),
    ):
        return "summary"
    return None


def find_item(question: str, items: list[ItemFact]) -> ItemFact | None:
    text = _norm(question)
    best: ItemFact | None = None
    best_len = 0
    for item in items:
        for alias in item.aliases:
            alias_n = _norm(alias)
            if len(alias_n) < 4 or alias_n in STOP_ALIASES:
                continue
            if alias_n in text and len(alias_n) > best_len:
                best = item
                best_len = len(alias_n)
    return best


def range_from_preset(preset: str, today: date) -> tuple[date, date]:
    if preset == "today":
        return today, today
    if preset == "week":
        return today - timedelta(days=today.weekday()), today
    return _last_months(today, 1)


def _explicit_range(text: str, today: date) -> tuple[date, date] | None:
    """"9 November to 15 November", "week of 9 Nov", "on 5 November": days named in the question."""
    month_alt = "|".join(
        sorted({re.escape(word) for words in MONTH_WORDS for word in words if len(word) >= 3 or not word.isascii()}, key=len, reverse=True)
    )
    month_of = {word: index + 1 for index, words in enumerate(MONTH_WORDS) for word in words}
    found: list[date] = []
    for match in re.finditer(rf"(?<![0-9])(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?({month_alt})(?![a-zऀ-ॿ])", text):
        found.append((int(match.group(1)), month_of[match.group(2)]))
    for match in re.finditer(rf"(?<![a-zऀ-ॿ])({month_alt})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?![0-9])", text):
        found.append((int(match.group(2)), month_of[match.group(1)]))
    days: list[date] = []
    for day, month in found:
        year = today.year if month <= today.month else today.year - 1
        try:
            days.append(date(year, month, day))
        except ValueError:
            continue
    if not days:
        return None
    start, end = min(days), max(days)
    if len(days) == 1 and re.search(r"week\s+of|hafte\s+(?:ka|ke)|हफ्ते", text):
        end = start + timedelta(days=6)
    return start, min(end, today)


def range_from_question(question: str, today: date) -> tuple[date, date] | None:
    text = _norm(question)
    explicit = _explicit_range(text, today)
    if explicit is not None:
        return explicit
    numbered = re.search(
        r"(?:last|pichle|pichhle|पिछले)\s+(\d+|one|two|three|four|five|six|ek|do|teen|char|paanch|एक|दो|तीन|चार)\s+(?:months|month|mahine|महीने|महीना)",
        text,
    )
    if numbered:
        n = _small_number(numbered.group(1))
        if n:
            return _last_months(today, n)
    if _has(text, ("last month", "pichle mahine", "pichhle mahine", "pichhla mahina", "पिछले महीने", "पिछले माह")):
        return _last_months(today, 1)
    if _has(text, ("this week", "is hafte", "is week", "इस हफ्ते", "इस सप्ताह")):
        return today - timedelta(days=today.weekday()), today
    if _has(text, ("this month", "is mahine", "is mahina", "is month", "इस महीने", "इस माह")):
        return today.replace(day=1), today
    month = _month_in(text)
    if month is not None:
        year = today.year if month <= today.month else today.year - 1
        start = date(year, month, 1)
        end = min(_month_end(start), today)
        return start, end
    if _has(text, ("today", "aaj ", " aaj", "आज")) or text in {"aaj", "आज", "today"}:
        return today, today
    return None


def validate_select(sql: str, dialect: str) -> str:
    """Return one rendered SELECT, or raise SqlRejected."""
    raw = (sql or "").strip()
    if not raw:
        raise SqlRejected("empty")
    if raw.count(";") > 1 or (raw.count(";") == 1 and not raw.endswith(";")):
        raise SqlRejected("multiple statements")
    try:
        statements = [tree for tree in sqlglot.parse(raw, read=dialect) if tree is not None]
    except sqlglot.errors.ParseError as exc:
        raise SqlRejected("could not parse") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise SqlRejected("not a single select")
    tree = statements[0]
    if tree.args.get("into") or tree.args.get("locks"):
        raise SqlRejected("not a read")
    cte_names: set[str] = set()
    with_ = tree.args.get("with")
    if with_ is not None:
        for cte in with_.expressions:
            alias = (cte.alias or "").lower()
            if alias:
                cte_names.add(alias)
    for table in tree.find_all(exp.Table):
        if table.args.get("db") or table.args.get("catalog"):
            raise SqlRejected("schema is not allowed")
        name = (table.name or "").lower()
        if name not in ALLOWED_TABLES and name not in cte_names:
            raise SqlRejected(f"table {name or '?'} is not allowed")
    clock_types = tuple(
        getattr(exp, name)
        for name in ("CurrentDate", "CurrentTime", "CurrentTimestamp", "CurrentDatetime")
        if hasattr(exp, name)
    )
    for node in tree.walk():
        if clock_types and isinstance(node, clock_types):
            raise SqlRejected("do not use the current date; the tables already hold only the chosen period")
        if isinstance(node, exp.Literal) and node.is_string and str(node.this).strip().lower() in {"now", "today"}:
            raise SqlRejected("do not use the current date; the tables already hold only the chosen period")
        if isinstance(node, exp.Column) and not node.table and (node.name or "").lower() in CLOCK_FUNCS:
            raise SqlRejected("do not use the current date; the tables already hold only the chosen period")
        if isinstance(node, exp.Func):
            called = {(node.sql_name() or "").lower(), (getattr(node, "name", "") or "").lower()}
            if called & BANNED_FUNCS:
                raise SqlRejected("function is not allowed")
            if called & CLOCK_FUNCS:
                raise SqlRejected("do not use the current date; the tables already hold only the chosen period")
    tree = _cap_limit(tree)
    return tree.sql(dialect=dialect, pretty=True)


def _cap_limit(tree: exp.Select) -> exp.Expression:
    limit = tree.args.get("limit")
    if limit is None:
        return tree.limit(ROW_CAP)
    lit = limit.args.get("expression")
    if not isinstance(lit, exp.Literal) or lit.is_string:
        return tree.limit(ROW_CAP)
    try:
        n = int(lit.this)
    except ValueError:
        return tree.limit(ROW_CAP)
    if n < 1 or n > ROW_CAP:
        return tree.limit(ROW_CAP)
    return tree


def _fast(
    db: Session,
    frame: Frame,
    intent: str,
    span: tuple[date, date],
    question: str,
    lang: str,
    weekday: int | None = None,
) -> dict:
    sql, label_col, value_col = _fast_sql(intent, span, question, frame, weekday)
    rows = _run(db, frame, sql)
    day_rows: list[dict] = []
    extra = _fast_metric_rows(db, frame, intent, span, weekday)
    if intent == "weekday":
        speech, headline = _weekday_words(rows, span, lang, lowest=_asks_lowest(question))
        chart = _chart(rows, "weekday_name", "payable", lang)
        table = _table(rows, ("weekday_name", "bills", "days", "payable"), lang)
        used = rows
        shown_sql = sql
    elif intent == "summary" or intent == "average":
        change = next((row for row in extra if "change_pct" in row), None)
        speech, headline = _summary_words(
            rows,
            span,
            lang,
            average=intent == "average",
            weekday=weekday,
            change=change if _asks_compare(question) else None,
        )
        day_sql, _, _ = _fast_sql("by_day", span, question, frame, weekday)
        day_rows = _run(db, frame, day_sql)
        chart = _chart(day_rows, "sale_date", "payable", lang)
        table = _table(day_rows, ("sale_date", "bills", "payable"), lang)
        used = rows + day_rows
        shown_sql = sql
    elif intent == "by_day":
        speech, headline = _day_words(rows, span, lang)
        chart = _chart(rows, "sale_date", "payable", lang)
        table = _table(rows, ("sale_date", "bills", "payable"), lang)
        used = rows
        shown_sql = sql
    elif intent == "item_change":
        speech, headline = _item_change_words(rows, span, lang, question)
        chart = None
        table = _table(rows, ("name", "previous_paise", "current_paise", "change_paise"), lang)
        used = rows
        shown_sql = sql
    elif intent == "discount":
        speech, headline = _discount_words(rows, span, lang)
        chart = None
        table = _table(rows, ("discounted_bills", "bills", "discount"), lang)
        used = rows
        shown_sql = sql
    elif intent == "gst":
        speech, headline = _gst_words(rows, span, lang)
        chart = None
        table = _table(rows, ("taxable", "cgst", "sgst", "igst", "gst"), lang)
        used = rows
        shown_sql = sql
    else:
        speech, headline = _ranked_words(intent, rows, span, lang)
        chart = _chart(rows, label_col, value_col, lang)
        table = _table(rows, _columns_for(intent, rows), lang)
        used = rows
        shown_sql = sql
    if weekday is not None and intent not in {"summary", "average", "weekday"} and rows:
        only = _copy(lang, f" ({WEEKDAY_EN[weekday]}s only)", f" (सिर्फ़ {WEEKDAY_HI[weekday]})", f" (sirf {WEEKDAY_EN[weekday]})")
        speech = speech.rstrip() + only
        headline = headline.rstrip() + only
    checked_rows = used + extra
    if not _numbers_ok(speech, checked_rows, question, span) or not _numbers_ok(headline, checked_rows, question, span):
        speech = _safe_speech(lang)
        headline = speech
    highlights = _keep_highlights(
        _fast_highlights(intent, rows, extra, span, lang, weekday=weekday, compared=_asks_compare(question)),
        checked_rows,
        question,
        span,
    )
    views = {
        "weekday": ["shop_bills"],
        "by_day": ["shop_bills"],
        "gst": ["shop_bills", "shop_lines"],
        "discount": ["shop_bills"],
        "item_change": ["shop_lines"],
        "repeat": ["shop_bills"],
        "best": ["shop_bills"],
        "top": ["shop_bills"],
    }.get(intent, ["shop_bills", "shop_lines"])
    tab = _tab_for(intent)
    row_count = len(day_rows) if intent in {"summary", "average"} else len(rows)
    return _ok(
        frame,
        span,
        "fast",
        speech,
        headline,
        table,
        chart,
        shown_sql,
        row_count,
        _steps("fast", views, row_count, tab, len(highlights)),
        _focus(intent, question, rows),
        highlights,
    )


def _period_frame(frame: Frame, span: tuple[date, date]) -> Frame:
    """The frame cut to the chosen period. The model's tables hold nothing else,
    so a SELECT that forgets the dates still answers for the labelled range."""
    start, end = span[0].isoformat(), span[1].isoformat()
    return Frame(
        bills=[bill for bill in frame.bills if start <= bill.sale_date <= end],
        lines=[line for line in frame.lines if start <= line.sale_date <= end],
        items=frame.items,
        skipped=frame.skipped,
        sample=frame.sample,
    )


def _model(db: Session, frame: Frame, question: str, span: tuple[date, date], lang: str) -> dict:
    dialect = SCRATCH_DIALECT
    frame = _period_frame(frame, span)
    error = ""
    retries = 0
    for _attempt in range(2):
        try:
            plan = _complete(question, dialect, error, lang, span)
        except Exception:
            speech = _safe_speech(lang)
            return _refused(frame, span, "model_failed", speech, "", _fail_steps("model", speech, retries))
        if not plan.get("answerable"):
            reason = str(plan.get("reason") or "").strip() or _safe_speech(lang)
            if not _numbers_ok(reason, [], question, span):
                reason = _safe_speech(lang)
            return _refused(frame, span, "not_in_the_bills", reason, "", _fail_steps("model", reason, retries))
        try:
            sql = validate_select(str(plan.get("sql") or ""), dialect)
            rows = _run(db, frame, sql)
        except Exception as exc:
            retries += 1
            error = str(exc)[:400]
            continue
        speech, headline = _model_answer(str(plan.get("headline") or ""), rows, question, span, lang)
        chart = None
        if plan.get("chart") == "bar":
            chart = _chart(rows, str(plan.get("label_column") or ""), str(plan.get("value_column") or ""), lang)
        table = _table(rows, tuple(rows[0].keys()) if rows else (), lang)
        highlights = _model_highlights(plan, rows, question, span)
        views = _views_in(sql)
        tab = _tab_for_sql(sql, question)
        return _ok(
            frame,
            span,
            "sql",
            speech,
            headline,
            table,
            chart,
            sql,
            len(rows),
            _steps("model", views, len(rows), tab, len(highlights), retries=retries),
            _focus_open(question, tab, rows),
            highlights,
        )
    speech = _safe_speech(lang)
    return _refused(frame, span, "not_safe", speech, "", _fail_steps("model", speech, retries))


def _fast_sql(
    intent: str,
    span: tuple[date, date],
    question: str,
    frame: Frame,
    weekday: int | None = None,
) -> tuple[str, str, str]:
    where = _where(span, weekday)
    if intent == "weekday":
        direction = "ASC" if _asks_lowest(question) else "DESC"
        sql = (
            "SELECT weekday, weekday_name, COUNT(*) AS bills, COUNT(DISTINCT sale_date) AS days, "
            "COALESCE(SUM(payable), 0) AS payable, "
            "COALESCE(SUM(payable), 0) / COUNT(DISTINCT sale_date) AS per_day "
            f"FROM shop_bills WHERE {where} GROUP BY weekday, weekday_name ORDER BY payable {direction}, weekday"
        )
        return sql, "weekday_name", "payable"
    if intent in {"summary", "average"}:
        sql = (
            "SELECT COUNT(*) AS bills, COALESCE(SUM(payable), 0) AS payable, "
            "CASE WHEN COUNT(*) = 0 THEN 0 ELSE COALESCE(SUM(payable), 0) / COUNT(*) END AS average, "
            "COALESCE(SUM(taxable), 0) AS taxable, COALESCE(SUM(cgst), 0) AS cgst, "
            "COALESCE(SUM(sgst), 0) AS sgst, COALESCE(SUM(igst), 0) AS igst "
            f"FROM shop_bills WHERE {where}"
        )
        return sql, "sale_date", "payable"
    if intent == "by_day":
        sql = (
            "SELECT sale_date, COUNT(*) AS bills, COALESCE(SUM(payable), 0) AS payable "
            f"FROM shop_bills WHERE {where} GROUP BY sale_date ORDER BY sale_date"
        )
        return sql, "sale_date", "payable"
    if intent == "item_change":
        prev = _prev_period(span)
        cur_case = f"CASE WHEN {_where(span)} THEN amount ELSE 0 END"
        prev_case = f"CASE WHEN {_where(prev)} THEN amount ELSE 0 END"
        grow = not asks_drop(question)
        sql = (
            "SELECT name, previous_paise, current_paise, ABS(current_paise - previous_paise) AS change_paise "
            f"FROM (SELECT name, COALESCE(SUM({prev_case}), 0) AS previous_paise, COALESCE(SUM({cur_case}), 0) AS current_paise "
            f"FROM shop_lines WHERE sale_date >= {_q(prev[0].isoformat())} AND sale_date <= {_q(span[1].isoformat())} GROUP BY name) AS moved "
            f"WHERE current_paise {'>' if grow else '<'} previous_paise "
            f"ORDER BY current_paise - previous_paise {'DESC' if grow else 'ASC'}, name LIMIT 5"
        )
        return sql, "name", "change_paise"
    if intent == "discount":
        sql = (
            "SELECT COALESCE(SUM(CASE WHEN discount > 0 THEN 1 ELSE 0 END), 0) AS discounted_bills, "
            "COUNT(*) AS bills, COALESCE(SUM(discount), 0) AS discount "
            f"FROM shop_bills WHERE {where}"
        )
        return sql, "discount", "discount"
    if intent == "gst":
        sql = (
            "SELECT COALESCE(SUM(taxable), 0) AS taxable, COALESCE(SUM(cgst), 0) AS cgst, "
            "COALESCE(SUM(sgst), 0) AS sgst, COALESCE(SUM(igst), 0) AS igst, "
            "COALESCE(SUM(cgst), 0) + COALESCE(SUM(sgst), 0) + COALESCE(SUM(igst), 0) AS gst, "
            f"COALESCE(SUM(payable), 0) AS payable FROM shop_bills WHERE {where}"
        )
        return sql, "gst", "gst"
    if intent in {"most", "least"}:
        direction = "DESC" if intent == "most" else "ASC"
        sql = (
            "SELECT name, unit, COALESCE(SUM(qty_milli), 0) AS qty_milli, COALESCE(SUM(amount), 0) AS amount "
            f"FROM shop_lines WHERE {where} GROUP BY name, unit "
            f"HAVING COALESCE(SUM(amount), 0) > 0 ORDER BY amount {direction} LIMIT 5"
        )
        return sql, "name", "amount"
    if intent in {"repeat", "best", "top"}:
        limit = {"repeat": 3, "best": 1, "top": 5}[intent]
        having = "COUNT(*) >= 2" if intent == "repeat" else "COUNT(*) >= 1"
        sql = (
            "SELECT customer_name, COUNT(*) AS bills, COALESCE(SUM(payable), 0) AS payable "
            f"FROM shop_bills WHERE {where} AND customer_name <> '' "
            f"GROUP BY customer_name HAVING {having} ORDER BY payable DESC LIMIT {limit}"
        )
        return sql, "customer_name", "payable"
    item = find_item(_norm(question), frame.items)
    name = _q(item.name if item else "")
    sql = (
        "SELECT name, unit, COALESCE(SUM(qty_milli), 0) AS qty_milli, COALESCE(SUM(amount), 0) AS amount "
        f"FROM shop_lines WHERE name = {name} AND {where} GROUP BY name, unit"
    )
    return sql, "name", "amount"


def _scratch(db: Session, frame: Frame):
    """A private in-memory SQLite copy of this shop's frame, loaded once per question.

    Every answer runs one to five SELECTs. Running them on Neon meant creating and
    filling temp tables over the network for each one; here they never leave the
    function. The copy holds only this shop's priced rows, so a SELECT cannot
    reach another shop, a user, or WhatsApp data even in principle.
    """
    slots = db.info.setdefault("report_scratch", {})
    slot = slots.get(id(frame))
    if slot is not None and slot[0] is frame:
        return slot[1]
    _close_scratch(db)
    slots = db.info.setdefault("report_scratch", {})
    engine = create_engine("sqlite://", poolclass=StaticPool)
    conn = engine.connect()
    try:
        _create_temp(conn)
        _insert_frame(conn, frame)
        conn.commit()
    except Exception:
        conn.close()
        engine.dispose()
        raise
    slots[id(frame)] = (frame, conn, engine)
    return conn


def _close_scratch(db: Session) -> None:
    slots = db.info.pop("report_scratch", None) or {}
    for _frame, conn, engine in slots.values():
        try:
            conn.close()
        finally:
            engine.dispose()


def _run(db: Session, frame: Frame, sql: str) -> list[dict]:
    checked = validate_select(sql, SCRATCH_DIALECT)
    conn = _scratch(db, frame)
    raw = _dbapi(conn)
    deadline = time.monotonic() + 2

    def _progress() -> int:
        return 1 if time.monotonic() > deadline else 0

    if hasattr(raw, "set_progress_handler"):
        raw.set_progress_handler(_progress, 10000)
    conn.exec_driver_sql("PRAGMA query_only = ON")
    try:
        result = conn.execute(text(checked))
        rows = [dict(row) for row in result.mappings().all()]
    finally:
        conn.rollback()
        conn.exec_driver_sql("PRAGMA query_only = OFF")
        conn.commit()
        if hasattr(raw, "set_progress_handler"):
            raw.set_progress_handler(None, 0)
    return rows


def _dbapi(conn):
    raw = conn.connection
    return getattr(raw, "dbapi_connection", raw)


def _create_temp(conn) -> None:
    conn.exec_driver_sql(
        """
        CREATE TABLE shop_bills (
            bill_id INTEGER,
            sale_date TEXT,
            hour INTEGER,
            weekday INTEGER,
            weekday_name TEXT,
            is_open INTEGER,
            customer_name TEXT,
            customer_state TEXT,
            payable INTEGER,
            discount INTEGER,
            taxable INTEGER,
            cgst INTEGER,
            sgst INTEGER,
            igst INTEGER,
            round_off INTEGER
        )
        """
    )
    conn.exec_driver_sql(
        """
        CREATE TABLE shop_lines (
            bill_id INTEGER,
            sale_date TEXT,
            hour INTEGER,
            weekday INTEGER,
            weekday_name TEXT,
            name TEXT,
            name_hi TEXT,
            item_id INTEGER,
            category TEXT,
            unit TEXT,
            qty_milli INTEGER,
            amount INTEGER,
            gst_rate INTEGER,
            taxable INTEGER,
            cgst INTEGER,
            sgst INTEGER,
            igst INTEGER
        )
        """
    )
    conn.exec_driver_sql(
        """
        CREATE TABLE shop_items (
            item_id INTEGER,
            name TEXT,
            name_hi TEXT,
            category TEXT,
            unit TEXT,
            price INTEGER,
            gst_rate INTEGER,
            active INTEGER
        )
        """
    )


def _insert_frame(conn, frame: Frame) -> None:
    if frame.bills:
        conn.execute(
            text(
                "INSERT INTO shop_bills (bill_id, sale_date, hour, weekday, weekday_name, is_open, customer_name, customer_state, "
                "payable, discount, taxable, cgst, sgst, igst, round_off) VALUES "
                "(:bill_id, :sale_date, :hour, :weekday, :weekday_name, :is_open, :customer_name, :customer_state, "
                ":payable, :discount, :taxable, :cgst, :sgst, :igst, :round_off)"
            ),
            [bill.__dict__ for bill in frame.bills],
        )
    if frame.lines:
        conn.execute(
            text(
                "INSERT INTO shop_lines (bill_id, sale_date, hour, weekday, weekday_name, name, name_hi, item_id, category, unit, "
                "qty_milli, amount, gst_rate, taxable, cgst, sgst, igst) VALUES "
                "(:bill_id, :sale_date, :hour, :weekday, :weekday_name, :name, :name_hi, :item_id, :category, :unit, "
                ":qty_milli, :amount, :gst_rate, :taxable, :cgst, :sgst, :igst)"
            ),
            [line.__dict__ for line in frame.lines],
        )
    if frame.items:
        conn.execute(
            text(
                "INSERT INTO shop_items (item_id, name, name_hi, category, unit, price, gst_rate, active) "
                "VALUES (:item_id, :name, :name_hi, :category, :unit, :price, :gst_rate, :active)"
            ),
            [
                {
                    "item_id": item.item_id,
                    "name": item.name,
                    "name_hi": item.name_hi,
                    "category": item.category,
                    "unit": item.unit,
                    "price": item.price,
                    "gst_rate": item.gst_rate,
                    "active": item.active,
                }
                for item in frame.items
            ],
        )


def _complete(question: str, dialect: str, error: str, lang: str, span: tuple[date, date] | None = None) -> dict:
    language = {"hi": "Hindi (Devanagari)", "hinglish": "Hinglish (Hindi in Latin letters)"}.get(lang, "English")
    if span is not None:
        period = (
            f"The tables hold only sales from {span[0].isoformat()} to {span[1].isoformat()} "
            f"({_span_label(span, 'en')}), the period the shopkeeper picked. They are already filtered: "
            "do not add your own date filter for that period, and never use CURRENT_DATE, NOW, date('now') "
            "or any other clock function. The period was already read from the question: words such as "
            "'last month', 'this month', 'this week', 'today', 'pichle mahine', 'is mahine', 'पिछले महीने', "
            "'इस महीने' or a month name mean exactly this loaded period, so answer for it. Only when the "
            "question needs a comparison with another period, set answerable false and say which period is loaded. "
        )
    else:
        period = ""
    system = (
        "You write one SELECT for a kirana shop's own sales. "
        f"Dialect: {dialect}. "
        "Tables, already limited to this shop: "
        "shop_bills(bill_id, sale_date, hour, weekday, weekday_name, is_open, customer_name, customer_state, payable, discount, taxable, cgst, sgst, igst, round_off), "
        "shop_lines(bill_id, sale_date, hour, weekday, weekday_name, name, name_hi, item_id, category, unit, qty_milli, amount, gst_rate, taxable, cgst, sgst, igst), "
        "shop_items(item_id, name, name_hi, category, unit, price, gst_rate, active). "
        + period
        + "sale_date is YYYY-MM-DD text. weekday is 0 for Monday through 6 for Sunday; weekday_name is the English day name. "
        "payable, amount, taxable, cgst, sgst, igst, discount, round_off and price are integer paisa (100 paisa = 1 rupee). "
        "Keep money in paisa: never divide by 100, and name every money column you return with the suffix _paise, "
        "for example sales_paise. Counts are plain integers. "
        "qty_milli is the quantity times 1000. "
        "Empty customer_name is a walk-in, not a customer: leave walk-ins out when ranking or counting customers. "
        "Do not use any other table, schema, or function. "
        "If these columns cannot answer, set answerable false, sql to an empty string, and reason to a short sentence with no invented figure. "
        f"headline is the answer itself in {language}, one short sentence, not a restatement of the question. "
        "You do not know the results, so never write a figure in it: put placeholders in curly braces with a result column "
        "name from the first result row, and {period} for the period. Example: "
        "'Your top customer in {period} was {customer_name}, with {sales_paise} across {bill_count} bills.' "
        "A money placeholder is filled in as rupees already (for example ₹493 or 493 rupees), and an hour placeholder "
        "as a clock time, so never write paise, paisa, पैसे, rupees, रुपये, बजे or PM right after a placeholder. "
        "Never put a currency symbol or unit around a money placeholder: no ₹, Rs or INR before it and no rupees, रुपये or paise after it. "
        "Likewise no % after a percent placeholder and no unit such as kg after a quantity placeholder. "
        "chart is bar or none. label_column and value_column are result column names."
    )
    if error:
        system += f" The previous query failed: {error}. Write a different SELECT."
    url = "https://api.openai.com/v1/chat/completions"
    key = env("OPENAI_API_KEY")
    model = data_chat_model()
    payload: dict = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "shop_query", "strict": True, "schema": SCHEMA},
        },
    }
    if model.startswith("gpt-5") or model.startswith("gpt-6"):
        payload["reasoning_effort"] = "none"
    else:
        payload["temperature"] = 0
    response = _post_model(url, key, payload)
    if response.status_code == 400 and ("reasoning_effort" in payload or "temperature" in payload):
        payload.pop("reasoning_effort", None)
        payload.pop("temperature", None)
        response = _post_model(url, key, payload)
    if response.status_code >= 400:
        raise RuntimeError(f"model status {response.status_code}")
    content = response.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    if not isinstance(data, dict):
        raise RuntimeError("model json")
    return data


def _post_model(url: str, key: str, payload: dict):
    return httpx.post(url, headers={"Authorization": f"Bearer {key}"}, json=payload, timeout=20.0)


def _payload(frame: Frame, span: tuple[date, date], preset: str) -> dict:
    bills = [bill for bill in frame.bills if span[0].isoformat() <= bill.sale_date <= span[1].isoformat()]
    lines = [line for line in frame.lines if span[0].isoformat() <= line.sale_date <= span[1].isoformat()]
    payable = sum(bill.payable for bill in bills)
    taxable = sum(bill.taxable for bill in bills)
    cgst = sum(bill.cgst for bill in bills)
    sgst = sum(bill.sgst for bill in bills)
    igst = sum(bill.igst for bill in bills)
    count = len(bills)
    average = int(Decimal(payable) / Decimal(count)) if count else 0
    by_day: dict[str, list[BillFact]] = {}
    for bill in bills:
        by_day.setdefault(bill.sale_date, []).append(bill)
    days = [{"date": day, "bills": len(rows), "payable": sum(row.payable for row in rows)} for day, rows in sorted(by_day.items())]
    buckets = days if len(days) <= 16 else _weeks(days)
    named: dict[str, list[BillFact]] = {}
    walk_bills = 0
    walk_pay = 0
    for bill in bills:
        if not bill.customer_name:
            walk_bills += 1
            walk_pay += bill.payable
            continue
        named.setdefault(bill.customer_name, []).append(bill)
    repeats = []
    one_offs = []
    for name, rows in named.items():
        slot = {"name": name, "bills": len(rows), "payable": sum(row.payable for row in rows)}
        if len(rows) >= 2:
            repeats.append(slot)
        else:
            one_offs.append(slot)
    repeats.sort(key=lambda row: row["payable"], reverse=True)
    one_offs.sort(key=lambda row: row["payable"], reverse=True)
    customer_rows = [
        {"name": row["name"], "bills": row["bills"], "payable": rupee_from_paise(row["payable"]), "kind": "repeat"}
        for row in repeats
    ]
    if walk_bills:
        customer_rows.append(
            {"name": "Walk-in", "bills": walk_bills, "payable": rupee_from_paise(walk_pay), "kind": "walk"}
        )
    shown_once = one_offs[:3]
    customer_rows.extend(
        {"name": row["name"], "bills": row["bills"], "payable": rupee_from_paise(row["payable"]), "kind": "once"}
        for row in shown_once
    )
    rest = one_offs[3:]
    if rest:
        customer_rows.append(
            {
                "name": f"{len(rest)} other one-off names",
                "bills": len(rest),
                "payable": rupee_from_paise(sum(row["payable"] for row in rest)),
                "kind": "once",
            }
        )
    item_totals: dict[tuple[str, str], list[int]] = {}
    for line in lines:
        slot = item_totals.setdefault((line.name, line.unit), [0, 0])
        slot[0] += line.qty_milli
        slot[1] += line.amount
    ranked = sorted(item_totals.items(), key=lambda pair: pair[1][1], reverse=True)
    sold_names = {name for (name, _unit) in item_totals}
    never = sorted(item.name for item in frame.items if item.active and item.name not in sold_names)
    gst: dict[int, list[int]] = {}
    for line in lines:
        slot = gst.setdefault(line.gst_rate, [0, 0, 0, 0, 0])
        slot[0] += line.taxable
        slot[1] += line.cgst
        slot[2] += line.sgst
        slot[3] += line.igst
        slot[4] += line.amount
    return {
        "preset": preset,
        "from": span[0].isoformat(),
        "to": span[1].isoformat(),
        "label": _span_label(span),
        "sample": frame.sample,
        "skipped_unpriced": frame.skipped,
        "stock": {"available": False},
        "sales": {
            "payable": rupee_from_paise(payable),
            "bills": count,
            "average": rupee_from_paise(average) if count else rupee_from_paise(0),
            "gst": rupee_from_paise(cgst + sgst + igst),
            "bucket": "day" if len(days) <= 16 else "week",
            "buckets": [
                {"label": row["label"] if "label" in row else _short_day(row["date"]), "payable": rupee_from_paise(row["payable"]), "paise": row["payable"]}
                for row in buckets
            ],
        },
        "customers": {
            "repeat_count": len(repeats),
            "one_off_count": len(one_offs),
            "walk_in_bills": walk_bills,
            "walk_in_payable": rupee_from_paise(walk_pay),
            "best": (
                {"name": repeats[0]["name"], "bills": repeats[0]["bills"], "payable": rupee_from_paise(repeats[0]["payable"])}
                if repeats
                else None
            ),
            "rows": customer_rows,
        },
        "items": {
            "top": _item_public(ranked[0]) if ranked else None,
            "bottom": _item_public(ranked[-1]) if ranked else None,
            "sold_count": len(ranked),
            "never_sold": never[0] if never else "",
            "rows": [_item_public(row) for row in ranked[:8]],
        },
        "gst": {
            "taxable": rupee_from_paise(taxable),
            "cgst": rupee_from_paise(cgst),
            "sgst": rupee_from_paise(sgst),
            "igst": rupee_from_paise(igst),
            "rows": [
                {
                    "rate": str(rate),
                    "taxable": rupee_from_paise(vals[0]),
                    "cgst": rupee_from_paise(vals[1]),
                    "sgst": rupee_from_paise(vals[2]),
                    "igst": rupee_from_paise(vals[3]),
                    "gross": rupee_from_paise(vals[4]),
                }
                for rate, vals in sorted(gst.items())
            ],
        },
    }


def _item_public(row: tuple[tuple[str, str], list[int]]) -> dict:
    (name, unit), (qty, amount) = row
    return {"name": name, "unit": unit, "qty": qty_from_milli(qty, unit), "amount": rupee_from_paise(amount), "paise": amount}


def _weeks(days: list[dict]) -> list[dict]:
    groups: dict[tuple[int, int], list[dict]] = {}
    for row in days:
        key = _day(row["date"]).isocalendar()[:2]
        groups.setdefault((key[0], key[1]), []).append(row)
    out = []
    for rows in groups.values():
        start = _day(rows[0]["date"])
        end = _day(rows[-1]["date"])
        month = _month_short(end, current_lang())
        label = f"{start.day} {month}" if start == end else f"{start.day}–{end.day} {month}"
        out.append({"label": label, "payable": sum(row["payable"] for row in rows), "bills": sum(row["bills"] for row in rows)})
    return out


def _summary_words(
    rows: list[dict],
    span: tuple[date, date],
    lang: str,
    *,
    average: bool,
    weekday: int | None = None,
    change: dict | None = None,
) -> tuple[str, str]:
    label = _span_label(span, lang)
    if not rows or int(rows[0].get("bills") or 0) == 0:
        line = _empty_speech(span, lang, weekday)
        return line, line
    payable = int(rows[0]["payable"])
    bills = int(rows[0]["bills"])
    amount = speech_amount(payable)
    day_en = f"{WEEKDAY_EN[weekday]}s" if weekday is not None else ""
    day_hi = WEEKDAY_HI[weekday] if weekday is not None else ""
    if average:
        avg = int(rows[0].get("average") or 0)
        avg_text = speech_amount(avg)
        if weekday is not None:
            spoken = _copy(
                lang,
                f"On {day_en} in {label}, the average bill was {avg_text} rupees, across {bills} bills.",
                f"{label} में {day_hi} को औसत बिल {avg_text} रुपये रहा, {bills} बिलों में।",
                f"{label} mein {WEEKDAY_EN[weekday]} ko average bill {avg_text} rupees raha, {bills} bills mein.",
            )
            headline = _copy(
                lang,
                f"Average {day_en[:-1]} bill {rupee_from_paise(avg)} · {bills} bills",
                f"{day_hi} का औसत बिल {rupee_from_paise(avg)} · {bills} बिल",
                f"{WEEKDAY_EN[weekday]} ka average bill {rupee_from_paise(avg)} · {bills} bills",
            )
            return spoken, headline
        spoken = _copy(
            lang,
            f"The average bill in {label} was {avg_text} rupees, across {bills} bills.",
            f"{label} में औसत बिल {avg_text} रुपये रहा, {bills} बिलों में।",
            f"{label} mein average bill {avg_text} rupees raha, {bills} bills mein.",
        )
        headline = _copy(
            lang,
            f"Average bill {rupee_from_paise(avg)} · {bills} bills",
            f"औसत बिल {rupee_from_paise(avg)} · {bills} बिल",
            f"Average bill {rupee_from_paise(avg)} · {bills} bills",
        )
        return spoken, headline
    if weekday is not None:
        spoken = _copy(
            lang,
            f"{day_en} in {label} brought {amount} rupees, from {bills} bills.",
            f"{label} में {day_hi} की बिक्री {amount} रुपये रही, {bills} बिलों से।",
            f"{label} mein {WEEKDAY_EN[weekday]} ki sale {amount} rupees rahi, {bills} bills se.",
        )
    else:
        spoken = _copy(
            lang,
            f"{label} sales were {amount} rupees, from {bills} bills.",
            f"{label} की बिक्री {amount} रुपये है, {bills} बिलों से।",
            f"{label} ki sale {amount} rupees hai, {bills} bills se.",
        )
    if change is not None:
        pct = str(change.get("change_pct") or "0")
        prev = _span_label(_prev_month(span), lang)
        prev_amount = speech_amount(int(change.get("previous_pay") or 0))
        if pct == "0":
            tail = _copy(lang, f" That is level with {prev}.", f" यह {prev} के बराबर है।", f" Yeh {prev} ke barabar hai.")
        elif pct.startswith("-"):
            tail = _copy(
                lang,
                f" That is down {pct[1:]}% from {prev}, which had {prev_amount} rupees.",
                f" यह {prev} से {pct[1:]}% कम है, तब {prev_amount} रुपये थे।",
                f" Yeh {prev} se {pct[1:]}% kam hai, tab {prev_amount} rupees the.",
            )
        else:
            tail = _copy(
                lang,
                f" That is up {pct}% from {prev}, which had {prev_amount} rupees.",
                f" यह {prev} से {pct}% ज़्यादा है, तब {prev_amount} रुपये थे।",
                f" Yeh {prev} se {pct}% zyada hai, tab {prev_amount} rupees the.",
            )
        spoken += tail
        sign = "+" if not pct.startswith("-") and pct != "0" else ""
        headline = _copy(
            lang,
            f"{label}: {rupee_from_paise(payable)} · {sign}{pct}% vs {prev}",
            f"{label}: {rupee_from_paise(payable)} · {prev} से {sign}{pct}%",
            f"{label}: {rupee_from_paise(payable)} · {prev} se {sign}{pct}%",
        )
        return spoken, headline
    headline = spoken.replace(amount, rupee_from_paise(payable)).replace(" rupees", "").replace(" रुपये", "")
    return spoken, headline


def _weekday_words(rows: list[dict], span: tuple[date, date], lang: str, *, lowest: bool) -> tuple[str, str]:
    if not rows:
        line = _empty_speech(span, lang)
        return line, line
    top = rows[0]
    label = _span_label(span, lang)
    index = int(top["weekday"])
    amount = speech_amount(int(top["payable"]))
    bills = int(top["bills"])
    if lowest:
        spoken = _copy(
            lang,
            f"{WEEKDAY_EN[index]} was the slowest day of the week in {label}: {amount} rupees from {bills} bills.",
            f"{label} में हफ्ते का सबसे धीमा दिन {WEEKDAY_HI[index]} रहा: {amount} रुपये, {bills} बिल।",
            f"{label} mein hafte ka sabse slow din {WEEKDAY_EN[index]} raha: {amount} rupees, {bills} bills.",
        )
    else:
        spoken = _copy(
            lang,
            f"{WEEKDAY_EN[index]} was the best day of the week in {label}: {amount} rupees from {bills} bills.",
            f"{label} में हफ्ते का सबसे अच्छा दिन {WEEKDAY_HI[index]} रहा: {amount} रुपये, {bills} बिल।",
            f"{label} mein hafte ka sabse achha din {WEEKDAY_EN[index]} raha: {amount} rupees, {bills} bills.",
        )
    day = WEEKDAY_HI[index] if lang == "hi" else WEEKDAY_EN[index]
    unit = "बिल" if lang == "hi" else "bills"
    return spoken, f"{day} · {rupee_from_paise(int(top['payable']))} · {bills} {unit}"


def _weekday_highlights(rows: list[dict], span: tuple[date, date], lang: str) -> list[dict]:
    if not rows:
        return []
    top = rows[0]
    index = int(top["weekday"])
    days = int(top.get("days") or 0)
    per_day = rupee_from_paise(int(top.get("per_day") or 0))
    label = _span_label(span, lang)
    out = [
        {
            "kind": "explanation",
            "text": _copy(
                lang,
                f"{label} had {days} {WEEKDAY_EN[index]}s with sales, about {per_day} each.",
                f"{label} में बिक्री वाले {days} {WEEKDAY_HI[index]} थे, हर एक पर लगभग {per_day}।",
                f"{label} mein sale wale {days} {WEEKDAY_EN[index]} the, har ek par lagbhag {per_day}.",
            ),
            "question": "",
        }
    ]
    follow = _copy(
        lang,
        f"What is the average bill on {WEEKDAY_EN[index]}s?",
        f"{WEEKDAY_HI[index]} को औसत बिल कितना है?",
        f"{WEEKDAY_EN[index]} ko average bill kitna hai?",
    )
    out.append({"kind": "suggestion", "text": follow, "question": f"What is the average bill on {WEEKDAY_EN[index]}s?"})
    return out


def _asks_lowest(question: str) -> bool:
    text = _norm(question)
    return _has(text, ("lowest", "least", "worst", "slowest", "sabse kam", "सबसे कम", "kam bikri", "slow"))


def _asks_compare(question: str) -> bool:
    text = _norm(question)
    return _has(
        text,
        (
            "compare",
            "compared",
            " vs",
            "versus",
            "than last",
            "growth",
            "grew",
            "up or down",
            "se zyada",
            "se kam",
            "mukable",
            "muqable",
            "mukabla",
            "tulna",
            "तुलना",
            "मुकाबले",
        ),
    )


def _prev_period(span: tuple[date, date]) -> tuple[date, date]:
    """The month before a month range, else the same number of days just before the range."""
    if span[0].day == 1:
        return _prev_month(span)
    days = (span[1] - span[0]).days + 1
    return span[0] - timedelta(days=days), span[0] - timedelta(days=1)


def _item_change_words(rows: list[dict], span: tuple[date, date], lang: str, question: str) -> tuple[str, str]:
    prev = _prev_period(span)
    label, prev_label = _span_label(span, lang), _span_label(prev, lang)
    grow = not asks_drop(question)
    if not rows:
        line = _copy(
            lang,
            f"No item sold {'more' if grow else 'less'} in {label} than in {prev_label}.",
            f"{label} में किसी आइटम की बिक्री {prev_label} से {'ज़्यादा' if grow else 'कम'} नहीं रही।",
            f"{label} mein koi item {prev_label} se {'zyada' if grow else 'kam'} nahi bika.",
        )
        return line, line
    top = rows[0]
    moved = speech_amount(int(top["change_paise"]))
    shown = rupee_from_paise(int(top["change_paise"]))
    spoken = _copy(
        lang,
        f"{top['name']} {'grew' if grow else 'dropped'} the most: {moved} rupees {'more' if grow else 'less'} than in {prev_label}.",
        f"{top['name']} में सबसे ज़्यादा {'बढ़त' if grow else 'गिरावट'} रही: {prev_label} से {moved} रुपये {'ज़्यादा' if grow else 'कम'}।",
        f"{top['name']} mein sabse zyada {'badhat' if grow else 'girawat'} rahi: {prev_label} se {moved} rupees {'zyada' if grow else 'kam'}.",
    )
    headline = _copy(
        lang,
        f"{top['name']} {'up' if grow else 'down'} {shown} vs {prev_label}",
        f"{top['name']} {prev_label} से {shown} {'ज़्यादा' if grow else 'कम'}",
        f"{top['name']} {prev_label} se {shown} {'zyada' if grow else 'kam'}",
    )
    return spoken, headline


def _prev_month(span: tuple[date, date]) -> tuple[date, date]:
    prev_end = span[0] - timedelta(days=1)
    return prev_end.replace(day=1), prev_end


def _day_words(rows: list[dict], span: tuple[date, date], lang: str) -> tuple[str, str]:
    if not rows:
        line = _empty_speech(span, lang)
        return line, line
    top = max(rows, key=lambda row: int(row["payable"]))
    amount = speech_amount(int(top["payable"]))
    day = _short_day(str(top["sale_date"]))
    if lang == "hi":
        spoken = f"सबसे बड़ा दिन {day} था, {amount} रुपये।"
    elif lang == "hinglish":
        spoken = f"Sabse bada din {day} tha, {amount} rupees."
    else:
        spoken = f"The biggest day was {day}, {amount} rupees."
    headline = spoken.replace(amount, rupee_from_paise(int(top["payable"]))).replace(" rupees", "").replace(" रुपये", "")
    return spoken, headline


def _ranked_words(intent: str, rows: list[dict], span: tuple[date, date], lang: str) -> tuple[str, str]:
    if not rows:
        line = _empty_speech(span, lang)
        return line, line
    if intent == "top":
        label = _span_label(span, lang)
        joined = " · ".join(f"{row['customer_name']} {rupee_from_paise(int(row['payable']))}" for row in rows[:3])
        spoken = _copy(
            lang,
            f"Top customers in {label}: ",
            f"{label} के सबसे बड़े ग्राहक: ",
            f"{label} ke top customers: ",
        ) + ", ".join(
            f"{row['customer_name']} {speech_amount(int(row['payable']))} {'रुपये' if lang == 'hi' else 'rupees'}"
            for row in rows[:3]
        ) + ("।" if lang == "hi" else ".")
        return spoken, joined
    if intent in {"repeat", "best"}:
        joined = ", ".join(f"{row['customer_name']} ({rupee_from_paise(int(row['payable']))})" for row in rows)
        if lang == "hi":
            spoken = "दोबारा आने वाले ग्राहक: " + ", ".join(f"{row['customer_name']} {speech_amount(int(row['payable']))} रुपये" for row in rows) + "।"
        elif lang == "hinglish":
            spoken = "Repeat customers: " + ", ".join(f"{row['customer_name']} {speech_amount(int(row['payable']))} rupees" for row in rows) + "."
        else:
            spoken = "Repeat customers: " + ", ".join(f"{row['customer_name']} {speech_amount(int(row['payable']))} rupees" for row in rows) + "."
        return spoken, joined if intent == "repeat" else f"{rows[0]['customer_name']} · {rupee_from_paise(int(rows[0]['payable']))}"
    row = rows[0]
    amount = speech_amount(int(row["amount"]))
    qty = qty_from_milli(int(row["qty_milli"]), str(row.get("unit") or ""))
    if lang == "hi":
        which = "सबसे ज्यादा बिका" if intent == "most" else "सबसे कम बिका" if intent == "least" else "बिका"
        spoken = f"{row['name']} {which}, {amount} रुपये, {qty}।"
    elif lang == "hinglish":
        which = "sabse zyada bika" if intent == "most" else "sabse kam bika" if intent == "least" else "bika"
        spoken = f"{row['name']} {which}: {amount} rupees, {qty}."
    else:
        which = "sold the most" if intent == "most" else "sold the least" if intent == "least" else "sold"
        spoken = f"{row['name']} {which}: {amount} rupees, {qty}."
    headline = f"{row['name']} · {rupee_from_paise(int(row['amount']))} · {qty}"
    return spoken, headline


def _money_kind(column: str) -> str | None:
    """paise, rupees, or None for a result column, judged by its name."""
    low = (column or "").lower()
    if low in MONEY_COLUMNS or low.endswith("paise") or low.endswith("paisa"):
        return "paise"
    if "rupee" in low or low.endswith("_rs") or low.endswith("_inr"):
        return "rupees"
    return None


def _as_decimal(value) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", value.strip()):
        return Decimal(value.strip())
    return None


def _plain_number(value: Decimal) -> str:
    if value == value.to_integral_value():
        whole = int(value)
        return ("-" if whole < 0 else "") + _group(abs(whole))
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = f"{abs(rounded):.2f}".rstrip("0").rstrip(".")
    whole, _, frac = text.partition(".")
    out = _group(int(whole)) + (f".{frac}" if frac else "")
    return ("-" if rounded < 0 else "") + out


def _value_paise(column: str, value) -> int | None:
    number = _as_decimal(value)
    kind = _money_kind(column)
    if number is None or kind is None:
        return None
    if kind == "rupees":
        number = number * 100
    return int(number.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _hour_hi(hour: int) -> str:
    """18 -> शाम 6 बजे. Parts of the day follow everyday Hindi usage."""
    if hour == 0:
        part = "रात"
    elif hour < 4:
        part = "रात"
    elif hour < 12:
        part = "सुबह"
    elif hour < 16:
        part = "दोपहर"
    elif hour < 20:
        part = "शाम"
    else:
        part = "रात"
    return f"{part} {hour % 12 or 12} बजे"


def _display(column: str, value, row: dict, lang: str = "en", *, spoken: bool = False) -> str:
    """One result value as a shopkeeper reads it: ₹25,784, 58, 3 kg, 12 Nov, Sunday."""
    if value is None:
        return "—"
    low = (column or "").lower()
    paise_value = _value_paise(column, value)
    if paise_value is not None:
        if spoken:
            word = "रुपये" if lang == "hi" else "rupees"
            return f"{speech_amount(paise_value)} {word}"
        return rupee_from_paise(paise_value)
    if low == "qty_milli" and _as_decimal(value) is not None:
        return qty_from_milli(int(_as_decimal(value)), str(row.get("unit") or ""))
    if low == "sale_date" and isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return _short_day(value, lang)
    if low in {"hour", "sale_hour", "hour_of_day"} and isinstance(value, int) and 0 <= value <= 23:
        if lang == "hi":
            return _hour_hi(value)
        return f"{value % 12 or 12} {'AM' if value < 12 else 'PM'}"
    if low == "weekday_name" and lang == "hi" and str(value) in WEEKDAY_EN:
        return WEEKDAY_HI[WEEKDAY_EN.index(str(value))]
    number = _as_decimal(value)
    if number is not None:
        text = _plain_number(number)
        if any(part in low for part in ("pct", "percent", "share")):
            return f"{text}%"
        return text
    return str(value).strip()


_CUR_BEFORE = r"(?:₹|Rs\.?|INR|rs\.?|रु\.?)"
_MONEY_AFTER = r"(?:paise|paisa|पैसे|पैसा|rupees?|रुपये|रुपए|rupaye|rupaye|rs\.?|₹|INR)(?![A-Za-z])"
_HOUR_AFTER = r"(?:बजे|baje|AM|PM|am|pm|o'clock)(?![A-Za-z])"
_QTY_UNITS = (
    "kg|kgs|kilogram|kilograms|kilo|kilos|g|gm|gms|gram|grams|l|ltr|litre|litres|liter|liters|ml|"
    "packet|packets|pack|packs|piece|pieces|pcs|pc|dozen|dozens|bottle|bottles|box|boxes|unit|units|"
    "किलो|ग्राम|लीटर|पैकेट|पीस|दर्जन"
)


def _clean_template(template: str, row: dict, spoken: bool) -> str:
    """Remove a currency sign or unit the model wrote around a placeholder whose filled
    value already carries it: "₹{gst_paise}", "{sales_paise} paise", "{share_pct}%",
    "{qty_milli} kg", "{hour} बजे". The spoken money value ends in "rupees"/"रुपये"."""
    out = template
    for name in set(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", template)):
        if name not in row:
            continue
        ph = r"\{" + re.escape(name) + r"\}"
        low = name.lower()
        if _money_kind(name) is not None:
            out = re.sub(rf"{_CUR_BEFORE}\s*({ph})", r"\1", out)
            out = re.sub(rf"({ph})\s*{_MONEY_AFTER}", r"\1", out)
        elif any(part in low for part in ("pct", "percent", "share")):
            out = re.sub(rf"({ph})\s*(?:%|percent|प्रतिशत)(?![A-Za-z])", r"\1", out)
        elif low == "qty_milli":
            unit = str(row.get("unit") or "").strip()
            if unit:
                out = re.sub(rf"({ph})\s+(?:{_QTY_UNITS})(?![A-Za-z])", r"\1", out)
        elif low in {"hour", "sale_hour", "hour_of_day"}:
            out = re.sub(rf"({ph})\s+{_HOUR_AFTER}", r"\1", out)
    return out


def _model_answer(template: str, rows: list[dict], question: str, span: tuple[date, date], lang: str) -> tuple[str, str]:
    """Fill the model's headline placeholders with formatted values from the first row.

    The model writes no figures itself. A headline with a stray number, an unknown
    placeholder, or none at all gives way to a plain answer built from the row.
    """
    if not rows:
        line = _empty_speech(span, lang)
        return line, line
    row = rows[0]
    label = _span_label(span, lang)
    template = " ".join((template or "").split())
    names = re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", template)
    bare = re.sub(r"\{[A-Za-z_][A-Za-z0-9_]*\}", " ", template)
    usable = (
        bool(names)
        and all(name == "period" or name in row for name in names)
        and _numbers_ok(bare, [], question, span)
        and "{" not in bare
        and "}" not in bare
    )
    if usable:
        def fill(spoken: bool) -> str:
            cleaned = _clean_template(template, row, spoken)

            def one(match: re.Match) -> str:
                name = match.group(1)
                if name == "period":
                    return label
                return _display(name, row.get(name), row, lang, spoken=spoken)

            return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", one, cleaned)

        return fill(True), fill(False)
    parts = [_display(column, value, row, lang) for column, value in row.items() if value is not None and value != ""]
    spoken_parts = [_display(column, value, row, lang, spoken=True) for column, value in row.items() if value is not None and value != ""]
    headline = f"{label}: " + " · ".join(parts[:4])
    speech = f"{label}: " + ", ".join(spoken_parts[:4])
    return speech, headline


def _chart(rows: list[dict], label_col: str, value_col: str, lang: str = "en") -> dict | None:
    if not rows or label_col not in rows[0] or value_col not in rows[0]:
        return None
    points = []
    for row in rows[:31]:
        raw_value = row[value_col]
        money = _value_paise(value_col, raw_value)
        if money is not None:
            value = money
            display = rupee_from_paise(money)
        else:
            number = _as_decimal(raw_value)
            if number is None:
                return None
            value = int(number) if number == number.to_integral_value() else float(number)
            display = _display(value_col, raw_value, row, lang)
        label = _display(label_col, row[label_col], row, lang)
        points.append({"label": label, "value": value, "display": display})
    if not points or all(point["value"] == 0 for point in points):
        return None
    return {"kind": "bar", "points": points}


def _table(rows: list[dict], columns: tuple[str, ...], lang: str = "en") -> dict:
    headers = [_header(column, lang) for column in columns]
    body = []
    for row in rows[:8]:
        body.append(["" if row.get(column) is None else _display(column, row.get(column), row, lang) for column in columns])
    return {"columns": headers, "rows": body}


def _columns_for(intent: str, rows: list[dict]) -> tuple[str, ...]:
    if intent in {"repeat", "best", "top"}:
        return ("customer_name", "bills", "payable")
    if rows and "qty_milli" in rows[0]:
        return ("name", "qty_milli", "amount")
    return tuple(rows[0].keys()) if rows else ()


HEADERS_HI = {
    "Day": "दिन",
    "Days": "दिन",
    "Per day": "प्रति दिन",
    "Bills": "बिल",
    "Sales": "बिक्री",
    "Customer": "ग्राहक",
    "Item": "आइटम",
    "Qty": "मात्रा",
    "Amount": "रकम",
    "Taxable": "कर योग्य",
    "Previous": "पिछली अवधि",
    "Current": "इस अवधि",
    "Change": "बदलाव",
    "Hour": "घंटा",
    "Discount": "छूट",
    "Discounted bills": "छूट वाले बिल",
    "Bill count": "बिल",
    "Bill value": "बिल की रकम",
    "Average bill": "औसत बिल",
    "GST": "जीएसटी",
    "Quantity": "मात्रा",
    "Month": "महीना",
    "Date": "तारीख",
}

HEADERS_HINGLISH = {
    "Previous": "Pichhli baar",
    "Current": "Abhi",
    "Change": "Farq",
}


def _header(column: str, lang: str = "en") -> str:
    english = _header_en(column)
    if lang == "hi":
        return HEADERS_HI.get(english, english)
    if lang == "hinglish":
        return HEADERS_HINGLISH.get(english, english)
    return english


def _header_en(column: str) -> str:
    known = {
        "weekday_name": "Day",
        "days": "Days",
        "per_day": "Per day",
        "sale_date": "Day",
        "bills": "Bills",
        "payable": "Sales",
        "customer_name": "Customer",
        "name": "Item",
        "qty_milli": "Qty",
        "amount": "Amount",
        "taxable": "Taxable",
        "cgst": "CGST",
        "sgst": "SGST",
        "igst": "IGST",
        "gst": "GST",
        "item_name": "Item",
        "item": "Item",
        "product_name": "Item",
        "product": "Item",
        "discount": "Discount",
        "discounted_bills": "Discounted bills",
        "bill_count": "Bill count",
        "bills_count": "Bill count",
        "num_bills": "Bill count",
        "quantity": "Quantity",
        "hour_label": "Hour",
        "hour": "Hour",
    }
    base = re.sub(r"_(paise|paisa|rupees|rupee|rs|inr)$", "", column or "")
    if column in known:
        return known[column]
    if base in known:
        return known[base]
    words = base.replace("_", " ").strip()
    return (words[:1].upper() + words[1:]) if words else column


def _discount_words(rows: list[dict], span: tuple[date, date], lang: str) -> tuple[str, str]:
    row = rows[0] if rows else {}
    bills = int(row.get("bills") or 0)
    if not bills:
        line = _empty_speech(span, lang)
        return line, line
    count = int(row.get("discounted_bills") or 0)
    total = int(row.get("discount") or 0)
    label = _span_label(span, lang)
    if count == 0:
        line = _copy(
            lang,
            f"No bill had a discount in {label}.",
            f"{label} में किसी बिल पर छूट नहीं थी।",
            f"{label} mein kisi bill par discount nahi tha.",
        )
        return line, line
    spoken_total = speech_amount(total)
    shown_total = rupee_from_paise(total)
    spoken = _copy(
        lang,
        f"{count} of {bills} bills in {label} had a discount, {spoken_total} rupees off in all.",
        f"{label} में {bills} में से {count} बिलों पर छूट थी, कुल {spoken_total} रुपये की।",
        f"{label} mein {bills} mein se {count} bills par discount tha, total {spoken_total} rupees.",
    )
    headline = _copy(
        lang,
        f"{count} of {bills} bills had a discount · {shown_total} off",
        f"{bills} में से {count} बिलों पर छूट · कुल {shown_total}",
        f"{bills} mein se {count} bills par discount · total {shown_total}",
    )
    return spoken, headline


def _gst_words(rows: list[dict], span: tuple[date, date], lang: str) -> tuple[str, str]:
    if not rows:
        line = _empty_speech(span, lang)
        return line, line
    amount = speech_amount(int(rows[0].get("gst") or 0))
    if lang == "hi":
        spoken = f"जीएसटी {amount} रुपये है, कीमत के अंदर।"
    elif lang == "hinglish":
        spoken = f"GST {amount} rupees hai, price ke andar."
    else:
        spoken = f"GST was {amount} rupees, already inside the prices."
    headline = spoken.replace(amount, rupee_from_paise(int(rows[0].get("gst") or 0))).replace(" rupees", "").replace(" रुपये", "")
    return spoken, headline


def _tab_for(intent: str) -> str | None:
    return {
        "summary": "sales",
        "average": "sales",
        "by_day": "sales",
        "most": "items",
        "least": "items",
        "item": "items",
        "repeat": "customers",
        "best": "customers",
        "top": "customers",
        "gst": "gst",
        "discount": "sales",
        "item_change": "items",
        "weekday": "sales",
    }.get(intent)


def _tab_for_sql(sql: str, question: str) -> str | None:
    intent = match_intent(question, [])
    if intent:
        return _tab_for(intent)
    low = sql.lower()
    if "gst_rate" in low or " cgst" in low or "cgst" in low and "shop_lines" in low:
        return "gst"
    if "customer_name" in low:
        return "customers"
    if "shop_lines" in low:
        return "items"
    if "shop_bills" in low:
        return "sales"
    return None


def _chip(question: str) -> str | None:
    today = today_ist()
    named = range_from_question(question, today)
    if named is None:
        return None
    for preset in ("today", "week", "last_month"):
        if named == range_from_preset(preset, today):
            return preset
    return None


def _focus(intent: str, question: str, rows: list[dict]) -> dict:
    highlight: list[str] = []
    if intent in {"most", "least", "item", "item_change"} and rows and rows[0].get("name"):
        highlight = [str(rows[0]["name"])]
    elif intent in {"repeat", "best", "top"}:
        highlight = [str(row["customer_name"]) for row in rows if row.get("customer_name")]
    elif rows and rows[0].get("payable") is not None and intent in {"summary", "average", "by_day", "gst"}:
        highlight = [rupee_from_paise(int(rows[0]["payable"] if intent != "gst" else rows[0].get("gst") or 0))]
    return {"tab": _tab_for(intent), "preset": _chip(question), "highlight": highlight}


def _focus_open(question: str, tab: str | None, rows: list[dict]) -> dict:
    highlight: list[str] = []
    if rows:
        row = rows[0]
        if row.get("name"):
            highlight = [str(row["name"])]
        elif row.get("customer_name"):
            highlight = [str(row["customer_name"])]
        elif row.get("payable") is not None:
            highlight = [rupee_from_paise(int(row["payable"]))]
    return {"tab": tab, "preset": _chip(question), "highlight": highlight}


def _views_in(sql: str) -> list[str]:
    low = (sql or "").lower()
    return [name for name in ("shop_bills", "shop_lines", "shop_items") if name in low]


def _steps(path: str, views: list[str], row_count: int, tab: str | None, highlight_count: int, retries: int = 0) -> list[dict]:
    return [
        {"id": "understand", "status": "done"},
        {"id": "route", "status": "done", "path": path},
        {"id": "check", "status": "retried" if retries else "done", "retries": retries},
        {"id": "pull", "status": "done", "views": views, "rows": row_count},
        {"id": "highlights", "status": "done", "count": highlight_count},
        {"id": "show", "status": "done", "tab": tab},
    ]


def _fail_steps(path: str, message: str, retries: int) -> list[dict]:
    steps = [
        {"id": "understand", "status": "done"},
        {"id": "route", "status": "done", "path": path},
    ]
    if path == "model":
        steps.append({"id": "check", "status": "retried" if retries else "failed", "retries": retries})
    steps.append({"id": "failed", "status": "failed", "message": message})
    return steps


def _keep_highlights(highlights: list[dict], rows: list[dict], question: str, span: tuple[date, date]) -> list[dict]:
    kept = []
    for item in highlights:
        blob = f"{item.get('text') or ''} {item.get('question') or ''}"
        if _numbers_ok(blob, rows, question, span):
            kept.append({"kind": item["kind"], "text": item["text"], "question": item.get("question") or ""})
        if len(kept) == 3:
            break
    return kept


def _model_highlights(plan: dict, rows: list[dict], question: str, span: tuple[date, date]) -> list[dict]:
    raw = plan.get("highlights") or []
    if not isinstance(raw, list):
        return []
    proposed = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind not in {"explanation", "recommendation", "suggestion"}:
            continue
        text = str(item.get("text") or "").strip()
        follow = str(item.get("question") or "").strip()
        if text:
            proposed.append({"kind": kind, "text": text, "question": follow})
    return _keep_highlights(proposed, rows, question, span)


def _fast_metric_rows(
    db: Session,
    frame: Frame,
    intent: str,
    span: tuple[date, date],
    weekday: int | None = None,
) -> list[dict]:
    extra: list[dict] = []
    share = (
        _share_row(db, frame, span, weekday)
        if intent in {"summary", "average", "most", "least", "item", "by_day"}
        else None
    )
    if share:
        extra.append(share)
    change = (
        _change_row(db, frame, span)
        if intent in {"summary", "average", "by_day"} and weekday is None
        else None
    )
    if change:
        extra.append(change)
    rate = _top_rate_row(db, frame, span) if intent == "gst" else None
    if rate:
        extra.append(rate)
    return extra


def _where(span: tuple[date, date], weekday: int | None = None) -> str:
    where = f"sale_date >= {_q(span[0].isoformat())} AND sale_date <= {_q(span[1].isoformat())}"
    if weekday is not None:
        where += f" AND weekday = {int(weekday)}"
    return where


def _share_row(db: Session, frame: Frame, span: tuple[date, date], weekday: int | None = None) -> dict | None:
    """The top item's share of item sales. Numerator and denominator are both line amounts."""
    where = _where(span, weekday)
    sql = (
        "SELECT name, COALESCE(SUM(amount), 0) AS amount, "
        f"(SELECT COALESCE(SUM(amount), 0) FROM shop_lines WHERE {where}) AS total "
        f"FROM shop_lines WHERE {where} GROUP BY name "
        "HAVING COALESCE(SUM(amount), 0) > 0 ORDER BY amount DESC LIMIT 1"
    )
    found = _run(db, frame, sql)
    if not found:
        return None
    row = dict(found[0])
    total = int(row.get("total") or 0)
    row["share"] = _pct_text(Decimal(int(row["amount"]) * 100) / Decimal(total)) if total else "0"
    return row


def _pct_text(value: Decimal) -> str:
    """One decimal, half up, trailing .0 dropped: 12.9, 7, -3.5."""
    rounded = value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    text = f"{rounded:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _change_row(db: Session, frame: Frame, span: tuple[date, date]) -> dict | None:
    start, end = span
    if start.day != 1 or end != _month_end(start):
        return None
    prev_end = start - timedelta(days=1)
    prev_start = prev_end.replace(day=1)
    sql = (
        "SELECT current_pay, previous_pay, "
        "CASE WHEN previous_pay = 0 THEN 0 ELSE (current_pay - previous_pay) * 100 / previous_pay END AS change_pct "
        "FROM (SELECT "
        f"(SELECT COALESCE(SUM(payable), 0) FROM shop_bills WHERE {_where(span)}) AS current_pay, "
        f"(SELECT COALESCE(SUM(payable), 0) FROM shop_bills WHERE {_where((prev_start, prev_end))}) AS previous_pay) AS months"
    )
    found = _run(db, frame, sql)
    if not found or int(found[0].get("previous_pay") or 0) == 0:
        return None
    row = dict(found[0])
    current, previous = int(row["current_pay"]), int(row["previous_pay"])
    row["change_pct"] = _pct_text(Decimal(current - previous) * 100 / Decimal(previous))
    row["previous_label"] = _span_label((prev_start, prev_end))
    return row


def _top_rate_row(db: Session, frame: Frame, span: tuple[date, date]) -> dict | None:
    where = _where(span)
    sql = (
        "SELECT gst_rate, COALESCE(SUM(cgst), 0) + COALESCE(SUM(sgst), 0) + COALESCE(SUM(igst), 0) AS tax "
        f"FROM shop_lines WHERE {where} GROUP BY gst_rate ORDER BY tax DESC LIMIT 1"
    )
    found = _run(db, frame, sql)
    return found[0] if found else None


def _fast_highlights(
    intent: str,
    rows: list[dict],
    extra: list[dict],
    span: tuple[date, date],
    lang: str,
    *,
    weekday: int | None = None,
    compared: bool = False,
) -> list[dict]:
    label = _span_label(span, lang)
    if intent == "weekday":
        return _weekday_highlights(rows, span, lang)
    share = next((row for row in extra if "share" in row), None)
    change = next((row for row in extra if "change_pct" in row), None)
    rate = next((row for row in extra if "gst_rate" in row and "tax" in row), None)
    highlights: list[dict] = []
    if intent in {"summary", "average", "by_day"} and share and rows:
        name = str(share.get("name") or "")
        pct = share.get("share") or "0"
        highlights.append({
            "kind": "explanation",
            "text": _copy(
                lang,
                f"{name} was {pct}% of item sales in {label}.",
                f"{label} में आइटम बिक्री का {pct}% {name} से आया।",
                f"{label} mein item sale ka {pct}% {name} se aaya.",
            ),
            "question": "",
        })
    elif intent in {"most", "least", "item"} and rows:
        row = rows[0]
        name = str(row.get("name") or "")
        amount = rupee_from_paise(int(row.get("amount") or 0))
        qty = qty_from_milli(int(row.get("qty_milli") or 0), str(row.get("unit") or ""))
        if share and intent == "most":
            pct = share.get("share") or "0"
            highlights.append({
                "kind": "explanation",
                "text": _copy(
                    lang,
                    f"{name} was {pct}% of item sales in {label}.",
                    f"{label} में आइटम बिक्री का {pct}% {name} से आया।",
                    f"{label} mein item sale ka {pct}% {name} se aaya.",
                ),
                "question": "",
            })
        else:
            highlights.append({
                "kind": "explanation",
                "text": _copy(
                    lang,
                    f"{name} sold {qty}, {amount}.",
                    f"{name} {qty} बिका, {amount}।",
                    f"{name} {qty} bika, {amount}.",
                ),
                "question": "",
            })
    elif intent == "gst" and rows:
        highlights.append({
            "kind": "explanation",
            "text": _copy(
                lang,
                f"GST in {label} was {rupee_from_paise(int(rows[0].get('gst') or 0))}, already inside the prices.",
                f"{label} में जीएसटी {rupee_from_paise(int(rows[0].get('gst') or 0))} है, कीमत के अंदर।",
                f"{label} mein GST {rupee_from_paise(int(rows[0].get('gst') or 0))} hai, price ke andar.",
            ),
            "question": "",
        })
    elif intent == "top" and rows:
        name = str(rows[0]["customer_name"])
        bills = int(rows[0]["bills"])
        highlights.append({
            "kind": "explanation",
            "text": _copy(
                lang,
                f"{name} spent the most in {label}, across {bills} bills. Walk-in sales are not counted here.",
                f"{label} में सबसे ज़्यादा खरीद {name} की रही, {bills} बिलों में। बिना नाम वाले बिल इसमें नहीं गिने गए।",
                f"{label} mein sabse zyada kharid {name} ki rahi, {bills} bills mein. Walk-in bills isme nahi gine.",
            ),
            "question": "",
        })
    elif intent in {"repeat", "best"} and rows:
        name = str(rows[0]["customer_name"])
        bills = int(rows[0]["bills"])
        highlights.append({
            "kind": "explanation",
            "text": _copy(
                lang,
                f"{name} is on {bills} bills, the most among people who came back.",
                f"{name} {bills} बिलों पर है, दोबारा आने वालों में सबसे ज्यादा।",
                f"{name} {bills} bills par hai, jo log laut ke aaye unmein sabse zyada.",
            ),
            "question": "",
        })
    if intent in {"summary", "average", "by_day"} and change is not None and not compared:
        pct = str(change.get("change_pct") or "0")
        sign = "+" if not pct.startswith("-") and pct != "0" else ""
        prev = _span_label(_prev_month(span), lang)
        highlights.append({
            "kind": "recommendation",
            "text": _copy(
                lang,
                f"Compared with {prev}: {sign}{pct}%.",
                f"{prev} से तुलना: {sign}{pct}%।",
                f"{prev} se compare: {sign}{pct}%.",
            ),
            "question": "",
        })
    elif intent == "least" and rows:
        qty = qty_from_milli(int(rows[0].get("qty_milli") or 0), str(rows[0].get("unit") or ""))
        highlights.append({
            "kind": "recommendation",
            "text": _copy(
                lang,
                f"Only {qty} sold in {label}. Consider ordering a little less next time.",
                f"{label} में सिर्फ {qty} बिका। अगली बार थोड़ा कम मंगाना ठीक रहेगा।",
                f"{label} mein sirf {qty} bika. Agli baar thoda kam mangana theek rahega.",
            ),
            "question": "",
        })
    elif intent in {"repeat", "best", "top"} and rows:
        name = str(rows[0]["customer_name"])
        highlights.append({
            "kind": "recommendation",
            "text": _copy(
                lang,
                f"{name} already comes back. Worth greeting by name.",
                f"{name} पहले से लौट कर आता है। नाम लेकर अभिवादन करना अच्छा रहेगा।",
                f"{name} pehle se laut ke aata hai. Naam lekar hello karna achha rahega.",
            ),
            "question": "",
        })
    elif intent == "most" and rows:
        name = str(rows[0]["name"])
        highlights.append({
            "kind": "recommendation",
            "text": _copy(
                lang,
                f"{name} led this period. Keep it easy for the shopkeeper to reach.",
                f"{name} इस अवधि में सबसे आगे रहा। इसे आसानी से हाथ लगने वाली जगह पर रखें।",
                f"{name} is period mein sabse aage raha. Ise aasani se haath lagti jagah rakhein.",
            ),
            "question": "",
        })
    elif intent == "gst" and rate is not None:
        highlights.append({
            "kind": "recommendation",
            "text": _copy(
                lang,
                f"Most of the tax sat in the {int(rate.get('gst_rate') or 0)}% rate.",
                f"ज़्यादातर कर {int(rate.get('gst_rate') or 0)}% दर में रहा।",
                f"Zyadatar tax {int(rate.get('gst_rate') or 0)}% rate mein raha.",
            ),
            "question": "",
        })
    follow = _follow_up(intent, lang)
    if follow:
        highlights.append(follow)
    return highlights


def _follow_up(intent: str, lang: str) -> dict | None:
    if intent in {"most", "item", "gst"}:
        question = "Which item sold the least"
        text = _copy(lang, "Which item sold the least?", "सबसे कम क्या बिका?", "Sabse kam kya bika?")
    elif intent == "least":
        question = "Which item sold the most"
        text = _copy(lang, "Which item sold the most?", "सबसे ज्यादा क्या बिका?", "Sabse zyada kya bika?")
    elif intent in {"repeat", "best", "top"}:
        question = "Show sales for last month"
        text = _copy(lang, "Show sales for last month", "पिछले महीने की बिक्री दिखाओ", "Pichle mahine ki sale dikhao")
    elif intent in {"summary", "average", "by_day"}:
        question = "Which item sold the most"
        text = _copy(lang, "Which item sold the most?", "सबसे ज्यादा क्या बिका?", "Sabse zyada kya bika?")
    else:
        return None
    return {"kind": "suggestion", "text": text, "question": question}


def _copy(lang: str, en: str, hi: str, hinglish: str) -> str:
    if lang == "hi":
        return hi
    if lang == "hinglish":
        return hinglish
    return en


def _ok(frame, span, path, speech, headline, table, chart, sql, row_count, steps, focus, highlights) -> dict:
    return {
        "sample": frame.sample,
        "path": path,
        "range": {"from": span[0].isoformat(), "to": span[1].isoformat(), "label": _span_label(span)},
        "speech": speech,
        "speech_lang": _ANSWER_LANG.get(),
        "headline": headline,
        "table": table,
        "chart": chart,
        "sql": sql,
        "row_count": row_count,
        "refused": None,
        "skipped_unpriced": frame.skipped,
        "steps": steps,
        "focus": focus,
        "highlights": highlights,
    }


def _refused(frame, span, code: str, speech: str, sql: str, steps: list[dict]) -> dict:
    return {
        "speech_lang": _ANSWER_LANG.get(),
        "sample": frame.sample,
        "path": "refused",
        "range": {"from": span[0].isoformat(), "to": span[1].isoformat(), "label": _span_label(span)},
        "speech": speech,
        "headline": speech,
        "table": {"columns": [], "rows": []},
        "chart": None,
        "sql": sql,
        "row_count": 0,
        "refused": code,
        "skipped_unpriced": frame.skipped,
        "steps": steps,
        "focus": {"tab": None, "preset": None, "highlight": []},
        "highlights": [],
    }


def _numbers_ok(sentence: str, rows: list[dict], question: str, span: tuple[date, date]) -> bool:
    allowed = set(_number_tokens(question))
    allowed.update(_number_tokens(span[0].isoformat()))
    allowed.update(_number_tokens(span[1].isoformat()))
    allowed.update(_number_tokens(_span_label(span)))
    for row in rows:
        for value in row.values():
            if value is None:
                continue
            allowed.update(_number_tokens(str(value)))
            if isinstance(value, int) or (isinstance(value, str) and value.isdigit()):
                number = int(value)
                allowed.update(_number_tokens(speech_amount(number)))
                allowed.update(_number_tokens(rupee_from_paise(number)))
                allowed.update(_number_tokens(str(number // 100)))
                allowed.update(_number_tokens(str(number // 1000)))
                allowed.add(str(number // 100))
                allowed.add(str(number // 1000))
                # Quantities are stored in thousandths: 16500 is read as 16.5 l.
                allowed.update(_number_tokens(f"{Decimal(number) / 1000:f}"))
    for token in _number_tokens(sentence):
        if token not in allowed:
            return False
    return True


def _number_tokens(text: str) -> list[str]:
    found = []
    for match in re.findall(r"\d[\d,]*(?:\.\d+)?", text or ""):
        plain = match.replace(",", "")
        found.append(plain)
        if "." in plain:
            found.append(plain.rstrip("0").rstrip("."))
        else:
            found.append(str(int(plain)))
    return found


def _norm(text: str) -> str:
    text = (text or "").lower().replace("?", " ").replace("!", " ").replace(".", " ").replace(",", " ")
    return re.sub(r"\s+", " ", text).strip()


def _has(text: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase in text for phrase in phrases)


def _q(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _last_months(today: date, n: int) -> tuple[date, date]:
    n = max(1, min(12, n))
    first_this = today.replace(day=1)
    end = first_this - timedelta(days=1)
    month = end.month - (n - 1)
    year = end.year
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1), end


def _small_number(token: str) -> int | None:
    words = {
        "1": 1,
        "2": 2,
        "3": 3,
        "4": 4,
        "5": 5,
        "6": 6,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "ek": 1,
        "do": 2,
        "teen": 3,
        "char": 4,
        "paanch": 5,
        "एक": 1,
        "दो": 2,
        "तीन": 3,
        "चार": 4,
    }
    if token.isdigit():
        value = int(token)
        return value if 1 <= value <= 12 else None
    return words.get(token)


def _span_label(span: tuple[date, date], lang: str | None = None) -> str:
    lang = lang or current_lang()
    start, end = span
    if start == end:
        return _short_day(start.isoformat(), lang)
    if start.year == end.year and start.month == end.month and start.day == 1 and end.day == _month_end(end).day:
        names = MONTH_HI if lang == "hi" else MONTH_EN
        return f"{names[start.month - 1]} {start.year}"
    return f"{_short_day(start.isoformat(), lang)} – {_short_day(end.isoformat(), lang)}"


def _month_end(day: date) -> date:
    if day.month == 12:
        return date(day.year, 12, 31)
    return date(day.year, day.month + 1, 1) - timedelta(days=1)


def _short_day(iso: str, lang: str | None = None) -> str:
    lang = lang or current_lang()
    day = date.fromisoformat(iso)
    return f"{day.day} {_month_short(day, lang)}"


def _month_short(day: date, lang: str) -> str:
    if lang == "hi":
        return MONTH_HI[day.month - 1]
    return MONTH_EN[day.month - 1][:3]


def _empty_speech(span: tuple[date, date], lang: str, weekday: int | None = None) -> str:
    label = _span_label(span, lang)
    if weekday is not None:
        return _copy(
            lang,
            f"No bills on {WEEKDAY_EN[weekday]}s in {label}.",
            f"{label} में {WEEKDAY_HI[weekday]} को कोई बिल नहीं है।",
            f"{label} mein {WEEKDAY_EN[weekday]} ko koi bill nahi hai.",
        )
    if lang == "hi":
        return f"{label} में कोई बिल नहीं है।"
    if lang == "hinglish":
        return f"{label} mein koi bill nahi hai."
    return f"No bills from {label}."


def _stock_speech(lang: str) -> str:
    if lang == "hi":
        return "स्टॉक अभी गिना नहीं जाता, इसलिए मैं नहीं बता सकता क्या कम है।"
    if lang == "hinglish":
        return "Stock abhi count nahi hota, isliye main nahi bata sakta kya kam hai."
    return "Stock isn't counted yet, so I can't say what's low."


def _no_model_speech(lang: str) -> str:
    if lang == "hi":
        return "यह सवाल तैयार सूची में नहीं है। बिना मॉडल कुंजी के मैं बस बिक्री, आइटम और ग्राहक के सवालों का जवाब दे सकता हूँ।"
    if lang == "hinglish":
        return "Yeh sawal taiyar list mein nahi hai. Bina model key ke main sales, items aur customers ke sawal hi jawab de sakta hoon."
    return "That isn't one of the ready questions. Without a model key I can answer sales, items and customers, not an open question."


def _safe_speech(lang: str) -> str:
    if lang == "hi":
        return "मैं इस दुकान के बिलों से यह नहीं पढ़ पाया।"
    if lang == "hinglish":
        return "Main is dukaan ke bills se yeh nahi padh paya."
    return "I couldn't read that from this shop's bills."
