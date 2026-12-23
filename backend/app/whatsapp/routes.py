"""HTTP surface: Meta webhook, a health check, and a gated simulator."""

from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db

from app.i18n import normalize_lang
from app.whatsapp.config import (
    allow_unsigned,
    app_secret,
    configured,
    display_number,
    orders_shop,
    orders_viewers,
    process_inline,
    replies_live,
    shop_lang,
    simulator_enabled,
    test_hooks_enabled,
    verify_token,
)
from app.whatsapp.deps import get_deps
from app.whatsapp.flow import apply_statuses, process_batch, run_simulation
from app.whatsapp import drafts
from app.whatsapp.graph import UnconfiguredGraph
from app.whatsapp.payloads import iter_messages, iter_statuses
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
    statuses = iter_statuses(payload)
    if statuses:
        # Small row updates. Done before the 200 so the orders view sees them on its next poll.
        apply_statuses(statuses, deps)
    return {"ok": True}


@router.get("/health")
def health():
    deps = get_deps()
    return {
        "ok": True,
        "state": deps.store.backend(),
        "durable": deps.store.backend() == "postgres",
        "language": shop_lang(),
        "configured": configured(),
        "simulator": simulator_enabled(),
    }


def _viewer(db: Session) -> None:
    """Signed in, and on WHATSAPP_ORDERS_VIEWERS when that is set."""
    from app.billing import acting_user_id
    from app.models import User

    user_id = acting_user_id(db)
    if user_id is None:
        raise HTTPException(401, "Sign in to see WhatsApp orders")
    viewers = orders_viewers()
    if viewers:
        user = db.get(User, user_id)
        if user is None or (user.email or "").lower() not in viewers:
            raise HTTPException(403, "WhatsApp orders are limited to the shop owner")
    from app.channels import order_keys_for_shop

    # Release this read transaction; the store reads on its own connection.
    db.rollback()


@router.get("/orders")
def list_orders(
    response: Response,
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """WhatsApp orders for this shop: open ones (needs info or ready) first, then bills.

    The automatic demo session can read them. WHATSAPP_ORDERS_VIEWERS narrows
    that to a list of emails. Senders are masked. Orders are scoped by
    WHATSAPP_PHONE_NUMBER_ID.
    """
    _viewer(db)
    deps = get_deps()
    backend = deps.store.backend()
    response.headers["Cache-Control"] = "no-store"
    from app.billing import acting_user_id
    from app.channels import order_keys_for_shop

    orders = []
    seen = set()
    for key in order_keys_for_shop(db, acting_user_id(db)):
        for order in drafts.merged_orders(deps.store, key, limit):
            if order.get("id") in seen:
                continue
            seen.add(order.get("id"))
            orders.append(order)
    orders = orders[:limit]
    return {
        "orders": orders,
        "storage": backend,
        "durable": backend == "postgres",
        "replies_live": replies_live(),
        "number": display_number(),
    }


class LineEditIn(BaseModel):
    qty: str | None = None
    unit: str | None = None
    unit_price: str | None = None
    gst_rate: str | None = None


class AddItemIn(BaseModel):
    item_id: int
    qty: str | None = None


class ChooseIn(BaseModel):
    item_id: int


def _open_draft(order_id: str, db: Session | None = None) -> dict:
    draft = get_deps().store.get_draft(order_id)
    allowed = {orders_shop()}
    if db is not None:
        from app.billing import acting_user_id
        from app.channels import order_keys_for_shop

        allowed.update(order_keys_for_shop(db, acting_user_id(db)))
    if draft is None or draft.get("shop") not in allowed:
        raise HTTPException(404, "Order not found")
    if draft.get("status") not in drafts.OPEN:
        raise HTTPException(409, "This order is already billed")
    return draft


def _seen_rev(header: str | None) -> int | None:
    """The revision the screen last saw, sent as X-WA-Rev. Missing means no check."""
    if header is None or not str(header).strip():
        return None
    try:
        return int(str(header).strip())
    except ValueError:
        raise HTTPException(400, "Bad revision") from None


def _check_rev(draft: dict, header: str | None) -> dict:
    seen = _seen_rev(header)
    payload = draft.get("payload") or {}
    if seen is not None and seen != drafts._rev(payload):
        raise _stale(draft)
    return payload


def _stale(draft: dict) -> HTTPException:
    fresh = get_deps().store.get_draft(draft["id"]) or draft
    return HTTPException(
        409,
        {"message": drafts.STALE_MESSAGE, "code": "stale", "order": drafts.public_draft(fresh) if fresh.get("status") in drafts.OPEN else None},
    )


def _edited(draft: dict, change, header: str | None = None) -> dict:
    seen = _check_rev(draft, header)
    try:
        payload = change(draft.get("payload") or {})
        saved = drafts.save_edit(get_deps(), draft, payload, seen=seen)
    except drafts.StaleDraft:
        raise _stale(draft) from None
    except drafts.DraftError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"order": drafts.public_draft(saved)}


