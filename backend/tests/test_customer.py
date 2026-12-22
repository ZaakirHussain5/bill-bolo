"""Customer name, phone, GSTIN and state on the open bill."""

import sqlite3

from app.parser import parse, parse_customer


def test_touch_customer_is_stored_and_printed(client):
    saved = client.patch(
        "/api/bill/customer",
        json={
            "name": "ramesh kumar",
            "phone": "+91 98450 12345",
            "gstin": "29abcde1234f1z5",
            "state": "karnataka",
        },
    )
    assert saved.status_code == 200, saved.text
    bill = saved.json()
    assert bill["customer"] == {
        "name": "Ramesh Kumar",
        "phone": "9845012345",
        "gstin": "29ABCDE1234F1Z5",
        "state": "Karnataka",
    }
    text = bill["whatsapp_text"]
    assert "Ramesh Kumar" in text
    assert "9845012345" in text
    assert "GSTIN 29ABCDE1234F1Z5" in text
    assert "Karnataka" in text

    again = client.get("/api/bill")
    assert again.json()["customer"]["name"] == "Ramesh Kumar"

    history = client.get("/api/bills")
    assert history.status_code == 200
    # An empty bill is omitted from history until it has lines.
    client.post("/api/bill/utterance", json={"text": "one parle g"})
    listed = client.get("/api/bills").json()
    assert listed[0]["customer_name"] == "Ramesh Kumar"


def test_customer_fields_are_optional_and_validated(client):
    cleared = client.patch(
        "/api/bill/customer",
        json={"name": "", "phone": "", "gstin": "", "state": ""},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["customer"]["name"] == ""

    partial = client.patch("/api/bill/customer", json={"name": "Asha"})
    assert partial.status_code == 200
    assert partial.json()["customer"]["name"] == "Asha"
    assert partial.json()["customer"]["phone"] == ""

    bad_phone = client.patch("/api/bill/customer", json={"phone": "12345"})
    assert bad_phone.status_code == 400
    bad_gstin = client.patch("/api/bill/customer", json={"gstin": "NOPE"})
    assert bad_gstin.status_code == 400
    bad_state = client.patch("/api/bill/customer", json={"state": "Narnia"})
    assert bad_state.status_code == 400
    # The failed writes did not wipe the name.
    assert client.get("/api/bill").json()["customer"]["name"] == "Asha"


def test_voice_sets_customer_without_adding_items(client):
    named = client.post("/api/bill/utterance", json={"text": "customer name Ramesh Kumar"})
    assert named.status_code == 200, named.text
    body = named.json()
    assert body["parser"] == "rules"
    assert body["parsed"]["action"] == "customer"
    assert body["bill"]["customer"]["name"] == "Ramesh Kumar"
    assert body["bill"]["lines"] == []
    assert body["speech"] == "Customer saved"

    phone = client.post("/api/bill/utterance", json={"text": "customer phone 9845012345"})
    assert phone.json()["bill"]["customer"]["phone"] == "9845012345"
    assert phone.json()["bill"]["customer"]["name"] == "Ramesh Kumar"

    gstin = client.post("/api/bill/utterance", json={"text": "gstin 29ABCDE1234F1Z5"})
    assert gstin.json()["bill"]["customer"]["gstin"] == "29ABCDE1234F1Z5"

    state = client.post("/api/bill/utterance", json={"text": "customer state Karnataka"})
    assert state.json()["bill"]["customer"]["state"] == "Karnataka"

    hindi = client.post(
        "/api/bill/utterance",
        json={"text": "ग्राहक का नाम सीमा"},
        headers={"X-Bill-Lang": "hi"},
    )
    assert hindi.json()["parsed"]["action"] == "customer"
    assert hindi.json()["bill"]["customer"]["name"] == "सीमा"
    assert hindi.json()["speech"] == "ग्राहक सेव हो गया"

    hindi_state = client.post("/api/bill/utterance", json={"text": "ग्राहक का राज्य कर्नाटक"})
    assert hindi_state.json()["bill"]["customer"]["state"] == "Karnataka"

    sale = client.post("/api/bill/utterance", json={"text": "do kilo atta"})
    assert sale.json()["parsed"]["action"] == "add"
    assert any(line["name"] == "Aashirvaad Atta" for line in sale.json()["bill"]["lines"])
    assert sale.json()["bill"]["customer"]["name"] == "सीमा"


def test_parser_ignores_ordinary_sales():
    assert parse("do kilo atta, ek Parle-G")["action"] == "add"
    assert parse("kitna hua")["action"] == "query"
    assert parse_customer("two kilo atta") is None
    assert parse("customer state Narnia")["state_invalid"] is True


def test_existing_sqlite_gains_customer_columns(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE bills (id INTEGER PRIMARY KEY, created_at VARCHAR(40) NOT NULL, status VARCHAR(16) NOT NULL)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("DATABASE_PATH", str(path))
    from app.db import init_db

    init_db()
    conn = sqlite3.connect(path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(bills)")}
    conn.close()
    assert {"customer_name", "customer_phone", "customer_gstin", "customer_state"} <= cols

    from fastapi.testclient import TestClient

    from app.main import app

    from app.auth import COOKIE, get_or_create_demo_shop, sign_session
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        shop_id = get_or_create_demo_shop(db).id
    finally:
        db.close()
    with TestClient(app) as test_client:
        test_client.cookies.set(COOKIE, sign_session(shop_id))
        saved = test_client.patch("/api/bill/customer", json={"name": "Asha", "state": "Delhi"})
        assert saved.status_code == 200, saved.text
        assert saved.json()["customer"]["name"] == "Asha"
        assert saved.json()["customer"]["state"] == "Delhi"
