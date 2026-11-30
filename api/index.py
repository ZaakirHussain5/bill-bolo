"""Vercel entrypoint. Wraps the same FastAPI app that docker compose runs.

Vercel's filesystem is read-only except /tmp, so the SQLite database is
created and seeded there on cold start. Data is ephemeral on Vercel.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DATABASE_PATH", "/tmp/billbolo.db")

from app.main import app  # noqa: E402,F401
