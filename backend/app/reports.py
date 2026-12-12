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
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from app.billing import _totals, acting_user_id
from app.config import data_chat_model, env
from app.gst import D
from app.i18n import current_lang
from app.models import Bill, Item

IST = ZoneInfo("Asia/Kolkata")
ROW_CAP = 50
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
    items = list(db.scalars(select(Item)).all())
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


def ask(db: Session, question: str, preset: str = "last_month") -> dict:
    question = " ".join((question or "").split())[:500]
    user_id = acting_user_id(db)
    frame = build_frame(db, user_id)
    lang = current_lang()
    today = today_ist()
    span = range_from_question(question, today) or range_from_preset(preset, today)
    intent = match_intent(question, frame.items)
    if intent == "stock":
        speech = _stock_speech(lang)
        return _refused(frame, span, "stock_not_tracked", speech, "", _fail_steps("fast", speech, 0))
    if intent is not None:
        return _fast(db, frame, intent, span, question, lang)
    if not env("OPENAI_API_KEY"):
        speech = _no_model_speech(lang)
        return _refused(frame, span, "no_model", speech, "", _fail_steps("none", speech, 0))
    return _model(db, frame, question, span, lang)


def match_intent(question: str, items: list[ItemFact]) -> str | None:
    text = _norm(question)
    if _has(text, ("which day", "what day", "which date", "kis din", "किस दिन")):
        return None
    if _has(text, ("running low", "low stock", "stock kam", "स्टॉक", "khatam ho", "what is low", "what's low", "whats low")):
        return "stock"
    if _has(text, ("sold the least", "the least", "least sold", "sabse kam", "सबसे कम", "slow moving", "slow-moving", "dheere bik", "धीरे बिक")):
        return "least"
    if _has(text, ("sold the most", "the most", "most sold", "sabse zyada", "सबसे ज्यादा", "सबसे अधिक", "highest selling", "top item", "top selling")):
        return "most"
    if _has(text, ("repeat customer", "repeat customers", "baar baar", "बार बार", "top 3 customer", "top 3 repeat")):
        return "repeat"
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
    if _has(text, ("sale", "sales", "बिक्री", "revenue", "kitna bika", "कितना बिका", "dikhao", "दिखाओ", "show me")):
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


def range_from_question(question: str, today: date) -> tuple[date, date] | None:
    text = _norm(question)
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
    for node in tree.walk():
        if isinstance(node, exp.Func):
            called = {(node.sql_name() or "").lower(), (getattr(node, "name", "") or "").lower()}
            if called & BANNED_FUNCS:
                raise SqlRejected("function is not allowed")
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


