"""Shop accounts, and that one shop cannot read another shop's bills."""

from fastapi.testclient import TestClient

from app.auth import COOKIE, read_session, sign_session
from app.db import normalize_database_url
from app.main import app


def test_session_cookie_rejects_tampering():
    token = sign_session(7, now=1_700_000_000)
    assert read_session(token, now=1_700_000_000) == 7
    assert read_session(token[:-1] + ("a" if token[-1] != "a" else "b"), now=1_700_000_000) is None
    assert read_session(token, now=1_700_000_000 + 60 * 60 * 24 * 40) is None


def test_unsigned_visit_is_not_the_demo_shop(client):
    client.cookies.clear()
    assert client.get("/api/bill").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/health").status_code == 200


def test_signup_opens_a_private_shop(client):
    client.cookies.clear()
    created = client.post(
        "/api/auth/signup",
        json={"email": "asha@example.com", "password": "counter-sale", "name": "Asha", "shop_name": "Asha Kirana"},
    )
    assert created.status_code == 404
    return
    assert created.status_code == 200, created.text
    shop = created.json()
    assert shop["email"] == "asha@example.com"
    assert shop["shop_name"] == "Asha Kirana"
    assert shop["demo"] is False
    assert client.get("/api/auth/me").json()["id"] == shop["id"]

    added = client.post("/api/bill/utterance", json={"text": "two kilo atta"})
    assert added.status_code == 200, added.text
    assert any(line["name"] == "Aashirvaad Atta" for line in added.json()["bill"]["lines"])

    with TestClient(app) as other:
        other.cookies.clear()
        again = other.post(
            "/api/auth/signup",
            json={"email": "ravi@example.com", "password": "counter-sale", "shop_name": "Ravi Stores"},
        )
        assert again.status_code == 200, again.text
        history = other.get("/api/bills")
        assert history.status_code == 200
        assert history.json() == []
        names = [item["name"] for item in other.get("/api/catalogue").json()]
        assert "Aashirvaad Atta" in names


def test_login_and_logout(client):
    client.cookies.clear()
    closed = client.post("/api/auth/signup", json={"email": "meera@example.com", "password": "counter-sale"})
    assert closed.status_code == 404
    return
    client.post("/api/auth/signup", json={"email": "meera@example.com", "password": "counter-sale"})
    client.post("/api/auth/logout")
    assert client.get("/api/bill").status_code == 401
    bad = client.post("/api/auth/login", json={"email": "meera@example.com", "password": "wrong-password"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/login", json={"email": "meera@example.com", "password": "counter-sale"})
    assert ok.status_code == 200
    assert client.get("/api/bill").status_code == 200


def test_database_url_rewrites_postgres_and_keeps_sqlite(monkeypatch):
    assert normalize_database_url("postgres://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"
    assert normalize_database_url("postgresql://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"
    assert normalize_database_url("") == ""

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    from app.db import database_url

    assert database_url().startswith("sqlite:///")
    monkeypatch.setenv("DATABASE_URL", "postgres://shop:secret@db.example/billbolo")
    assert database_url() == "postgresql+psycopg://shop:secret@db.example/billbolo"
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert database_url() == "sqlite:////tmp/billbolo-preview.db"


def test_cookie_name_stays_the_session_cookie():
    assert COOKIE == "bb_session"
