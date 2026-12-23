import os
import tempfile
from pathlib import Path

_root = Path(tempfile.mkdtemp(prefix="billbolo-pytest-"))
os.environ["DATABASE_PATH"] = str(_root / "boot.db")
os.environ["LLM_PROVIDER"] = ""
os.environ["STT_PROVIDER"] = "browser"
os.environ["DEMO_REPORTS"] = "0"
os.environ["UPI_VPA"] = "billbolo@upi"
os.environ["UPI_PAYEE_NAME"] = "Bill Bolo"
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("SARVAM_API_KEY", None)
os.environ.pop("DATABASE_URL", None)
os.environ.pop("POSTGRES_URL", None)

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bill.db"))
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.setenv("STT_PROVIDER", "browser")
    monkeypatch.setenv("DEMO_REPORTS", "0")
    monkeypatch.setenv("UPI_VPA", "shop@upi")
    from app.db import init_db

    init_db()
    from wa_ready import reset_ready

    reset_ready()
    from app.auth import COOKIE, get_or_create_demo_shop, sign_session
    from app.db import SessionLocal
    from app.main import app

    db = SessionLocal()
    try:
        shop_id = get_or_create_demo_shop(db).id
    finally:
        db.close()

    with TestClient(app) as test_client:
        test_client.cookies.set(COOKIE, sign_session(shop_id))
        yield test_client
