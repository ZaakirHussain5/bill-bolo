"""Conversation state per phone number.

Rows live in the same database as the catalogue: Postgres when ``DATABASE_URL``
is set (``app.db.database_url``), otherwise that SQLite file. ``WHATSAPP_STATE=memory``
keeps chats in the process. On Vercel, without ``DATABASE_URL``, the file is
under ``/tmp`` and does not survive a cold start. Nothing here provisions a database.
"""

from __future__ import annotations

import copy
import json
import logging
import threading
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import Integer, String, Text, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.billing import now_iso
from app.whatsapp.config import env
from app.whatsapp.orders import next_state

log = logging.getLogger("billbolo.whatsapp")

# A crashed invocation stops renewing this. Meta retries for days, so a stale
# "processing" row can be claimed again. Longer than the function maxDuration.
_STALE_AFTER = timedelta(seconds=90)


def canon_phone(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


class Store(Protocol):
    def backend(self) -> str: ...

    def get_conv(self, phone: str) -> dict | None: ...

    def save_conv(self, phone: str, payload: dict) -> None: ...

    def claim(self, message_id: str) -> bool: ...

    def finish(self, message_id: str) -> None: ...

    def fail(self, message_id: str) -> None: ...

    def next_bill_number(self) -> int: ...

    def record_order(self, order: dict) -> None: ...

    def set_delivery(self, order_id: str, status: str, error: str = "", wamids: tuple[str, ...] = ()) -> None: ...

    def apply_status(self, wamid: str, status: str, error: str = "") -> str | None: ...

    def list_orders(self, shop: str, limit: int = 50) -> list[dict]: ...

    def save_draft(self, draft: dict) -> None: ...

    def get_draft(self, draft_id: str) -> dict | None: ...

    def list_drafts(self, shop: str, limit: int = 50) -> list[dict]: ...

    def delete_draft(self, draft_id: str) -> bool: ...

    def claim_draft(self, draft_id: str) -> bool: ...

    def purge_test(self, draft_ids: list[str], phones: list[str], bill_numbers: list[int]) -> dict: ...

    def update_draft(self, draft: dict, expect_rev: int | None = None, expect_payload: dict | None = None) -> bool: ...

    def find_open_draft(self, shop: str, phone: str) -> dict | None: ...


class WaBase(DeclarativeBase):
    pass


def _rev_of(payload) -> int:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload) if payload else {}
        except json.JSONDecodeError:
            return 0
    try:
        return int((payload or {}).get("rev") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _same(stored, expect: dict | None) -> bool:
    """Compare a stored payload with the one the caller read."""
    if expect is None:
        return True
    if isinstance(stored, str):
        try:
            stored = json.loads(stored) if stored else {}
        except json.JSONDecodeError:
            stored = {}
    return (stored or {}) == (expect or {})


def _matches(payload, expect_rev: int | None, expect_payload: dict | None) -> bool:
    if expect_rev is not None and _rev_of(payload) != int(expect_rev):
        return False
    return _same(payload, expect_payload)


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


class OrderRow(WaBase):
    """A bill that came in on WhatsApp. Masked sender only; no transcript."""

    __tablename__ = "wa_orders"

    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    shop: Mapped[str] = mapped_column(String(64), default="default", index=True)
    sender_masked: Mapped[str] = mapped_column(String(40), default="")
    kind: Mapped[str] = mapped_column(String(16), default="voice")
    created_at: Mapped[str] = mapped_column(String(40), default="", index=True)
    bill_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    items: Mapped[str] = mapped_column(Text, default="[]")
    unpriced: Mapped[str] = mapped_column(Text, default="[]")
    total: Mapped[str] = mapped_column(String(32), default="0.00")
    customer_name: Mapped[str] = mapped_column(String(160), default="")
    delivery: Mapped[str] = mapped_column(String(16), default="sending")
    delivery_error: Mapped[str] = mapped_column(String(300), default="")
    delivery_at: Mapped[str] = mapped_column(String(40), default="")


class OrderMessageRow(WaBase):
    """Meta message ids of the replies for an order, so status callbacks find it."""

    __tablename__ = "wa_order_messages"

    wamid: Mapped[str] = mapped_column(String(200), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(160), index=True)


class DraftRow(WaBase):
    """A WhatsApp order as it came in, finished or not, so the shop can edit it.

    Holds the full number (to send the bill) and what was heard. Only the
    signed-in orders view reads it; the billing screen never shows it.
    """

    __tablename__ = "wa_drafts"

    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    shop: Mapped[str] = mapped_column(String(64), default="default", index=True)
    phone: Mapped[str] = mapped_column(String(32), default="")
    sender_masked: Mapped[str] = mapped_column(String(40), default="")
    kind: Mapped[str] = mapped_column(String(16), default="voice")
    status: Mapped[str] = mapped_column(String(16), default="needs_info", index=True)
    created_at: Mapped[str] = mapped_column(String(40), default="", index=True)
    updated_at: Mapped[str] = mapped_column(String(40), default="")
    payload: Mapped[str] = mapped_column(Text, default="{}")
    question: Mapped[str] = mapped_column(Text, default="")
    heard: Mapped[str] = mapped_column(Text, default="")
    bill_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total: Mapped[str] = mapped_column(String(32), default="0.00")
    delivery: Mapped[str] = mapped_column(String(16), default="")
    delivery_error: Mapped[str] = mapped_column(String(300), default="")
    delivery_at: Mapped[str] = mapped_column(String(40), default="")


_DRAFT_FIELDS = (
    "shop",
    "phone",
    "sender_masked",
    "kind",
    "status",
    "created_at",
    "updated_at",
    "payload",
    "question",
    "heard",
    "bill_number",
    "total",
    "delivery",
    "delivery_error",
    "delivery_at",
)


def _draft_values(draft: dict) -> dict:
    out = {}
    for key in _DRAFT_FIELDS:
        value = draft.get(key)
        if key == "payload" and not isinstance(value, str):
            value = json.dumps(value or {}, ensure_ascii=False, default=str)
        if value is None and key != "bill_number":
            value = ""
        out[key] = value
    out["shop"] = out.get("shop") or "default"
    out["status"] = out.get("status") or "needs_info"
    out["kind"] = out.get("kind") or "voice"
    out["total"] = out.get("total") or "0.00"
    out["updated_at"] = now_iso()
    out["delivery_error"] = (out.get("delivery_error") or "")[:300]
    out["heard"] = (out.get("heard") or "")[-2000:]
    return out


def _draft_dict(values: dict) -> dict:
    out = dict(values)
    raw = out.get("payload")
    if isinstance(raw, str):
        try:
            out["payload"] = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            out["payload"] = {}
    return out


def _draft_row_dict(row: "DraftRow") -> dict:
    return _draft_dict({"id": row.id, **{key: getattr(row, key) for key in _DRAFT_FIELDS}})


_ORDER_FIELDS = (
    "shop",
    "sender_masked",
    "kind",
    "created_at",
    "bill_number",
    "items",
    "unpriced",
    "total",
    "customer_name",
    "delivery",
    "delivery_error",
    "delivery_at",
)


def _order_values(order: dict) -> dict:
    out = {}
    for key in _ORDER_FIELDS:
        value = order.get(key)
        if key in {"items", "unpriced"} and not isinstance(value, str):
            value = json.dumps(value or [], ensure_ascii=False, default=str)
        if value is None and key != "bill_number":
            value = ""
        out[key] = value
    out["shop"] = out.get("shop") or "default"
    out["delivery"] = out.get("delivery") or "sending"
    out["kind"] = out.get("kind") or "voice"
    out["delivery_error"] = (out.get("delivery_error") or "")[:300]
    return out


def _row_dict(row: OrderRow) -> dict:
    return {"id": row.id, **{key: getattr(row, key) for key in _ORDER_FIELDS}}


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
        self._orders: dict[str, dict] = {}
        self._order_msgs: dict[str, str] = {}
        self._drafts: dict[str, dict] = {}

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

    def record_order(self, order: dict) -> None:
        with self._lock:
            self._orders[str(order["id"])] = {"id": str(order["id"]), **_order_values(order)}

    def set_delivery(self, order_id: str, status: str, error: str = "", wamids: tuple[str, ...] = ()) -> None:
        with self._lock:
            rows = [row for row in (self._orders.get(order_id), self._drafts.get(order_id)) if row is not None]
            if not rows:
                return
            for wamid in wamids:
                if wamid:
                    self._order_msgs[wamid] = order_id
            for row in rows:
                _move(row, status, error)

    def apply_status(self, wamid: str, status: str, error: str = "") -> str | None:
        with self._lock:
            order_id = self._order_msgs.get(wamid)
            rows = [row for row in (self._orders.get(order_id or ""), self._drafts.get(order_id or "")) if row is not None]
            if not rows:
                return None
            for row in rows:
                _move(row, status, error)
            return order_id

    def save_draft(self, draft: dict) -> None:
        with self._lock:
            self._drafts[str(draft["id"])] = {"id": str(draft["id"]), **_draft_values(draft)}

    def get_draft(self, draft_id: str) -> dict | None:
        with self._lock:
            row = self._drafts.get(draft_id)
            return _draft_dict(copy.deepcopy(row)) if row else None

    def list_drafts(self, shop: str, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = [_draft_dict(copy.deepcopy(row)) for row in self._drafts.values() if row.get("shop") == (shop or "default")]
        rows.sort(key=lambda row: (row.get("created_at") or "", row["id"]), reverse=True)
        return rows[: max(1, limit)]

    def delete_draft(self, draft_id: str) -> bool:
        with self._lock:
            return self._drafts.pop(draft_id, None) is not None

    def claim_draft(self, draft_id: str) -> bool:
        """Open -> billing, once. A second Create bill tap gets False."""
        with self._lock:
            row = self._drafts.get(draft_id)
            if row is None or row.get("status") not in {"needs_info", "pending"}:
                return False
            row["status"] = "billing"
            return True

    def update_draft(self, draft: dict, expect_rev: int | None = None, expect_payload: dict | None = None) -> bool:
        """Save only if the stored draft still has the revision / payload the caller read."""
        with self._lock:
            row = self._drafts.get(str(draft["id"]))
            if row is None or not _matches(row.get("payload"), expect_rev, expect_payload):
                return False
            self._drafts[str(draft["id"])] = {"id": str(draft["id"]), **_draft_values(draft)}
            return True

    def find_open_draft(self, shop: str, phone: str) -> dict | None:
        with self._lock:
            rows = [
                _draft_dict(copy.deepcopy(row))
                for row in self._drafts.values()
                if row.get("shop") == (shop or "default") and row.get("phone") == phone and row.get("status") in {"needs_info", "pending"}
            ]
        rows.sort(key=lambda row: (row.get("created_at") or "", row["id"]), reverse=True)
        return rows[0] if rows else None

    def purge_test(self, draft_ids: list[str], phones: list[str], bill_numbers: list[int]) -> dict:
        with self._lock:
            orders = sum(1 for i in draft_ids if self._orders.pop(i, None) is not None)
            drafts = sum(1 for i in draft_ids if self._drafts.pop(i, None) is not None)
            for wamid in [w for w, o in self._order_msgs.items() if o in draft_ids]:
                del self._order_msgs[wamid]
            for phone in phones:
                self._convs.pop(canon_phone(phone), None)
            rewound = False
            if bill_numbers and self._bill_no == max(bill_numbers) and _contiguous(bill_numbers):
                self._bill_no = min(bill_numbers) - 1
                rewound = True
            return {"orders": orders, "drafts": drafts, "rewound": rewound}

    def list_orders(self, shop: str, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = [copy.deepcopy(row) for row in self._orders.values() if row.get("shop") == (shop or "default")]
        rows.sort(key=lambda row: (row.get("created_at") or "", row["id"]), reverse=True)
        return rows[: max(1, limit)]


def _contiguous(numbers: list[int]) -> bool:
    ordered = sorted(set(numbers))
    return bool(ordered) and len(ordered) == len(numbers) and ordered[-1] - ordered[0] == len(ordered) - 1


def _move(row, status: str, error: str) -> None:
    """Advance an order's delivery state on a dict or an OrderRow."""
    get = row.get if isinstance(row, dict) else lambda key, default="": getattr(row, key, default)
    current = get("delivery", "sending") or "sending"
    nxt = next_state(current, status)
    if nxt == current and not (status == "failed" and error):
        return
    values = {"delivery": nxt, "delivery_at": now_iso()}
    if nxt == "failed":
        values["delivery_error"] = (error or get("delivery_error", "") or "")[:300]
    for key, value in values.items():
        if isinstance(row, dict):
            row[key] = value
        else:
            setattr(row, key, value)


class SqlStore:
    """WhatsApp tables on the app's engine. Does not open a second database."""

    def __init__(self, engine) -> None:
        self.engine = engine
        self._session = sessionmaker(bind=engine, expire_on_commit=False)
        WaBase.metadata.create_all(engine)
        self._lock = threading.Lock()

    def backend(self) -> str:
        url = str(self.engine.url)
        if url.startswith("sqlite"):
            return "sqlite"
        return "postgres"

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

    def record_order(self, order: dict) -> None:
        order_id = str(order["id"])
        values = _order_values(order)
        with self._session() as db:
            row = db.get(OrderRow, order_id)
            if row is None:
                db.add(OrderRow(id=order_id, **values))
            else:
                for key, value in values.items():
                    setattr(row, key, value)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()

    def set_delivery(self, order_id: str, status: str, error: str = "", wamids: tuple[str, ...] = ()) -> None:
        with self._session() as db:
            rows = [row for row in (db.get(OrderRow, order_id), db.get(DraftRow, order_id)) if row is not None]
            if not rows:
                return
            for wamid in wamids:
                if wamid and db.get(OrderMessageRow, wamid) is None:
                    db.add(OrderMessageRow(wamid=wamid, order_id=order_id))
            for row in rows:
                _move(row, status, error)
            db.commit()

    def apply_status(self, wamid: str, status: str, error: str = "") -> str | None:
        with self._session() as db:
            link = db.get(OrderMessageRow, wamid)
            if link is None:
                return None
            rows = [row for row in (db.get(OrderRow, link.order_id), db.get(DraftRow, link.order_id)) if row is not None]
            if not rows:
                return None
            for row in rows:
                _move(row, status, error)
            db.commit()
            return link.order_id

    def save_draft(self, draft: dict) -> None:
        draft_id = str(draft["id"])
        values = _draft_values(draft)
        with self._session() as db:
            row = db.get(DraftRow, draft_id)
            if row is None:
                db.add(DraftRow(id=draft_id, **values))
            else:
                for key, value in values.items():
                    setattr(row, key, value)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()

    def get_draft(self, draft_id: str) -> dict | None:
        with self._session() as db:
            row = db.get(DraftRow, draft_id)
            return _draft_row_dict(row) if row is not None else None

    def list_drafts(self, shop: str, limit: int = 50) -> list[dict]:
        with self._session() as db:
            rows = db.scalars(
                select(DraftRow)
                .where(DraftRow.shop == (shop or "default"))
                .order_by(DraftRow.created_at.desc(), DraftRow.id.desc())
                .limit(max(1, limit))
            ).all()
            return [_draft_row_dict(row) for row in rows]

    def delete_draft(self, draft_id: str) -> bool:
        with self._session() as db:
            row = db.get(DraftRow, draft_id)
            if row is None:
                return False
            db.delete(row)
            db.commit()
            return True

    def claim_draft(self, draft_id: str) -> bool:
        """Open -> billing in one UPDATE, so two taps cannot make two bills."""
        with self._session() as db:
            result = db.execute(
                update(DraftRow)
                .where(DraftRow.id == draft_id, DraftRow.status.in_(("needs_info", "pending")))
                .values(status="billing", updated_at=now_iso())
            )
            db.commit()
            return bool(result.rowcount)

    def update_draft(self, draft: dict, expect_rev: int | None = None, expect_payload: dict | None = None) -> bool:
        """Save only if the stored draft still has the revision / payload the caller read.

        One UPDATE guarded by the payload as it was read, so a shop edit and a
        customer message racing each other cannot silently overwrite one another.
        """
        draft_id = str(draft["id"])
        values = _draft_values(draft)
        with self._session() as db:
            row = db.get(DraftRow, draft_id)
            if row is None:
                return False
            stored = row.payload
            if not _matches(stored, expect_rev, expect_payload):
                return False
            result = db.execute(
                update(DraftRow).where(DraftRow.id == draft_id, DraftRow.payload == stored).values(**values)
            )
            db.commit()
            return bool(result.rowcount)

    def find_open_draft(self, shop: str, phone: str) -> dict | None:
        with self._session() as db:
            row = db.scalars(
                select(DraftRow)
                .where(
                    DraftRow.shop == (shop or "default"),
                    DraftRow.phone == phone,
                    DraftRow.status.in_(("needs_info", "pending")),
                )
                .order_by(DraftRow.created_at.desc(), DraftRow.id.desc())
                .limit(1)
            ).first()
            return _draft_row_dict(row) if row is not None else None

    def purge_test(self, draft_ids: list[str], phones: list[str], bill_numbers: list[int]) -> dict:
        """Remove test orders. The bill counter goes back only if no other bill came after them."""
        with self._lock:
            with self._session() as db:
                orders = db.execute(delete(OrderRow).where(OrderRow.id.in_(draft_ids))).rowcount if draft_ids else 0
                drafts = db.execute(delete(DraftRow).where(DraftRow.id.in_(draft_ids))).rowcount if draft_ids else 0
                if draft_ids:
                    db.execute(delete(OrderMessageRow).where(OrderMessageRow.order_id.in_(draft_ids)))
                    db.execute(delete(MessageRow).where(MessageRow.message_id.in_(draft_ids)))
                if phones:
                    db.execute(delete(ConversationRow).where(ConversationRow.phone.in_([canon_phone(p) for p in phones])))
                rewound = False
                row = db.get(MetaRow, "bill_no")
                if row is not None and bill_numbers and _contiguous(bill_numbers) and int(row.value or 0) == max(bill_numbers):
                    row.value = str(min(bill_numbers) - 1)
                    rewound = True
                db.commit()
                return {"orders": orders, "drafts": drafts, "rewound": rewound}

    def list_orders(self, shop: str, limit: int = 50) -> list[dict]:
        with self._session() as db:
            rows = db.scalars(
                select(OrderRow)
                .where(OrderRow.shop == (shop or "default"))
                .order_by(OrderRow.created_at.desc(), OrderRow.id.desc())
                .limit(max(1, limit))
            ).all()
            return [_row_dict(row) for row in rows]


def open_store() -> Store:
    if env("WHATSAPP_STATE").lower() == "memory":
        return MemoryStore()
    from app.db import engine, init_db

    if engine is None:
        init_db()
    from app.db import engine as current

    if current is None:
        log.warning("App database is not ready; WhatsApp chats will stay in memory")
        return MemoryStore()
    try:
        return SqlStore(current)
    except Exception:
        log.warning("WhatsApp tables could not be created; using memory (not durable)")
        return MemoryStore()
