"""Reports, the sample shop, and the read-only checker."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.models import Bill, BillLine, User
from app.reports import SqlRejected, match_intent, validate_select
from app.sample_shop import TAG, seed_sample_shop
from app.whatsapp.store import OrderRow, WaBase

IST = ZoneInfo("Asia/Kolkata")


def test_checker_accepts_one_select_and_rejects_the_rest():
    ok = validate_select(
        "SELECT name, SUM(amount) AS amount FROM shop_lines WHERE sale_date >= '2026-11-01' GROUP BY name ORDER BY amount DESC LIMIT 5",
        "sqlite",
    )
    assert "shop_lines" in ok
    assert "LIMIT 5" in ok
    capped = validate_select("SELECT * FROM shop_bills", "sqlite")
    assert "LIMIT 50" in capped

    blocked = [
        "INSERT INTO shop_bills (bill_id) VALUES (1)",
        "SELECT * FROM shop_bills; DELETE FROM shop_bills",
        "DROP TABLE shop_bills",
        "SELECT * FROM bills",
        "SELECT * FROM wa_orders",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM pg_catalog.pg_tables",
        "SELECT load_extension('x')",
        "SELECT * FROM shop_bills; SELECT * FROM shop_lines",
    ]
    for sql in blocked:
        try:
            validate_select(sql, "postgres" if "pg_catalog" in sql else "sqlite")
        except SqlRejected:
            continue
        raise AssertionError(sql)


def test_fast_path_intents_cover_the_demo_questions():
    assert match_intent("Show sales for last month", []) == "summary"
    assert match_intent("pichle mahine ki sale dikhao", []) == "summary"
    assert match_intent("पिछले महीने की बिक्री दिखाओ", []) == "summary"
    assert match_intent("Which item sold the most", []) == "most"
    assert match_intent("sabse zyada kya bika", []) == "most"
    assert match_intent("Which item sold the least", []) == "least"
    assert match_intent("Show me top 3 repeat customers", []) == "repeat"
    assert match_intent("what's running low?", []) == "stock"
    assert match_intent("aaj kitna bika", []) == "summary"
    assert match_intent("show sales for this week", []) == "summary"
    assert match_intent("show sales for last 3 months", []) == "summary"


def test_sample_seed_is_idempotent_and_leaves_real_rows(client):
    from app.db import SessionLocal

    assert SessionLocal is not None
    db = SessionLocal()
    try:
        from app.auth import get_or_create_demo_shop

        shop = get_or_create_demo_shop(db)
        kept = Bill(
            created_at=datetime(2026, 11, 2, 10, 0, tzinfo=IST).isoformat(),
            status="closed",
            user_id=shop.id,
            customer_name="Real Customer",
            seed_tag="",
        )
        db.add(kept)
        db.flush()
        db.add(
            BillLine(
                bill_id=kept.id,
                name="Kept",
                qty="1",
                unit="piece",
                unit_price="10.00",
                gst_rate="0",
                heard="should-stay",
                position=1,
            )
        )
        db.commit()
        WaBase.metadata.create_all(db.get_bind())
        db.add(OrderRow(id="wa-real-1", customer_name="WhatsApp person"))
        db.commit()
        kept_id = kept.id

        os.environ["DEMO_REPORTS"] = "1"
        seed_sample_shop(db)
        seed_sample_shop(db)
        tagged = db.scalar(select(func.count()).select_from(Bill).where(Bill.seed_tag == TAG))
        assert tagged > 100
        again = db.scalar(select(func.count()).select_from(Bill).where(Bill.seed_tag == TAG))
        assert again == tagged
        survivor = db.get(Bill, kept_id)
        assert survivor is not None
        assert survivor.customer_name == "Real Customer"
        assert survivor.lines[0].heard == "should-stay"
        order = db.get(OrderRow, "wa-real-1")
        assert order is not None
        assert order.customer_name == "WhatsApp person"
        other = User(email="other@shop.example", name="Other", created_at="2026-01-01T00:00:00+05:30")
        db.add(other)
        db.flush()
        foreign = Bill(
            created_at=datetime(2026, 11, 3, 11, 0, tzinfo=IST).isoformat(),
            status="closed",
            user_id=other.id,
            customer_name="Other shop",
            seed_tag="sample-v1",
        )
        db.add(foreign)
        db.commit()
        from app.sample_shop import SETTING_KEY
        from app.models import Setting

        setting = db.get(Setting, SETTING_KEY)
        setting.value = "sample-v0"
        db.commit()
        seed_sample_shop(db)
        assert db.get(Bill, foreign.id) is not None
        assert db.get(Bill, kept_id) is not None
    finally:
        os.environ["DEMO_REPORTS"] = "0"
        db.close()


def test_demo_questions_use_real_rows(client, monkeypatch):
    monkeypatch.setenv("DEMO_REPORTS", "1")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        seed_sample_shop(db)
    finally:
        db.close()

    report = client.get("/api/reports?preset=last_month")
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["sample"] is True
    assert body["stock"]["available"] is False
    assert body["sales"]["bills"] > 20
    assert body["customers"]["repeat_count"] >= 3
    assert body["items"]["top"]["name"]
    assert body["items"]["bottom"]["name"]
    assert body["items"]["top"]["name"] != body["items"]["bottom"]["name"]
    assert body["gst"]["rows"]

    def ask(text: str):
        response = client.post("/api/reports/ask", json={"question": text, "preset": "last_month"})
        assert response.status_code == 200, response.text
        return response.json()

    last_month = ask("Show sales for last month")
    hinglish = ask("pichle mahine ki sale dikhao")
    hindi = ask("पिछले महीने की बिक्री दिखाओ")
    assert last_month["path"] == "fast"
    assert last_month["refused"] is None
    assert hinglish["speech"]
    assert "rupees" in hinglish["speech"] or "रुपये" in hindi["speech"]
    assert last_month["range"]["from"].endswith("-11-01")
    assert hinglish["range"] == last_month["range"]
    assert hindi["range"] == last_month["range"]
    assert last_month["sql"].lower().startswith("select")
    assert "shop_bills" in last_month["sql"]
    assert body["sales"]["payable"] in last_month["headline"] or body["sales"]["payable"] in last_month["speech"]

    most = ask("Which item sold the most")
    assert most["path"] == "fast"
    assert body["items"]["top"]["name"] in most["headline"]
    assert most["chart"]["kind"] == "bar"
    assert most["table"]["rows"]

    zyada = ask("sabse zyada kya bika")
    assert body["items"]["top"]["name"] in zyada["headline"]

    least = ask("Which item sold the least")
    assert body["items"]["bottom"]["name"] in least["headline"]
    assert body["items"]["top"]["name"] not in least["headline"]

    repeat = ask("Show me top 3 repeat customers")
    assert repeat["path"] == "fast"
    assert len(repeat["table"]["rows"]) == 3
    names = [row[0] for row in repeat["table"]["rows"]]
    assert "Walk-in" not in names
    assert len(names) == len(set(names))

    stock = ask("what's running low?")
    assert stock["refused"] == "stock_not_tracked"
    assert stock["sql"] == ""
    assert not any(ch.isdigit() for ch in stock["speech"])

    open_question = ask("Which day in November did milk sell the most?")
    assert open_question["path"] == "refused"
    assert open_question["refused"] == "no_model"
    assert open_question["table"]["rows"] == []

    week = ask("show sales for this week")
    assert week["range"]["from"] <= week["range"]["to"]
    today = ask("aaj kitna bika")
    assert today["range"]["from"] == today["range"]["to"]


def _step(body, step_id):
    found = [step for step in body["steps"] if step["id"] == step_id]
    assert found, body["steps"]
    return found[0]


def test_fast_path_steps_focus_and_highlights(client, monkeypatch):
    monkeypatch.setenv("DEMO_REPORTS", "1")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        seed_sample_shop(db)
    finally:
        db.close()

    sales = client.post("/api/reports/ask", json={"question": "Show sales for last month", "preset": "today"}).json()
    assert _step(sales, "route")["path"] == "fast"
    assert _step(sales, "check")["status"] == "done"
    pull = _step(sales, "pull")
    assert "shop_bills" in pull["views"]
    assert pull["rows"] > 0
    assert _step(sales, "highlights")["count"] == len(sales["highlights"])
    assert _step(sales, "show")["tab"] == "sales"
    assert sales["focus"]["tab"] == "sales"
    assert sales["focus"]["preset"] == "last_month"
    kinds = {item["kind"] for item in sales["highlights"]}
    assert {"explanation", "suggestion"} <= kinds
    assert any(item["question"] for item in sales["highlights"] if item["kind"] == "suggestion")

    most = client.post("/api/reports/ask", json={"question": "Which item sold the most", "preset": "last_month"}).json()
    assert most["focus"]["tab"] == "items"
    assert most["focus"]["highlight"]
    assert most["focus"]["highlight"][0] in most["headline"]

    repeat = client.post("/api/reports/ask", json={"question": "Show me top 3 repeat customers", "preset": "last_month"}).json()
    assert repeat["focus"]["tab"] == "customers"
    assert len(repeat["focus"]["highlight"]) == 3
    assert _step(repeat, "pull")["views"] == ["shop_bills"]


def test_model_highlights_drop_numbers_that_are_not_in_the_rows(client, monkeypatch):
    monkeypatch.setenv("DEMO_REPORTS", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        seed_sample_shop(db)
    finally:
        db.close()

    def fake(_question, _dialect, _error, _lang, _span=None):
        return {
            "answerable": True,
            "sql": "SELECT COUNT(*) AS bills, COALESCE(SUM(payable), 0) AS payable FROM shop_bills",
            "reason": "",
            "headline": "See the rows",
            "chart": "none",
            "label_column": "",
            "value_column": "",
            "highlights": [
                {"kind": "explanation", "text": "A made up total of 999999 rupees", "question": ""},
                {"kind": "suggestion", "text": "Show sales for this week", "question": "Show sales for this week"},
            ],
        }

    monkeypatch.setattr("app.reports._complete", fake)
    body = client.post(
        "/api/reports/ask",
        json={"question": "Which day in November did milk sell the most?", "preset": "last_month"},
    ).json()
    assert body["path"] == "sql"
    assert _step(body, "route")["path"] == "model"
    texts = [item["text"] for item in body["highlights"]]
    assert "Show sales for this week" in texts
    assert all("999999" not in item["text"] for item in body["highlights"])
    assert _step(body, "highlights")["count"] == len(body["highlights"])
