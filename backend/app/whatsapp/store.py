"""Conversation state per phone number.

Postgres when ``DATABASE_URL`` is set (no service is provisioned here; we only
connect if the variable already points at one). Otherwise a small SQLite file
next to the catalogue database. ``WHATSAPP_STATE=memory`` keeps it in the
process. On Vercel the SQLite file lives under ``/tmp`` and disappears on a
cold start, and it is not shared across instances.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import String, Text, create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.billing import now_iso
from app.whatsapp.config import env, sqlite_path, state_mode

log = logging.getLogger("billbolo.whatsapp")

# A crashed invocation stops renewing this. Meta retries for days, so a stale
# "processing" row can be claimed again. Longer than the function maxDuration.
_STALE_AFTER = timedelta(seconds=90)


def canon_phone(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def normalize_db_url(url: str) -> str:
    """SQLAlchemy URL. Accepts the ``postgres://`` form some hosts emit."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    scheme, _, rest = url.partition("://")
    if scheme == "postgresql":
        return "postgresql+psycopg://" + rest
    return url


class Store(Protocol):
    def backend(self) -> str: ...

    def get_conv(self, phone: str) -> dict | None: ...

    def save_conv(self, phone: str, payload: dict) -> None: ...

    def claim(self, message_id: str) -> bool: ...

    def finish(self, message_id: str) -> None: ...

    def fail(self, message_id: str) -> None: ...

    def next_bill_number(self) -> int: ...


class WaBase(DeclarativeBase):
    pass


class ConversationRow(WaBase):
    __tablename__ = "wa_conversations"

    phone: Mapped[str] = mapped_column(String(32), primary_key=True)
    payload: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[str] = mapped_column(String(40), default="")


class MessageRow(WaBase):
    __tablename__ = "wa_messages"

    message_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="processing")
    started_at: Mapped[str] = mapped_column(String(40), default="")


class MetaRow(WaBase):
    __tablename__ = "wa_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


def _stale(started_at: str) -> bool:
    try:
        started = datetime.fromisoformat(started_at)
    except ValueError:
        return True
    now = datetime.now(started.tzinfo) if started.tzinfo else datetime.now()
    return now - started > _STALE_AFTER


class MemoryStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._convs: dict[str, dict] = {}
        self._messages: dict[str, dict] = {}
        self._bill_no = 0

    def backend(self) -> str:
        return "memory"

    def get_conv(self, phone: str) -> dict | None:
        with self._lock:
            raw = self._convs.get(canon_phone(phone))
            return copy.deepcopy(raw) if raw else None

    def save_conv(self, phone: str, payload: dict) -> None:
        with self._lock:
            self._convs[canon_phone(phone)] = copy.deepcopy(payload)

    def claim(self, message_id: str) -> bool:
        with self._lock:
            row = self._messages.get(message_id)
            if row is None or row["status"] == "failed" or (row["status"] == "processing" and _stale(row["started_at"])):
                self._messages[message_id] = {"status": "processing", "started_at": now_iso()}
                return True
            return False

    def finish(self, message_id: str) -> None:
        self._set(message_id, "done")

    def fail(self, message_id: str) -> None:
        self._set(message_id, "failed")

    def _set(self, message_id: str, status: str) -> None:
        if not message_id:
            return
        with self._lock:
            row = self._messages.get(message_id) or {"started_at": now_iso()}
            row["status"] = status
            self._messages[message_id] = row

    def next_bill_number(self) -> int:
        with self._lock:
            self._bill_no += 1
            return self._bill_no


class SqlStore:
    def __init__(self, url: str, backend_name: str) -> None:
        kwargs: dict = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        self.engine = create_engine(url, **kwargs)
        self._session = sessionmaker(bind=self.engine, expire_on_commit=False)
        WaBase.metadata.create_all(self.engine)
        self._backend = backend_name
        self._lock = threading.Lock()

    def backend(self) -> str:
        return self._backend

    def get_conv(self, phone: str) -> dict | None:
        phone = canon_phone(phone)
        with self._session() as db:
            row = db.get(ConversationRow, phone)
            if row is None or not row.payload:
                return None
            return json.loads(row.payload)

    def save_conv(self, phone: str, payload: dict) -> None:
        phone = canon_phone(phone)
        encoded = json.dumps(payload, ensure_ascii=False, default=str)
        with self._session() as db:
            row = db.get(ConversationRow, phone)
            if row is None:
                db.add(ConversationRow(phone=phone, payload=encoded, updated_at=now_iso()))
            else:
                row.payload = encoded
                row.updated_at = now_iso()
            db.commit()

    def claim(self, message_id: str) -> bool:
        if not message_id:
            return False
        with self._lock:
            with self._session() as db:
                row = db.get(MessageRow, message_id)
                if row is None:
                    db.add(MessageRow(message_id=message_id, status="processing", started_at=now_iso()))
                    try:
                        db.commit()
                    except IntegrityError:
                        db.rollback()
                        return False
                    return True
                if row.status == "failed" or (row.status == "processing" and _stale(row.started_at)):
                    row.status = "processing"
                    row.started_at = now_iso()
                    db.commit()
                    return True
                return False

    def finish(self, message_id: str) -> None:
        self._set(message_id, "done")

    def fail(self, message_id: str) -> None:
        self._set(message_id, "failed")

    def _set(self, message_id: str, status: str) -> None:
        if not message_id:
            return
        with self._session() as db:
            row = db.get(MessageRow, message_id)
            if row is None:
                db.add(MessageRow(message_id=message_id, status=status, started_at=now_iso()))
            else:
                row.status = status
            db.commit()

    def next_bill_number(self) -> int:
        with self._lock:
            with self._session() as db:
                row = db.get(MetaRow, "bill_no")
                number = int(row.value) + 1 if row and row.value else 1
                if row is None:
                    db.add(MetaRow(key="bill_no", value=str(number)))
                else:
                    row.value = str(number)
                db.commit()
                return number


def open_store() -> Store:
    mode = state_mode()
    if mode == "postgres":
        url = normalize_db_url(env("DATABASE_URL"))
        return SqlStore(url, "postgres")
    if mode == "memory":
        return MemoryStore()
    path = sqlite_path()
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return SqlStore(f"sqlite:///{path}", "sqlite")
    except Exception:
        log.warning("WhatsApp SQLite store is not writable; using memory (not durable)")
        return MemoryStore()
