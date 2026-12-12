"""Regressions from the pre-finale test pass (12 Dec 2026)."""

from datetime import date

import pytest
from sqlalchemy import event

from app.reports import SqlRejected, build_frame, match_intent, range_from_question, validate_select, weekday_in
from app.sample_shop import seed_sample_shop

TODAY = date(2026, 12, 12)


@pytest.fixture()
def sample(client, monkeypatch):
    monkeypatch.setenv("DEMO_REPORTS", "1")
    monkeypatch.setattr("app.reports.today_ist", lambda: TODAY)
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        seed_sample_shop(db)
    finally:
        db.close()
    return client


def _count_statements():
    import app.db as dbm

    seen = {"n": 0}

    def _before(*_args, **_kwargs):
        seen["n"] += 1

    event.listen(dbm.engine, "before_cursor_execute", _before)
    return seen, lambda: event.remove(dbm.engine, "before_cursor_execute", _before)


def _ask(client, question: str, preset: str = "last_month", lang: str | None = None) -> dict:
    headers = {"X-Bill-Lang": lang} if lang else {}
    response = client.post("/api/reports/ask", json={"question": question, "preset": preset}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _november_bills():
    return [bill for bill in _frame().bills if "2026-11-01" <= bill.sale_date <= "2026-11-30"]


def _frame():
    """The sample shop's frame, as the Ask endpoint builds it (bills belong to the demo user)."""
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Bill

    db = SessionLocal()
    try:
        owner = db.scalars(select(Bill.user_id).where(Bill.seed_tag.like("sample-%")).limit(1)).first()
        return build_frame(db, owner)
    finally:
        db.close()


# ---- 1. History and Customers: a fixed number of queries, however many bills


def test_bills_and_customers_do_not_query_per_bill(sample):
    seen, stop = _count_statements()
    try:
        bills = sample.get("/api/bills")
        bills_statements = seen["n"]
        seen["n"] = 0
        customers = sample.get("/api/customers")
        customer_statements = seen["n"]
    finally:
        stop()
    assert bills.status_code == 200 and customers.status_code == 200
    assert len(bills.json()) > 300
    assert len(customers.json()) > 5
    # Was one query per bill (~600 on the sample shop). Now a handful.
    assert bills_statements <= 12, bills_statements
    assert customer_statements <= 12, customer_statements
    ramesh = next(row for row in customers.json() if row["name"] == "Ramesh Kumar")
    assert ramesh["bill_count"] >= 2
    assert ramesh["last_payable"]


# ---- 3. Ask: date range, weekday routing, top customers


def test_average_bill_on_sundays_filters_sundays(sample):
    body = _ask(sample, "What is the average bill value on Sundays?")
    assert body["path"] == "fast"
    assert "weekday = 6" in body["sql"]
    sundays = [bill for bill in _november_bills() if date.fromisoformat(bill.sale_date).weekday() == 6]
    assert sundays
    assert f"{len(sundays)} bills" in body["headline"]
    assert "Sunday" in body["headline"] and "Sunday" in body["speech"]
    overall = _ask(sample, "What is the average bill value?")
    assert overall["headline"] != body["headline"]


def test_weekday_words_and_intent():
    assert weekday_in("average bill on Sundays") == 6
    assert weekday_in("ravivar ko kitna bika") == 6
    assert weekday_in("सोमवार की बिक्री") == 0
    assert weekday_in("monday vs friday") is None
    assert weekday_in("sale dikhao") is None
    assert match_intent("Which day of the week has the highest sales?", []) == "weekday"
    assert match_intent("Who are my top customers?", []) == "top"
    assert match_intent("is mahine kitni bikri hui?", []) == "summary"


def test_best_weekday_answers_from_the_period(sample):
    body = _ask(sample, "Which day of the week has the highest sales?")
    assert body["path"] == "fast"
    assert "GROUP BY weekday" in body["sql"]
    assert body["range"]["from"] == "2026-11-01"
    totals: dict[int, int] = {}
    for bill in _november_bills():
        day = date.fromisoformat(bill.sale_date).weekday()
        totals[day] = totals.get(day, 0) + bill.payable
    best = max(totals, key=totals.get)
    names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    assert body["headline"].startswith(names[best])


def test_top_customers_rank_named_customers_in_the_period(sample):
    body = _ask(sample, "Who are my top customers?")
    assert body["path"] == "fast"
    assert body["refused"] is None
    names = [row[0] for row in body["table"]["rows"]]
    assert names and "Walk-in" not in names and "" not in names
    totals: dict[str, int] = {}
    for bill in _november_bills():
        if bill.customer_name:
            totals[bill.customer_name] = totals.get(bill.customer_name, 0) + bill.payable
    assert names[0] == max(totals, key=totals.get)
    assert "couldn't" not in body["headline"]


def test_model_sql_only_sees_the_chosen_period(sample, monkeypatch):
    """The model forgot the date filter. Rows must still be November only."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    seen_spans = []

    def fake(_question, _dialect, _error, _lang, span=None):
        seen_spans.append(span)
        return {
            "answerable": True,
            "sql": "SELECT COUNT(*) AS discounted_bill_count FROM shop_bills WHERE discount > 0",
            "reason": "",
            "headline": "{discounted_bill_count} bills had a discount in {period}.",
            "chart": "none",
            "label_column": "",
            "value_column": "",
            "highlights": [],
        }

    monkeypatch.setattr("app.reports._complete", fake)
    # Not a ready question, so it goes to the model path.
    body = _ask(sample, "Count bills where a price cut was given")
    expected = sum(1 for bill in _november_bills() if bill.discount > 0)
    assert body["path"] == "sql"
    assert seen_spans and seen_spans[0] == (date(2026, 11, 1), date(2026, 11, 30))
    assert body["table"]["rows"] == [[str(expected)]]
    assert body["headline"] == f"{expected} bills had a discount in November 2026."
    assert body["range"]["label"] == "November 2026"


def test_model_money_is_formatted_and_headline_is_an_answer(sample, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")

    def fake(_question, _dialect, _error, _lang, span=None):
        return {
            "answerable": True,
            # Old habit: rupees as a decimal. Must still show as ₹ with grouping.
            "sql": (
                "SELECT customer_name, SUM(payable) / 100.0 AS sales_rupees, COUNT(*) AS bill_count "
                "FROM shop_bills WHERE customer_name <> '' GROUP BY customer_name ORDER BY SUM(payable) DESC"
            ),
            "reason": "",
            "headline": "Who are my best buyers",
            "chart": "bar",
            "label_column": "customer_name",
            "value_column": "sales_rupees",
            "highlights": [],
        }

    monkeypatch.setattr("app.reports._complete", fake)
    body = _ask(sample, "Rank my buyers by spend")
    cell = body["table"]["rows"][0][1]
    assert cell.startswith("₹") and "000000" not in cell
    assert body["table"]["columns"] == ["Customer", "Sales", "Bill count"]
    assert body["chart"]["points"][0]["display"].startswith("₹")
    # No placeholders, so the answer is built from the first row, not the question.
    assert body["headline"] != "Who are my best buyers"
    assert body["table"]["rows"][0][0] in body["headline"]
    assert "000000" not in body["headline"]


def test_model_headline_with_a_made_up_number_falls_back(sample, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")

    def fake(_question, _dialect, _error, _lang, span=None):
        return {
            "answerable": True,
            "sql": "SELECT COUNT(*) AS bill_count FROM shop_bills",
            "reason": "",
            "headline": "You had 99999 bills, {bill_count} really.",
            "chart": "none",
            "label_column": "",
            "value_column": "",
            "highlights": [],
        }

    monkeypatch.setattr("app.reports._complete", fake)
    body = _ask(sample, "How many bills?")
    assert "99999" not in body["headline"]
    assert str(len(_november_bills())) in body["headline"]


def test_clock_functions_are_rejected():
    for sql in (
        "SELECT COUNT(*) FROM shop_bills WHERE sale_date >= CURRENT_DATE",
        "SELECT COUNT(*) FROM shop_bills WHERE sale_date >= date('now', 'start of month')",
        "SELECT COUNT(*) FROM shop_bills WHERE sale_date >= TO_CHAR(DATE_TRUNC('MONTH', CURRENT_DATE), 'YYYY-MM-DD')",
        "SELECT COUNT(*) FROM shop_bills WHERE sale_date <= NOW()",
    ):
        with pytest.raises(SqlRejected):
            validate_select(sql, "sqlite" if "now'" in sql else "postgres")


# ---- 5. Hinglish month question


def test_is_mahine_means_this_month_so_far(sample):
    assert range_from_question("is mahine kitni bikri hui?", TODAY) == (date(2026, 12, 1), TODAY)
    assert range_from_question("sales in November", TODAY) == (date(2026, 11, 1), date(2026, 11, 30))
    assert range_from_question("नवंबर की बिक्री", TODAY) == (date(2026, 11, 1), date(2026, 11, 30))
    body = _ask(sample, "is mahine kitni bikri hui?", lang="hinglish")
    assert body["path"] == "fast"
    assert body["range"]["from"] == "2026-12-01" and body["range"]["to"] == "2026-12-12"
    assert "sales_rupees" not in body["headline"]
    assert "rupees" in body["speech"]


# ---- 10/11/12. Labels, share, comparison


def test_hindi_labels_and_share_and_comparison(sample):
    report = sample.get("/api/reports?preset=last_month", headers={"X-Bill-Lang": "hi"}).json()
    assert report["label"] == "नवंबर 2026"
    body = _ask(sample, "How are sales compared to last month?")
    assert "October 2026" in body["speech"] and "%" in body["speech"]
    assert "%" in body["headline"]
    most = _ask(sample, "Which item sold the most")
    share = next(item["text"] for item in most["highlights"] if "%" in item["text"])
    lines = [line for line in _frame().lines if "2026-11-01" <= line.sale_date <= "2026-11-30"]
    top = most["table"]["rows"][0][0]
    top_amount = sum(line.amount for line in lines if line.name == top)
    pct = round(top_amount * 1000 / sum(line.amount for line in lines)) / 10
    assert f"{pct:g}%" in share, share


# ---- 8. Discounts said with items


def test_discount_with_items_is_not_an_item(client):
    first = client.post("/api/bill/utterance", json={"text": "do kilo atta aur 10 percent discount"}).json()
    names = [line["name"] for line in first["bill"]["lines"]]
    assert names == ["Aashirvaad Atta"]
    assert first["bill"]["discount_kind"] == "percent"
    assert float(first["bill"]["discount_value"]) == 10
    flat = client.post("/api/bill/utterance", json={"text": "fifty rupees discount do"}).json()
    assert [line["name"] for line in flat["bill"]["lines"]] == ["Aashirvaad Atta"]
    assert flat["bill"]["discount_kind"] == "flat"
    assert float(flat["bill"]["discount_value"]) == 50
    hindi = client.post("/api/bill/utterance", json={"text": "पचास रुपये छूट दो"}).json()
    assert hindi["bill"]["discount_kind"] == "flat"
    assert all("discount" not in line["name"].lower() for line in hindi["bill"]["lines"])



def test_discount_count_is_a_ready_answer(sample):
    from app import reports

    assert reports.match_intent("How many bills had a discount?", []) == "discount"
    assert reports.match_intent("पिछले महीने कितने बिलों में छूट थी?", []) == "discount"
    assert reports.match_intent("kitne bills par discount tha", []) == "discount"
    body = _ask(sample, "How many bills had a discount?")
    assert body["path"] == "fast"
    assert body["range"]["label"] == "November 2026"
    expected = sum(1 for bill in _november_bills() if bill.discount > 0)
    total = len(_november_bills())
    assert body["headline"].startswith(f"{expected} of {total} bills had a discount · ₹")
    hi = _ask(sample, "पिछले महीने कितने बिलों में छूट थी?", lang="hi")
    assert hi["path"] == "fast"
    assert "छूट" in hi["headline"]


def test_item_and_discount_reply_reads_as_sentences(client):
    en = client.post("/api/bill/utterance", json={"text": "2 parle g and 10 percent discount"}).json()
    assert en["speech"] == "Added one item. 10 percent discount applied"
    client.post("/api/bill/new")
    hing = client.post(
        "/api/bill/utterance", json={"text": "do maggi aur bees rupaye discount"}, headers={"X-Bill-Lang": "hinglish"}
    ).json()
    assert hing["speech"] == "Ek cheez jod di. 20 rupaye discount laga diya"
    client.post("/api/bill/new")
    hi = client.post(
        "/api/bill/utterance", json={"text": "दो पारले जी और दस प्रतिशत छूट"}, headers={"X-Bill-Lang": "hi"}
    ).json()
    assert hi["speech"] == "एक चीज़ जोड़ दी। 10 प्रतिशत छूट लगा दी"
