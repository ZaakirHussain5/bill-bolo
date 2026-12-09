"""HTTP surface: Meta webhook, a health check, and a gated simulator."""

from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.i18n import normalize_lang
from app.whatsapp.config import (
    allow_unsigned,
    app_secret,
    configured,
    process_inline,
    shop_lang,
    simulator_enabled,
    verify_token,
)
from app.whatsapp.deps import get_deps
from app.whatsapp.flow import process_batch, run_simulation
from app.whatsapp.payloads import iter_messages
from app.whatsapp.signature import signatures_match
from app.whatsapp.store import canon_phone

router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])


class TurnIn(BaseModel):
    type: str = "text"
    text: str = ""
    transcript: str = ""


class SimulateIn(BaseModel):
    phone: str = "919800011122"
    lang: str | None = None
    turns: list[TurnIn] = Field(default_factory=list)


def _tokens_match(got: str, expected: str) -> bool:
    if not expected or len(got) != len(expected):
        return False
    import hmac

    return hmac.compare_digest(got, expected)


@router.get("/webhook")
def verify_webhook(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    """Meta's subscription check. The body is the challenge, not JSON."""
    expected = verify_token()
    if mode != "subscribe" or not challenge or not _tokens_match(token, expected):
        raise HTTPException(403, "verification failed")
    return PlainTextResponse(challenge)


@router.post("/webhook")
async def receive_webhook(request: Request, background: BackgroundTasks):
    """Ack as soon as the signature checks out. The bill runs after the response.

    FastAPI background tasks keep running on Vercel until they finish or hit
    ``maxDuration`` (see vercel.json). The message id is claimed first, so a
    retry while that work is in flight is a no-op. Set ``WHATSAPP_SYNC=1`` to
    finish before returning, for a host that freezes the process on response.
    """
    body = await request.body()
    if len(body) > 3_000_000:
        raise HTTPException(413, "payload too large")
    secret = app_secret()
    if secret:
        if not signatures_match(body, request.headers.get("x-hub-signature-256"), secret):
            raise HTTPException(403, "invalid signature")
    elif not allow_unsigned():
        raise HTTPException(403, "webhook secret is not configured")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, "invalid json") from exc
    if not isinstance(payload, dict):
        raise HTTPException(400, "invalid json")

    deps = get_deps()
    fresh = [message for message in iter_messages(payload) if deps.store.claim(str(message["id"]))]
    if fresh:
        if process_inline():
            process_batch(fresh)
        else:
            background.add_task(process_batch, fresh)
    return {"ok": True}


@router.get("/health")
def health():
    deps = get_deps()
    return {
        "ok": True,
        "state": deps.store.backend(),
        "language": shop_lang(),
        "configured": configured(),
        "simulator": simulator_enabled(),
    }


@router.post("/simulate")
def simulate(body: SimulateIn):
    """Local dry run. Off unless WHATSAPP_SIMULATOR=1. Does not call Meta."""
    if not simulator_enabled():
        raise HTTPException(404, "not found")
    if not body.turns:
        raise HTTPException(400, "turns is required")
    lang = normalize_lang(body.lang) or shop_lang()
    messages = run_simulation(body.phone, lang, [turn.model_dump() for turn in body.turns])
    return {"phone": canon_phone(body.phone), "lang": lang, "messages": messages}