def _fast(db: Session, frame: Frame, intent: str, span: tuple[date, date], question: str, lang: str) -> dict:
    sql, label_col, value_col = _fast_sql(intent, span, question, frame)
    rows = _run(db, frame, sql)
    day_rows: list[dict] = []
    if intent == "summary" or intent == "average":
        speech, headline = _summary_words(rows, span, lang, average=intent == "average")
        day_sql, _, _ = _fast_sql("by_day", span, question, frame)
        day_rows = _run(db, frame, day_sql)
        chart = _chart(day_rows, "sale_date", "payable")
        table = _table(day_rows, ("sale_date", "bills", "payable"))
        used = rows + day_rows
        shown_sql = sql
    elif intent == "by_day":
        speech, headline = _day_words(rows, span, lang)
        chart = _chart(rows, "sale_date", "payable")
        table = _table(rows, ("sale_date", "bills", "payable"))
        used = rows
        shown_sql = sql
    elif intent == "gst":
        speech, headline = _gst_words(rows, span, lang)
        chart = None
        table = _table(rows, ("taxable", "cgst", "sgst", "igst", "gst"))
        used = rows
        shown_sql = sql
    else:
        speech, headline = _ranked_words(intent, rows, span, lang)
        chart = _chart(rows, label_col, value_col)
        table = _table(rows, _columns_for(intent, rows))
        used = rows
        shown_sql = sql
    extra = _fast_metric_rows(db, frame, intent, span)
    checked_rows = used + extra
    if not _numbers_ok(speech, checked_rows, question, span) or not _numbers_ok(headline, checked_rows, question, span):
        speech = _safe_speech(lang)
        headline = speech
    highlights = _keep_highlights(_fast_highlights(intent, rows, extra, span, lang), checked_rows, question, span)
    views = {
        "by_day": ["shop_bills"],
        "gst": ["shop_bills", "shop_lines"],
        "repeat": ["shop_bills"],
        "best": ["shop_bills"],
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


def _model(db: Session, frame: Frame, question: str, span: tuple[date, date], lang: str) -> dict:
    dialect = _dialect(db)
    error = ""
    retries = 0
    for _attempt in range(2):
        try:
            plan = _complete(question, dialect, error, lang)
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
        headline = str(plan.get("headline") or "").strip()
        if not headline or not _numbers_ok(headline, rows, question, span):
            headline = _safe_speech(lang)
        chart = None
        if plan.get("chart") == "bar":
            chart = _chart(rows, str(plan.get("label_column") or ""), str(plan.get("value_column") or ""))
        table = _table(rows, tuple(rows[0].keys()) if rows else ())
        highlights = _model_highlights(plan, rows, question, span)
        views = _views_in(sql)
        tab = _tab_for_sql(sql, question)
        return _ok(
            frame,
            span,
            "sql",
            headline,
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


def _fast_sql(intent: str, span: tuple[date, date], question: str, frame: Frame) -> tuple[str, str, str]:
    start, end = _q(span[0].isoformat()), _q(span[1].isoformat())
    where = f"sale_date >= {start} AND sale_date <= {end}"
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
    if intent in {"repeat", "best"}:
        limit = 3 if intent == "repeat" else 1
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


def _run(db: Session, frame: Frame, sql: str) -> list[dict]:
    dialect = _dialect(db)
    checked = validate_select(sql, dialect)
    bind = db.get_bind()
    conn = bind.connect()
    try:
        _reset_read_only(conn, dialect)
        _drop_temp(conn)
        _create_temp(conn)
        _insert_frame(conn, frame)
        conn.commit()
        if dialect == "postgres":
            conn.exec_driver_sql("BEGIN READ ONLY")
            conn.exec_driver_sql("SET LOCAL statement_timeout = '2s'")
            try:
                result = conn.execute(text(checked))
                rows = [dict(row) for row in result.mappings().all()]
            finally:
                conn.exec_driver_sql("ROLLBACK")
        else:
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
                conn.exec_driver_sql("PRAGMA query_only = OFF")
                if hasattr(raw, "set_progress_handler"):
                    raw.set_progress_handler(None, 0)
        conn.commit()
        _drop_temp(conn)
        conn.commit()
        return rows
    finally:
        conn.close()


def _dialect(db: Session) -> str:
    name = db.get_bind().dialect.name
    return "postgres" if name.startswith("postgres") else "sqlite"


def _dbapi(conn):
    raw = conn.connection
    return getattr(raw, "dbapi_connection", raw)


def _reset_read_only(conn, dialect: str) -> None:
    if dialect == "sqlite":
        conn.exec_driver_sql("PRAGMA query_only = OFF")


def _drop_temp(conn) -> None:
    for name in ("shop_lines", "shop_bills", "shop_items"):
        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {name}")


def _create_temp(conn) -> None:
    conn.exec_driver_sql(
        """
        CREATE TEMP TABLE shop_bills (
            bill_id INTEGER,
            sale_date TEXT,
            hour INTEGER,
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
        CREATE TEMP TABLE shop_lines (
            bill_id INTEGER,
            sale_date TEXT,
            hour INTEGER,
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
        CREATE TEMP TABLE shop_items (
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
                "INSERT INTO shop_bills (bill_id, sale_date, hour, is_open, customer_name, customer_state, "
                "payable, discount, taxable, cgst, sgst, igst, round_off) VALUES "
                "(:bill_id, :sale_date, :hour, :is_open, :customer_name, :customer_state, "
                ":payable, :discount, :taxable, :cgst, :sgst, :igst, :round_off)"
            ),
            [bill.__dict__ for bill in frame.bills],
        )
    if frame.lines:
        conn.execute(
            text(
                "INSERT INTO shop_lines (bill_id, sale_date, hour, name, name_hi, item_id, category, unit, "
                "qty_milli, amount, gst_rate, taxable, cgst, sgst, igst) VALUES "
                "(:bill_id, :sale_date, :hour, :name, :name_hi, :item_id, :category, :unit, "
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


def _complete(question: str, dialect: str, error: str, lang: str) -> dict:
    system = (
        "You write one SELECT for a kirana shop's own sales. "
        f"Dialect: {dialect}. "
        "Tables, already limited to this shop: "
        "shop_bills(bill_id, sale_date, hour, is_open, customer_name, customer_state, payable, discount, taxable, cgst, sgst, igst, round_off), "
        "shop_lines(bill_id, sale_date, hour, name, name_hi, item_id, category, unit, qty_milli, amount, gst_rate, taxable, cgst, sgst, igst), "
        "shop_items(item_id, name, name_hi, category, unit, price, gst_rate, active). "
        "sale_date is YYYY-MM-DD text. Compare it with <= and >=. "
        "payable, amount, taxable, cgst, sgst, igst, discount, round_off and price are integer paisa (100 paisa = 1 rupee). "
        "qty_milli is the quantity times 1000. "
        "Empty customer_name is a walk-in. Do not use any other table, schema, or function. "
        "If these columns cannot answer, set answerable false, sql to an empty string, and reason to a short sentence with no invented figure. "
        f"Write headline in {lang}, using only numbers you expect the query to return. "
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
        label = f"{start.day} {end.strftime('%b')}" if start == end else f"{start.day}–{end.day} {end.strftime('%b')}"
        out.append({"label": label, "payable": sum(row["payable"] for row in rows), "bills": sum(row["bills"] for row in rows)})
    return out


def _summary_words(rows: list[dict], span: tuple[date, date], lang: str, *, average: bool) -> tuple[str, str]:
    if not rows or int(rows[0].get("bills") or 0) == 0:
        line = _empty_speech(span, lang)
        return line, line
    payable = int(rows[0]["payable"])
    bills = int(rows[0]["bills"])
    amount = speech_amount(payable)
    if average:
        avg = int(rows[0].get("average") or 0)
        avg_text = speech_amount(avg)
        if lang == "hi":
            line = f"औसत बिल {avg_text} रुपये है, {bills} बिलों में।"
        elif lang == "hinglish":
            line = f"Average bill {avg_text} rupees hai, {bills} bills mein."
        else:
            line = f"The average bill is {avg_text} rupees, across {bills} bills."
        return line, f"Average {rupee_from_paise(avg)} · {bills} bills"
    if lang == "hi":
        spoken = f"{_span_label(span)} की बिक्री {amount} रुपये है, {bills} बिलों से।"
    elif lang == "hinglish":
        spoken = f"{_span_label(span)} ki sale {amount} rupees hai, {bills} bills se."
    else:
        spoken = f"{_span_label(span)} sales were {amount} rupees, from {bills} bills."
    headline = spoken.replace(amount, rupee_from_paise(payable)).replace(" rupees", "").replace(" रुपये", "")
    return spoken, headline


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


def _chart(rows: list[dict], label_col: str, value_col: str) -> dict | None:
    if not rows or label_col not in rows[0] or value_col not in rows[0]:
        return None
    points = []
    for row in rows[:31]:
        raw = int(row[value_col] or 0)
        if value_col in MONEY_COLUMNS:
            display = rupee_from_paise(raw)
            value = raw
        elif value_col == "qty_milli":
            display = qty_from_milli(raw, str(row.get("unit") or ""))
            value = raw
        else:
            display = str(raw)
            value = raw
        label = str(row[label_col])
        if label_col == "sale_date":
            label = _short_day(label)
        points.append({"label": label, "value": value, "display": display})
    if not points or all(point["value"] == 0 for point in points):
        return None
    return {"kind": "bar", "points": points}


def _table(rows: list[dict], columns: tuple[str, ...]) -> dict:
    headers = [_header(column) for column in columns]
    body = []
    for row in rows[:8]:
        cells = []
        for column in columns:
            value = row.get(column)
            if column in MONEY_COLUMNS and value is not None:
                cells.append(rupee_from_paise(int(value)))
            elif column == "qty_milli" and value is not None:
                cells.append(qty_from_milli(int(value), str(row.get("unit") or "")))
            elif column == "sale_date" and value is not None:
                cells.append(_short_day(str(value)))
            else:
                cells.append("" if value is None else str(value))
        body.append(cells)
    return {"columns": headers, "rows": body}


def _columns_for(intent: str, rows: list[dict]) -> tuple[str, ...]:
    if intent in {"repeat", "best"}:
        return ("customer_name", "bills", "payable")
    if rows and "qty_milli" in rows[0]:
        return ("name", "qty_milli", "amount")
    return tuple(rows[0].keys()) if rows else ()


def _header(column: str) -> str:
    return {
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
    }.get(column, column)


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
        "gst": "gst",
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
    if intent in {"most", "least", "item"} and rows and rows[0].get("name"):
        highlight = [str(rows[0]["name"])]
    elif intent in {"repeat", "best"}:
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


def _fast_metric_rows(db: Session, frame: Frame, intent: str, span: tuple[date, date]) -> list[dict]:
    extra: list[dict] = []
    share = _share_row(db, frame, span) if intent in {"summary", "average", "most", "least", "item", "by_day"} else None
    if share:
        extra.append(share)
    change = _change_row(db, frame, span) if intent in {"summary", "average", "by_day"} else None
    if change:
        extra.append(change)
    rate = _top_rate_row(db, frame, span) if intent == "gst" else None
    if rate:
        extra.append(rate)
    return extra


def _where(span: tuple[date, date]) -> str:
    return f"sale_date >= {_q(span[0].isoformat())} AND sale_date <= {_q(span[1].isoformat())}"


def _share_row(db: Session, frame: Frame, span: tuple[date, date]) -> dict | None:
    where = _where(span)
    sql = (
        "SELECT name, COALESCE(SUM(amount), 0) AS amount, "
        f"(SELECT COALESCE(SUM(payable), 0) FROM shop_bills WHERE {where}) AS total, "
        "CASE WHEN (SELECT COALESCE(SUM(payable), 0) FROM shop_bills WHERE "
        f"{where}) = 0 THEN 0 ELSE COALESCE(SUM(amount), 0) * 100 / "
        f"(SELECT COALESCE(SUM(payable), 0) FROM shop_bills WHERE {where}) END AS share "
        f"FROM shop_lines WHERE {where} GROUP BY name "
        "HAVING COALESCE(SUM(amount), 0) > 0 ORDER BY amount DESC LIMIT 1"
    )
    found = _run(db, frame, sql)
    return found[0] if found else None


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
    return found[0]


def _top_rate_row(db: Session, frame: Frame, span: tuple[date, date]) -> dict | None:
    where = _where(span)
    sql = (
        "SELECT gst_rate, COALESCE(SUM(cgst), 0) + COALESCE(SUM(sgst), 0) + COALESCE(SUM(igst), 0) AS tax "
        f"FROM shop_lines WHERE {where} GROUP BY gst_rate ORDER BY tax DESC LIMIT 1"
    )
    found = _run(db, frame, sql)
    return found[0] if found else None


def _fast_highlights(intent: str, rows: list[dict], extra: list[dict], span: tuple[date, date], lang: str) -> list[dict]:
    label = _span_label(span)
    share = next((row for row in extra if "share" in row), None)
    change = next((row for row in extra if "change_pct" in row), None)
    rate = next((row for row in extra if "gst_rate" in row and "tax" in row), None)
    highlights: list[dict] = []
    if intent in {"summary", "average", "by_day"} and share and rows:
        name = str(share.get("name") or "")
        pct = int(share.get("share") or 0)
        highlights.append({
            "kind": "explanation",
            "text": _copy(
                lang,
                f"{name} was {pct}% of {label} sales.",
                f"{name} {label} की बिक्री का {pct}% था।",
                f"{name} {label} ki sale ka {pct}% tha.",
            ),
            "question": "",
        })
    elif intent in {"most", "least", "item"} and rows:
        row = rows[0]
        name = str(row.get("name") or "")
        amount = rupee_from_paise(int(row.get("amount") or 0))
        qty = qty_from_milli(int(row.get("qty_milli") or 0), str(row.get("unit") or ""))
        if share and intent == "most":
            highlights.append({
                "kind": "explanation",
                "text": _copy(
                    lang,
                    f"{name} was {int(share.get('share') or 0)}% of {label} sales.",
                    f"{name} {label} की बिक्री का {int(share.get('share') or 0)}% था।",
                    f"{name} {label} ki sale ka {int(share.get('share') or 0)}% tha.",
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
    if intent in {"summary", "average", "by_day"} and change is not None:
        pct = int(change.get("change_pct") or 0)
        sign = "+" if pct > 0 else ""
        highlights.append({
            "kind": "recommendation",
            "text": _copy(
                lang,
                f"Compared with the previous month: {sign}{pct}%.",
                f"पिछले महीने से तुलना: {sign}{pct}%।",
                f"Pichle mahine se compare: {sign}{pct}%.",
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
    elif intent in {"repeat", "best"} and rows:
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
    elif intent in {"repeat", "best"}:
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


def _span_label(span: tuple[date, date]) -> str:
    start, end = span
    if start == end:
        return _short_day(start.isoformat())
    if start.year == end.year and start.month == end.month and start.day == 1 and end.day == _month_end(end).day:
        return start.strftime("%B %Y")
    return f"{_short_day(start.isoformat())} – {_short_day(end.isoformat())}"


def _month_end(day: date) -> date:
    if day.month == 12:
        return date(day.year, 12, 31)
    return date(day.year, day.month + 1, 1) - timedelta(days=1)


def _short_day(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day.day} {day.strftime('%b')}"


def _empty_speech(span: tuple[date, date], lang: str) -> str:
    label = _span_label(span)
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
