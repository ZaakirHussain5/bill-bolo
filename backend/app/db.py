from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import database_path
from app.models import Base
from app.seed import seed_if_empty

engine = None
SessionLocal: sessionmaker[Session] | None = None


def init_db() -> None:
    global engine, SessionLocal
    if engine is not None:
        engine.dispose()
    path = database_path()
    parent = path.rsplit("/", 1)[0] if "/" in path else ""
    if parent:
        import os

        os.makedirs(parent, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _record):  # noqa: ARG001
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_if_empty(db)


def get_db():
    if SessionLocal is None:
        init_db()
    assert SessionLocal is not None
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