def _item(db: Session, item_id: int):
    from app.models import Item

    from app.billing import acting_user_id
    from app.catalogue import owns_item

    item = db.get(Item, item_id)
    if not owns_item(db, item, acting_user_id(db)):
        db.rollback()
        return None
    db.rollback()
    return item


@router.patch("/orders/{order_id:path}/lines/{index}")
def edit_line(order_id: str, index: int, body: LineEditIn, db: Session = Depends(get_db), x_wa_rev: str | None = Header(None)):
    _viewer(db)
    draft = _open_draft(order_id, db)
    return _edited(draft, lambda payload: drafts.edit_line(payload, index, body.model_dump()), x_wa_rev)


@router.delete("/orders/{order_id:path}/lines/{index}")
def remove_line(order_id: str, index: int, db: Session = Depends(get_db), x_wa_rev: str | None = Header(None)):
    _viewer(db)
    draft = _open_draft(order_id, db)
    return _edited(draft, lambda payload: drafts.remove_line(payload, index), x_wa_rev)


@router.post("/orders/{order_id:path}/lines")
def add_line(order_id: str, body: AddItemIn, db: Session = Depends(get_db), x_wa_rev: str | None = Header(None)):
    _viewer(db)
    item = _item(db, body.item_id)
    draft = _open_draft(order_id, db)
    return _edited(draft, lambda payload: drafts.add_item(payload, item, body.qty), x_wa_rev)


@router.post("/orders/{order_id:path}/choices/{index}")
def choose(order_id: str, index: int, body: ChooseIn, db: Session = Depends(get_db), x_wa_rev: str | None = Header(None)):
    _viewer(db)
    item = _item(db, body.item_id)
    draft = _open_draft(order_id, db)
    return _edited(draft, lambda payload: drafts.choose(payload, index, item), x_wa_rev)


@router.delete("/orders/{order_id:path}/choices/{index}")
def drop_choice(order_id: str, index: int, db: Session = Depends(get_db), x_wa_rev: str | None = Header(None)):
    _viewer(db)
    draft = _open_draft(order_id, db)
    return _edited(draft, lambda payload: drafts.drop_choice(payload, index), x_wa_rev)


class DetailsIn(BaseModel):
    customer_name: str | None = Field(None, max_length=200)
    discount_kind: str | None = Field(None, max_length=16)
    discount_value: str | None = Field(None, max_length=16)


@router.patch("/orders/{order_id:path}/details")
def edit_details(order_id: str, body: DetailsIn, db: Session = Depends(get_db), x_wa_rev: str | None = Header(None)):
    """Customer name and bill discount on an open WhatsApp order."""
    _viewer(db)
    draft = _open_draft(order_id, db)
    return _edited(draft, lambda payload: drafts.set_details(payload, body.model_dump()), x_wa_rev)


@router.post("/orders/{order_id:path}/finish")
def finish_order(order_id: str, db: Session = Depends(get_db), x_wa_rev: str | None = Header(None)):
    """Make the bill and try the WhatsApp reply. A failed reply is shown on the order."""
    _viewer(db)
    draft = _open_draft(order_id, db)
    _check_rev(draft, x_wa_rev)
    deps = get_deps()
    graph = UnconfiguredGraph() if drafts.is_test_phone(draft.get("phone") or "") else None
    try:
        drafts.finish(deps, draft, graph=graph)
    except drafts.DraftError as exc:
        raise HTTPException(409 if "already" in str(exc) else 400, str(exc)) from None
    row = next((o for o in deps.store.list_orders(orders_shop(), 100) if o["id"] == order_id), None)
    if row is None:
        raise HTTPException(500, "The bill was made but could not be read back")
    return {"order": drafts.public_billed(row, deps.store.get_draft(order_id))}


