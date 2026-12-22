"""WhatsApp settings. Every value comes from the environment. Nothing is logged."""

from __future__ import annotations

from app.config import app_language, env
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
    """Fallback when a customer's message has no clear language.

    A voice note or text message is answered in the language it was written in.
    ``WHATSAPP_LANGUAGE`` overrides ``APP_LANGUAGE`` only for that fallback,
    and for a short follow-up before any language has been detected.
    """
    return normalize_lang(env("WHATSAPP_LANGUAGE")) or app_language()


def simulator_enabled() -> bool:
    return env("WHATSAPP_SIMULATOR") == "1"


def test_hooks_enabled() -> bool:
    """The signed-in test hook: on with the simulator, or on a Vercel preview. Never in production."""
    if env("VERCEL_ENV") == "production":
        return False
    return simulator_enabled() or env("VERCEL_ENV") == "preview"


def allow_unsigned() -> bool:
    """Local only. Production must set WHATSAPP_APP_SECRET and leave this unset."""
    return env("WHATSAPP_ALLOW_UNSIGNED") == "1"


def process_inline() -> bool:
    """When set, the webhook finishes the bill before it returns 200.

    The default is off: the handler returns 200 first and the work continues
    in a FastAPI background task (Vercel keeps that task alive up to maxDuration).
    """
    return env("WHATSAPP_SYNC") == "1"


def configured() -> bool:
    return bool(access_token() and phone_number_id())


def orders_shop() -> str:
    """Orders belong to the WhatsApp number that received them.

    A request can override this while one shop's webhook is being handled.
    """
    from app.whatsapp.routing import current_order_shop

    return current_order_shop() or phone_number_id() or "default"


def display_number() -> str:
    """The shop's WhatsApp number as customers dial it. Optional, not a secret."""
    return env("WHATSAPP_DISPLAY_NUMBER")


def replies_live() -> bool:
    """Set to 1 once Meta business verification clears and replies reach phones."""
    return env("WHATSAPP_REPLIES_LIVE") == "1"


def orders_viewers() -> set[str]:
    """Optional allowlist of emails for the orders view. Empty means the shared demo shop."""
    raw = env("WHATSAPP_ORDERS_VIEWERS")
    return {part.strip().lower() for part in raw.split(",") if part.strip()}
