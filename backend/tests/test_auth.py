"""The shared demo session, and the session cookie."""

from app.auth import read_session, sign_session
from app.db import normalize_database_url


def test_session_cookie_rejects_tampering():
    token = sign_session(7, now=1_700_000_000)
    assert read_session(token, now=1_700_000_000) == 7
    assert read_session(token[:-1] + ("a" if token[-1] != "a" else "b"), now=1_700_000_000) is None
    assert read_session(token, now=1_700_000_000 + 60 * 60 * 24 * 40) is None


def test_automatic_demo_session_is_one_shared_shop(client):
    """A visit is the demo shop immediately. Another browser sees the same bills."""
    from fastapi.testclient import TestClient

    from app.auth import COOKIE
    from app.main import app

    me = client.get("/api/auth/me")
    assert me.status_code == 200, me.text
    shop = me.json()
    assert shop["demo"] is True
    assert shop["email"] == "demo@billbolo.local"
    assert shop["name"] == "Demo shop"
    token = client.cookies.get("bb_session")
    assert token
    assert read_session(token) == shop["id"]

    added = client.post("/api/bill/utterance", json={"text": "two kilo atta"})
    assert added.status_code == 200, added.text
    assert any(line["name"] == "Aashirvaad Atta" for line in added.json()["bill"]["lines"])
    closed = client.post("/api/bill/new")
    assert closed.status_code == 200, closed.text

    # No cookie, and a cookie for an older per-visit shop, both land on this shop.
    client.cookies.clear()
    history = client.get("/api/bills")
    assert history.status_code == 200, history.text
    assert any("Aashirvaad Atta" in (row.get("names") or []) for row in history.json())
    assert client.get("/api/auth/me").json()["id"] == shop["id"]

    client.cookies.set(COOKIE, sign_session(999_999))
    assert client.get("/api/auth/me").json()["id"] == shop["id"]
    assert any("Aashirvaad Atta" in (row.get("names") or []) for row in client.get("/api/bills").json())

    with TestClient(app) as other:
        other_me = other.get("/api/auth/me")
        assert other_me.status_code == 200, other_me.text
        assert other_me.json()["id"] == shop["id"]
        assert any("Aashirvaad Atta" in (row.get("names") or []) for row in other.get("/api/bills").json())

    assert client.post("/api/auth/demo").status_code == 404
    assert client.get("/api/auth/google", follow_redirects=False).status_code == 404
    assert "google_signin" not in client.get("/api/config").json()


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
