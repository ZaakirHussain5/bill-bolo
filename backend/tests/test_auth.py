"""Demo sign-in, the display-only plan, and a locked Google button when no client exists."""

from app.auth import read_session, sign_session
from app.db import normalize_database_url


def test_session_cookie_rejects_tampering():
    token = sign_session(7, now=1_700_000_000)
    assert read_session(token, now=1_700_000_000) == 7
    assert read_session(token[:-1] + ("a" if token[-1] != "a" else "b"), now=1_700_000_000) is None
    assert read_session(token, now=1_700_000_000 + 60 * 60 * 24 * 40) is None


def test_demo_sign_in_scopes_bills_and_plan_is_stored(client):
    anon = client.post("/api/bill/utterance", json={"text": "one parle g"})
    assert anon.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    demo = client.post("/api/auth/demo")
    assert demo.status_code == 200, demo.text
    assert demo.json()["demo"] is True
    assert demo.json()["plan"] == ""
    assert demo.json()["email"].startswith("demo+")
    assert demo.json()["email"].endswith("@billbolo.local")

    mine = client.get("/api/bill")
    assert mine.json()["lines"] == []
    added = client.post("/api/bill/utterance", json={"text": "two kilo atta"})
    assert any(line["name"] == "Aashirvaad Atta" for line in added.json()["bill"]["lines"])

    plan = client.post("/api/auth/plan", json={"plan": "pro"})
    assert plan.status_code == 200
    assert plan.json()["plan"] == "pro"
    assert client.post("/api/auth/plan", json={"plan": "enterprise"}).status_code == 400

    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    restored = client.get("/api/bill")
    assert any(line["name"] == "Parle-G" for line in restored.json()["lines"])
    assert all(line["name"] != "Aashirvaad Atta" for line in restored.json()["lines"])

    again = client.post("/api/auth/demo")
    assert again.status_code == 200
    assert again.json()["plan"] == ""
    assert again.json()["id"] != demo.json()["id"]
    assert again.json()["demo"] is True


def test_google_button_stays_off_without_credentials(client):
    config = client.get("/api/auth/config")
    assert config.json() == {"google": False, "demo": True}
    assert client.get("/api/config").json()["google_signin"] is False
    missing = client.get("/api/auth/google", follow_redirects=False)
    assert missing.status_code == 404


def test_database_url_rewrites_postgres_and_keeps_sqlite(monkeypatch):
    assert normalize_database_url("postgres://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"
    assert normalize_database_url("postgresql://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"
    assert normalize_database_url("postgresql+psycopg://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"
    assert normalize_database_url("") == ""

    monkeypatch.delenv("DATABASE_URL", raising=False)
    from app.db import database_url

    assert database_url().startswith("sqlite:///")
    monkeypatch.setenv("DATABASE_URL", "postgres://shop:secret@db.example/billbolo")
    assert database_url() == "postgresql+psycopg://shop:secret@db.example/billbolo"
