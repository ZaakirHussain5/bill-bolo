import os
import tempfile
from pathlib import Path

_root = Path(tempfile.mkdtemp(prefix="billbolo-pytest-"))
os.environ["DATABASE_PATH"] = str(_root / "boot.db")
os.environ["LLM_PROVIDER"] = ""
os.environ["STT_PROVIDER"] = "browser"
os.environ["UPI_VPA"] = "billbolo@upi"
os.environ["UPI_PAYEE_NAME"] = "Bill Bolo"
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("SARVAM_API_KEY", None)
os.environ.pop("DATABASE_URL", None)
os.environ.pop("POSTGRES_URL", None)
os.environ.pop("GOOGLE_CLIENT_ID", None)
os.environ.pop("GOOGLE_CLIENT_SECRET", None)
os.environ.pop("GOOGLE_REDIRECT_URI", None)

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bill.db"))
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.setenv("STT_PROVIDER", "browser")
    monkeypatch.setenv("UPI_VPA", "shop@upi")
    from app.db import init_db

    init_db()
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
