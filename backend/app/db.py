from __future__ import annotations

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import database_path
from app.models import COLUMN_PATCHES, Base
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
    _ensure_columns(engine)
    with SessionLocal() as db:
        seed_if_empty(db)


def _ensure_columns(bound) -> None:
    """Add columns introduced after a database file was first created."""
    insp = inspect(bound)
    tables = set(insp.get_table_names())
    missing: list[tuple[str, str, str]] = []
    for table, column, ddl in COLUMN_PATCHES:
        if table not in tables:
            continue
        have = {col["name"] for col in insp.get_columns(table)}
        if column not in have:
            missing.append((table, column, ddl))
    if not missing:
        return
    with bound.begin() as conn:
        for table, column, ddl in missing:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def get_db():
    if SessionLocal is None:
        init_db()
    assert SessionLocal is not None
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
