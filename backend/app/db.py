from __future__ import annotations

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import database_path
from app.models import COLUMN_PATCHES, Base
from app.seed import seed_if_empty

engine = None
SessionLocal: sessionmaker[Session] | None = None


def normalize_database_url(url: str) -> str:
    """Turn a libpq URL into the SQLAlchemy psycopg driver URL. Empty stays empty."""
    url = (url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def database_url() -> str:
    """Postgres when DATABASE_URL (or POSTGRES_URL) is set, otherwise the SQLite file.

    Vercel's Marketplace Postgres (Neon) adds DATABASE_URL to the project when
    connected; some setups name it POSTGRES_URL. Without either, on Vercel the
    SQLite file lives in each instance's /tmp and is not shared between instances.
    """
    from app.config import env

    configured = normalize_database_url(env("DATABASE_URL") or env("POSTGRES_URL"))
    if configured:
        return configured
    return f"sqlite:///{database_path()}"


def init_db() -> None:
    global engine, SessionLocal
    if engine is not None:
        engine.dispose()
    url = database_url()
    kwargs: dict = {}
    if url.startswith("sqlite"):
        path = url.removeprefix("sqlite:///")
        parent = path.rsplit("/", 1)[0] if "/" in path else ""
        if parent:
            import os

            os.makedirs(parent, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # Serverless Postgres closes idle connections; check before reuse.
        kwargs["pool_pre_ping"] = True
        kwargs["pool_recycle"] = 300
    engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):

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
        from app.sample_shop import seed_sample_shop

        seed_sample_shop(db)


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
