from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    # Null on the original shared catalogue. Those rows stay on the legacy demo shop.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    name_hi: Mapped[str] = mapped_column(String(160), default="")
    aliases: Mapped[str] = mapped_column(Text, default="[]")
    unit: Mapped[str] = mapped_column(String(16))
    price: Mapped[str] = mapped_column(String(32))
    gst_rate: Mapped[str] = mapped_column(String(8))
    category: Mapped[str] = mapped_column(String(32), default="other")
    active: Mapped[int] = mapped_column(Integer, default=1)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    google_sub: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    picture: Mapped[str] = mapped_column(Text, default="")
    plan: Mapped[str] = mapped_column(String(16), default="", server_default="")
    created_at: Mapped[str] = mapped_column(String(40))
    password_hash: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    shop_name: Mapped[str] = mapped_column(String(160), nullable=False, default="", server_default="")
    shop_phone: Mapped[str] = mapped_column(String(20), nullable=False, default="", server_default="")
    onboarded: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    trial_ends_at: Mapped[str] = mapped_column(String(40), nullable=False, default="", server_default="")


class Bill(Base):
    __tablename__ = "bills"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="open")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    customer_name: Mapped[str] = mapped_column(String(160), nullable=False, default="", server_default="")
    customer_phone: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")
    customer_gstin: Mapped[str] = mapped_column(String(15), nullable=False, default="", server_default="")
    customer_state: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")
    discount_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")
    discount_value: Mapped[str] = mapped_column(String(32), nullable=False, default="0", server_default="0")
    gst_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="inclusive", server_default="inclusive")
    tax_split: Mapped[str] = mapped_column(String(16), nullable=False, default="auto", server_default="auto")
    # Empty on a real bill. sample-v1 marks rows the demo seed may replace.
    seed_tag: Mapped[str] = mapped_column(String(32), nullable=False, default="", server_default="")
    lines: Mapped[list[BillLine]] = relationship(
        back_populates="bill",
        cascade="all, delete-orphan",
        order_by="BillLine.position",
        # One extra SELECT ... WHERE bill_id IN (...) per batch of bills, never one per bill.
        # Lazy loading here made /api/bills and /api/customers run ~600 queries on Neon.
        lazy="selectin",
    )


class BillLine(Base):
    __tablename__ = "bill_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(160))
    name_hi: Mapped[str] = mapped_column(String(160), default="")
    qty: Mapped[str] = mapped_column(String(32))
    unit: Mapped[str] = mapped_column(String(16))
    unit_price: Mapped[str] = mapped_column(String(32))
    gst_rate: Mapped[str] = mapped_column(String(8))
    heard: Mapped[str] = mapped_column(Text, default="")
    discount_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")
    discount_value: Mapped[str] = mapped_column(String(32), nullable=False, default="0", server_default="0")
    position: Mapped[int] = mapped_column(Integer, default=0)
    bill: Mapped[Bill] = relationship(back_populates="lines")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


# Columns added after the first schema. create_all covers a new database;
# init_db applies these ALTERs when the table already exists (SQLite on disk, or Postgres).
COLUMN_PATCHES: list[tuple[str, str, str]] = [
    ("bills", "customer_name", "VARCHAR(160) NOT NULL DEFAULT ''"),
    ("bills", "customer_phone", "VARCHAR(16) NOT NULL DEFAULT ''"),
    ("bills", "customer_gstin", "VARCHAR(15) NOT NULL DEFAULT ''"),
    ("bills", "customer_state", "VARCHAR(80) NOT NULL DEFAULT ''"),
    ("bills", "discount_kind", "VARCHAR(16) NOT NULL DEFAULT ''"),
    ("bills", "discount_value", "VARCHAR(32) NOT NULL DEFAULT '0'"),
    ("bills", "gst_mode", "VARCHAR(16) NOT NULL DEFAULT 'inclusive'"),
    ("bills", "tax_split", "VARCHAR(16) NOT NULL DEFAULT 'auto'"),
    ("bill_lines", "discount_kind", "VARCHAR(16) NOT NULL DEFAULT ''"),
    ("bill_lines", "discount_value", "VARCHAR(32) NOT NULL DEFAULT '0'"),
    ("bills", "user_id", "INTEGER"),
    ("bills", "seed_tag", "VARCHAR(32) NOT NULL DEFAULT ''"),
    ("items", "user_id", "INTEGER"),
    ("users", "password_hash", "TEXT NOT NULL DEFAULT ''"),
    ("users", "shop_name", "VARCHAR(160) NOT NULL DEFAULT ''"),
    ("users", "shop_phone", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("users", "onboarded", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "trial_ends_at", "VARCHAR(40) NOT NULL DEFAULT ''"),
]


class ShopChannel(Base):
    """A WhatsApp phone-number id that belongs to one shop."""

    __tablename__ = "shop_channels"

    phone_number_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    display_number: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[str] = mapped_column(String(40), default="")


class IntegrationLink(Base):
    """One shop's connection to an accounting platform. Secrets are stored encrypted."""

    __tablename__ = "integration_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(16), default="connected")
    secret_blob: Mapped[str] = mapped_column(Text, default="")
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[str] = mapped_column(String(40), default="")


class BetaCustomer(Base):
    """A shop owner in the WhatsApp beta. One row per phone."""

    __tablename__ = "beta_customers"

    phone: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    lang: Mapped[str] = mapped_column(String(16), default="")
    joined_at: Mapped[str] = mapped_column(String(40), default="")
    bills_used: Mapped[int] = mapped_column(Integer, default=0)
    free_limit: Mapped[int] = mapped_column(Integer, default=5)
    onboarded: Mapped[int] = mapped_column(Integer, default=0)


class BetaBill(Base):
    """A confirmed WhatsApp bill for one beta customer."""

    __tablename__ = "beta_bills"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(32), index=True)
    number: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40), default="", index=True)
    total: Mapped[str] = mapped_column(String(32), default="0.00")
    customer_name: Mapped[str] = mapped_column(String(160), default="")
    lines_json: Mapped[str] = mapped_column(Text, default="[]")
    bill_json: Mapped[str] = mapped_column(Text, default="{}")


class BetaActivity(Base):
    """Operator log: incoming messages, transcripts, bills, replies, errors."""

    __tablename__ = "beta_activity"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default="", index=True)
    kind: Mapped[str] = mapped_column(String(24), default="")
    detail: Mapped[str] = mapped_column(Text, default="")


class IntegrationPush(Base):
    """A bill already sent to a connected platform, so a retry does not post twice."""

    __tablename__ = "integration_pushes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    source_kind: Mapped[str] = mapped_column(String(16))
    source_id: Mapped[str] = mapped_column(String(160))
    remote_id: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(16), default="ok")
    detail: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[str] = mapped_column(String(40), default="")