@router.post("/orders/{order_id:path}/resend")
def resend_order(order_id: str, db: Session = Depends(get_db)):
    """Send a billed order again after a failed WhatsApp reply. The bill number stays the same."""
    _viewer(db)
    draft = get_deps().store.get_draft(order_id)
    from app.billing import acting_user_id
    from app.channels import order_keys_for_shop

    if draft is None or draft.get("shop") not in set(order_keys_for_shop(db, acting_user_id(db))) | {orders_shop()}:
        raise HTTPException(404, "Order not found")
    if draft.get("status") != "billed":
        raise HTTPException(409, "Bill this order before sending it again")
    from app.whatsapp.flow import resend_bill

    try:
        resend_bill(get_deps(), draft)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    row = next((o for o in get_deps().store.list_orders(draft.get("shop") or orders_shop(), 100) if o["id"] == order_id), None)
    if row is None:
        raise HTTPException(500, "The bill was sent but could not be read back")
    return {"order": drafts.public_billed(row, get_deps().store.get_draft(order_id))}


@router.post("/orders/{order_id:path}/discard")
def discard_order(order_id: str, db: Session = Depends(get_db)):
    _viewer(db)
    draft = _open_draft(order_id, db)
    try:
        drafts.discard(get_deps(), draft)
    except drafts.DraftError as exc:
        raise HTTPException(409, str(exc)) from None
    return {"ok": True, "id": order_id}


@router.get("/orders/{order_id:path}/pdf")
def order_pdf(order_id: str, db: Session = Depends(get_db)):
    _viewer(db)
    draft = get_deps().store.get_draft(order_id)
    from app.billing import acting_user_id
    from app.channels import order_keys_for_shop

    allowed = set(order_keys_for_shop(db, acting_user_id(db))) | {orders_shop()}
    if draft is None or draft.get("shop") not in allowed or draft.get("status") != "billed":
        raise HTTPException(404, "Bill not found")
    built = drafts.rebuild_pdf(draft)
    if built is None:
        raise HTTPException(404, "Bill not found")
    pdf, filename = built
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "no-store"},
    )


class TestIncomingIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    phone: str = "15550100001"


@router.post("/test/incoming")
def test_incoming(body: TestIncomingIn, db: Session = Depends(get_db)):
    """Preview and local testing only: play a text order through the real handler.

    404 in production. Signed-in only. Replies are captured, never sent, and the
    sender must be a fictional 1-555-01xx number.
    """
    if not test_hooks_enabled():
        raise HTTPException(404, "not found")
    _viewer(db)
    phone = canon_phone(body.phone)
    if not drafts.is_test_phone(phone):
        raise HTTPException(400, "Use a fictional 1555010xxxx number")
    from app.i18n import reset_lang, set_lang
    from app.whatsapp.deps import Deps
    from app.whatsapp.flow import handle_message, public_messages
    from app.whatsapp.graph import CaptureGraph, GraphError
    from app.whatsapp.payloads import text_message

    class TestGraph(CaptureGraph):
        """Keeps the reply for the response, then reports it as not sent, which is the truth."""

        def send_text(self, to, body):
            super().send_text(to, body)
            raise GraphError("Test order: replies are not sent")

        def send_document(self, to, data, filename, caption):
            super().send_document(to, data, filename, caption)
            raise GraphError("Test order: replies are not sent")

    deps = get_deps()
    graph = TestGraph()
    local = Deps(store=deps.store, graph=graph, transcribe=deps.transcribe)
    mid = f"wamid.test.{drafts.new_id()}"
    lang = shop_lang()
    token = set_lang(lang)
    try:
        handle_message(text_message(phone, body.text, mid), local, lang)
    finally:
        reset_lang(token)
    replies = [{"type": m["type"], "body": m.get("body") or m.get("caption") or ""} for m in public_messages(graph.sent)]
    return {"message_id": mid, "replies": replies}


@router.post("/test/cleanup")
def test_cleanup(db: Session = Depends(get_db)):
    """Preview and local testing only: delete every order from a fictional 1-555-01xx number.

    The WhatsApp bill counter is wound back only when no other bill came after them.
    """
    if not test_hooks_enabled():
        raise HTTPException(404, "not found")
    _viewer(db)
    store = get_deps().store
    tests = [d for d in store.list_drafts(orders_shop(), 500) if drafts.is_test_phone(d.get("phone") or "")]
    ids = [d["id"] for d in tests]
    phones = sorted({d.get("phone") or "" for d in tests if d.get("phone")})
    numbers = [int(d["bill_number"]) for d in tests if d.get("bill_number")]
    return {"found": len(ids), "bill_numbers": sorted(numbers), **store.purge_test(ids, phones, numbers)}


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
