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

    # Preview shares the production DATABASE_URL on this project. A preview must
    # not open that database: startup would migrate it, and a signup would write it.
    # PREVIEW_DATABASE_URL is the owner's opt-in if they later give preview its own database.
    if env("VERCEL_ENV") == "preview":
        preview = normalize_database_url(env("PREVIEW_DATABASE_URL"))
        if preview:
            return preview
        return "sqlite:////tmp/billbolo-preview.db"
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
    if url.startswith("sqlite"):
        _prepare(engine)
        return
    # Serverless cold starts can run this in several instances at once. When the
    # database already carries this build's schema stamp, one query is enough and
    # no instance waits on another. Otherwise a Postgres advisory lock lets one
    # instance create, migrate and seed while the rest wait, then find the work done.
    stamp = schema_stamp()
    with engine.connect() as lock_conn:
        if _stamp_matches(lock_conn, stamp):
            return
        lock_conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": INIT_LOCK_KEY})
        lock_conn.commit()
        try:
            if not _stamp_matches(lock_conn, stamp):
                _prepare(engine)
                _write_stamp(stamp)
        finally:
            lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": INIT_LOCK_KEY})
            lock_conn.commit()


INIT_LOCK_KEY = 7243019
STAMP_KEY = "schema_stamp"


def schema_stamp() -> str:
    """A short hash of everything startup prepares: tables, column patches, the seed
    catalogue and the sample-shop tag. A new build that changes any of them gets a
    new stamp, so its first instance runs the full preparation once."""
    import hashlib

    from app.config import demo_reports_enabled
    from app.sample_shop import TAG
    from app.seed import CATALOGUE

    parts = [
        repr(sorted((t.name, sorted(c.name for c in t.columns)) for t in Base.metadata.sorted_tables)),
        repr(COLUMN_PATCHES),
        repr(CATALOGUE),
        TAG if demo_reports_enabled() else "no-sample",
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def _stamp_matches(conn, stamp: str) -> bool:
    try:
        value = conn.execute(text("SELECT value FROM settings WHERE key = :k"), {"k": STAMP_KEY}).scalar()
    except Exception:  # noqa: BLE001 - no settings table yet on a new database
        conn.rollback()
        return False
    conn.commit()
    return value == stamp


def _write_stamp(stamp: str) -> None:
    from app.models import Setting

    assert SessionLocal is not None
    with SessionLocal() as db:
        db.merge(Setting(key=STAMP_KEY, value=stamp))
        db.commit()


def _prepare(bound) -> None:
    assert SessionLocal is not None
    Base.metadata.create_all(bound)
    _ensure_columns(bound)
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
    postgres = bound.dialect.name == "postgresql"
    for table, column, ddl in missing:
        # Several serverless instances can start at once, so each column is its own
        # transaction and an add that another instance already made is not an error.
        guard = "IF NOT EXISTS " if postgres else ""
        try:
            with bound.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {guard}{column} {ddl}"))
        except Exception as exc:  # noqa: BLE001
            if "duplicate column" not in str(exc).lower() and "already exists" not in str(exc).lower():
                raise


def get_db():
    if SessionLocal is None:
        init_db()
    assert SessionLocal is not None
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
