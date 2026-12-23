"""Environment. Empty keys stay on the browser mic and the rule parser."""

from __future__ import annotations

import os


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def stt_provider() -> str:
    """sarvam | openai | browser. Default browser when no key is set."""
    choice = env("STT_PROVIDER").lower()
    sarvam = env("SARVAM_API_KEY")
    openai = env("OPENAI_API_KEY")
    if choice == "sarvam" and sarvam:
        return "sarvam"
    if choice == "openai" and openai:
        return "openai"
    if choice == "browser":
        return "browser"
    if choice in ("sarvam", "openai"):
        # Explicit provider without its key: keep the zero-key path working.
        return "browser"
    if not choice:
        if openai:
            return "openai"
        if sarvam:
            return "sarvam"
        return "browser"
    return "browser"


def llm_provider() -> str:
    """openai | groq | rules. Rules unless provider and its key are both set."""
    choice = env("LLM_PROVIDER").lower()
    if choice == "openai" and env("OPENAI_API_KEY"):
        return "openai"
    if choice == "groq" and env("GROQ_API_KEY"):
        return "groq"
    return "rules"


def data_chat_model() -> str:
    """Small model for Talk to your data. Separate from the billing parser."""
    return env("DATA_CHAT_MODEL") or "gpt-6-luna"


def demo_reports_enabled() -> bool:
    """Sample bills for the shared shop. DEMO_REPORTS=0 keeps tests empty."""
    return env("DEMO_REPORTS", "1") != "0"


def llm_model() -> str:
    override = env("LLM_MODEL")
    if override:
        return override
    if llm_provider() == "groq":
        return "llama-3.3-70b-versatile"
    return "gpt-4.1-mini"


def stt_model() -> str:
    override = env("STT_MODEL")
    if override:
        return override
    if stt_provider() == "sarvam":
        return "saaras:v4"
    return "gpt-transcribe"


def upi_vpa() -> str:
    return env("UPI_VPA", "billbolo@upi") or "billbolo@upi"


def upi_payee() -> str:
    return env("UPI_PAYEE_NAME", "Bill Bolo") or "Bill Bolo"


def database_path() -> str:
    return env("DATABASE_PATH", "data/billbolo.db") or "data/billbolo.db"


def static_dir() -> str:
    return env("STATIC_DIR")


def app_language() -> str:
    """en | hinglish | hi. Default English."""
    from app.i18n import normalize_lang

    return normalize_lang(env("APP_LANGUAGE")) or "en"


def public_config() -> dict:
    stt = stt_provider()
    llm = llm_provider()
    return {
        "stt_provider": stt,
        "llm_provider": llm,
        "upi_vpa": upi_vpa(),
        "upi_payee": upi_payee(),
        "keys_required": False,
        "language": app_language(),
        "languages": ["en", "hinglish", "hi"],
        "product_name": __import__("app.brand", fromlist=["PRODUCT_NAME"]).PRODUCT_NAME,
        "sign_in_required": True,
    }
