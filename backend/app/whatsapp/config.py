"""WhatsApp settings. Every value comes from the environment. Nothing is logged."""

from __future__ import annotations

from pathlib import Path

from app.config import app_language, database_path, env
from app.i18n import normalize_lang


def verify_token() -> str:
    return env("WHATSAPP_VERIFY_TOKEN")


def app_secret() -> str:
    return env("WHATSAPP_APP_SECRET")


def access_token() -> str:
    return env("WHATSAPP_TOKEN")


def phone_number_id() -> str:
    return env("WHATSAPP_PHONE_NUMBER_ID")


def graph_version() -> str:
    return env("WHATSAPP_GRAPH_VERSION", "v26.0") or "v26.0"


def shop_lang() -> str:
    """Reply language for the bot. WHATSAPP_LANGUAGE overrides APP_LANGUAGE."""
    return normalize_lang(env("WHATSAPP_LANGUAGE")) or app_language()


def simulator_enabled() -> bool:
    return env("WHATSAPP_SIMULATOR") == "1"


def allow_unsigned() -> bool:
    """Local only. Production must set WHATSAPP_APP_SECRET and leave this unset."""
    return env("WHATSAPP_ALLOW_UNSIGNED") == "1"


def process_inline() -> bool:
    """When set, the webhook finishes the bill before it returns 200.

    The default is off: the handler returns 200 first and the work continues
    in a FastAPI background task (Vercel keeps that task alive up to maxDuration).
    """
    return env("WHATSAPP_SYNC") == "1"


def state_mode() -> str:
    """postgres if DATABASE_URL is set, else sqlite, unless WHATSAPP_STATE=memory."""
    if env("DATABASE_URL"):
        return "postgres"
    if env("WHATSAPP_STATE").lower() == "memory":
        return "memory"
    return "sqlite"


def sqlite_path() -> str:
    explicit = env("WHATSAPP_DB_PATH")
    if explicit:
        return explicit
    parent = Path(database_path()).parent
    if str(parent) not in {"", "."}:
        return str(parent / "whatsapp.db")
    return "data/whatsapp.db"


def configured() -> bool:
    return bool(access_token() and phone_number_id())
