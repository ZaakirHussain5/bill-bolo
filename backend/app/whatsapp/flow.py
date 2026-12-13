"""Turn one WhatsApp message into replies. No Meta calls live in here."""

from __future__ import annotations

import base64
import logging
import uuid

from app.db import SessionLocal
from app.i18n import reset_lang, set_lang
from app.langdetect import detect_lang
from app.whatsapp import copy, drafts
from app.whatsapp.audio import prepare_audio
from app.whatsapp.config import orders_shop, shop_lang
from app.whatsapp.graph import GraphError
from app.whatsapp.machine import new_conversation, step
from app.whatsapp.orders import mask_phone
from app.whatsapp.payloads import text_message, voice_message
from app.whatsapp.store import canon_phone

log = logging.getLogger("billbolo.whatsapp")


def handle_message(message: dict, deps, lang: str) -> None:
    mid = str(message.get("id") or "")
    phone = canon_phone(str(message.get("from") or ""))
    kind = message.get("type") or "?"
    log.info("WhatsApp %s from …%s", kind, phone[-4:] if len(phone) >= 4 else "????")
    # ``lang`` is only the fallback. The customer's words pick the reply.
    reply_lang = lang
    try:
        if not phone:
            deps.store.finish(mid)
            return
        try:
            deps.graph.mark_read(mid)
        except Exception:
            log.warning("WhatsApp mark-as-read skipped")
        text = _text_of(message, deps)
        existing = deps.store.get_conv(phone)
        prior = str((existing or {}).get("lang") or lang)
        # A bare "90" or "skip" keeps the language of the previous message.
        reply_lang = detect_lang(text, fallback=prior) if text else prior
        if text is None:
            deps.graph.send_text(phone, copy.send_voice_or_text(reply_lang))
            deps.store.finish(mid)
            return
        if text == "":
            deps.graph.send_text(phone, copy.didnt_hear(reply_lang))
            deps.store.finish(mid)
            return
        conv = existing or new_conversation(phone, reply_lang)
        outcome = step(conv, text, reply_lang, deps.store.next_bill_number)
        # One order id per conversation round, so the answers update the same order.
        draft_id = str(conv.get("draft_id") or mid or drafts.new_id())
        asking = conv.get("phase") == "asking" and bool(conv.get("pending"))
        if asking:
            conv["draft_id"] = draft_id
        else:
            conv.pop("draft_id", None)
        deps.store.save_conv(phone, conv)
        order_kind = "voice" if kind == "audio" else "text"
        if outcome.order:
            _note(drafts.note_billed, deps, draft_id=draft_id, phone=phone, kind=order_kind, text=text, outcome=outcome)
            _deliver_order(deps, phone, draft_id, outcome, reply_lang, order_kind)
        elif asking:
            question = str((conv.get("pending") or {}).get("question") or "")
            _note(drafts.note_question, deps, draft_id=draft_id, phone=phone, kind=order_kind, text=text, conv=conv, question=question)
            wamids, error = _send(deps, phone, outcome, reply_lang, collect=True)
            try:
                deps.store.set_delivery(draft_id, "failed" if error else "accepted", error, tuple(w for w in wamids if w))
            except Exception:
                log.exception("WhatsApp question delivery state could not be saved")
        else:
            _send(deps, phone, outcome, reply_lang)
        deps.store.finish(mid)
    except Exception:
        log.exception("WhatsApp message failed")
        if mid:
            deps.store.fail(mid)
        if phone:
            try:
                deps.graph.send_text(phone, copy.went_wrong(reply_lang))
            except Exception:
                log.warning("WhatsApp error reply failed")


def process_batch(messages: list[dict]) -> None:
    """Background entry. Reads deps at run time so tests can install a capture client."""
    from app.whatsapp.deps import get_deps

    deps = get_deps()
    lang = shop_lang()
    token = set_lang(lang)
    try:
        for message in messages:
            handle_message(message, deps, lang)
    finally:
        reset_lang(token)


def run_simulation(phone: str, lang: str, turns: list[dict]) -> list[dict]:
    """Play scripted turns through the real handler. Nothing is sent to Meta."""
    from app.whatsapp.deps import Deps
    from app.whatsapp.graph import CaptureGraph
    from app.whatsapp.store import MemoryStore

    store = MemoryStore()
    graph = CaptureGraph()
    queue: list[str] = []

    def transcribe(audio: bytes, filename: str, content_type: str | None, db) -> str:
        if not audio.startswith(b"OggS"):
            raise RuntimeError("simulator expected an ogg voice note")
        if not queue:
            return ""
        return queue.pop(0)

    deps = Deps(store=store, graph=graph, transcribe=transcribe)
    token = set_lang(lang)
    try:
        for index, turn in enumerate(turns, start=1):
            if turn.get("type") == "audio":
                media_id = f"sim-{index}"
                graph.media[media_id] = (b"OggS" + b"\x00" * 16, "audio/ogg; codecs=opus")
                queue.append(turn.get("transcript") or turn.get("text") or "")
                message = voice_message(phone, media_id, f"wamid.sim.{index}")
            else:
                message = text_message(phone, turn.get("text") or "", f"wamid.sim.{index}")
            handle_message(message, deps, lang)
    finally:
        reset_lang(token)
    return public_messages(graph.sent)


def public_messages(sent: list[dict]) -> list[dict]:
    out = []
    for item in sent:
        if item["type"] == "text":
            out.append({"type": "text", "to": item["to"], "body": item["body"]})
        elif item["type"] == "document":
            pdf = item["pdf"]
            out.append(
                {
                    "type": "document",
                    "to": item["to"],
                    "filename": item["filename"],
                    "caption": item["caption"],
                    "pdf_base64": base64.b64encode(pdf).decode("ascii"),
                }
            )
    return out


def _deliver_order(deps, phone: str, mid: str, outcome, lang: str, kind: str = "voice") -> None:
    """Save the bill for the orders view, then send it and record what Meta said.

    The order is saved first so the web view shows it even if the reply fails.
    A failed send is recorded on the order and not retried: a retry would bill twice.
    """
    order_id = mid or f"wa-{uuid.uuid4().hex}"
    order = {
        **(outcome.order or {}),
        "id": order_id,
        "shop": orders_shop(),
        "sender_masked": mask_phone(phone),
        "kind": kind,
        "delivery": "sending",
    }
    try:
        deps.store.record_order(order)
    except Exception:
        log.exception("WhatsApp order could not be saved")
    wamids: list[str] = []
    error = ""
    for message in outcome.messages:
        try:
            if message.kind == "text":
                wamids.append(deps.graph.send_text(phone, message.body) or "")
            elif message.kind == "document":
                try:
                    wamids.append(deps.graph.send_document(phone, message.pdf, message.filename, message.caption) or "")
                except Exception as exc:
                    log.warning("WhatsApp PDF send failed: %s", _short(exc))
                    wamids.append(deps.graph.send_text(phone, copy.pdf_failed(lang)) or "")
        except Exception as exc:
            error = _short(exc)
            break
    status = "failed" if error else "accepted"
    if error:
        log.warning("WhatsApp bill #%s reply failed: %s", outcome.bill_number, error)
    else:
        log.info("WhatsApp bill #%s reply accepted by Meta ids=%s", outcome.bill_number, ",".join(w for w in wamids if w) or "?")
    try:
        deps.store.set_delivery(order_id, status, error, tuple(w for w in wamids if w))
    except Exception:
        log.exception("WhatsApp order delivery state could not be saved")


def _short(exc: Exception) -> str:
    if isinstance(exc, GraphError):
        return exc.short()
    return f"{type(exc).__name__}"[:300]


def apply_statuses(statuses: list[dict], deps) -> None:
    """Meta's delivery reports (sent / delivered / read / failed) for our replies."""
    for status in statuses:
        wamid = str(status.get("id") or "")
        state = str(status.get("status") or "")
        errors = status.get("errors") or []
        detail = ""
        if errors and isinstance(errors[0], dict):
            first = errors[0]
            data = first.get("error_data") if isinstance(first.get("error_data"), dict) else {}
            text = first.get("title") or first.get("message") or (data or {}).get("details") or ""
            detail = f"Meta error {first.get('code') or '?'}: {text}".strip()[:300]
        if detail:
            log.warning("WhatsApp status %s id=%s %s", state, wamid or "?", detail)
        else:
            log.info("WhatsApp status %s id=%s", state, wamid or "?")
        if not wamid or not state:
            continue
        try:
            deps.store.apply_status(wamid, state, detail)
        except Exception:
            log.exception("WhatsApp status could not be saved")


def _send(deps, phone: str, outcome, lang: str, collect: bool = False):
    """Send the replies. With collect, a send error is returned instead of raised."""
    wamids: list[str] = []
    try:
        for message in outcome.messages:
            if message.kind == "text":
                wamids.append(deps.graph.send_text(phone, message.body) or "")
            elif message.kind == "document":
                try:
                    wamids.append(deps.graph.send_document(phone, message.pdf, message.filename, message.caption) or "")
                except Exception:
                    log.warning("WhatsApp PDF send failed")
                    wamids.append(deps.graph.send_text(phone, copy.pdf_failed(lang)) or "")
    except Exception as exc:
        if not collect:
            raise
        error = _short(exc)
        log.warning("WhatsApp question reply failed: %s", error)
        return wamids, error
    return wamids, ""


def _note(fn, deps, **kwargs) -> None:
    """Keep the order for the editor. A storage hiccup must not stop the reply."""
    try:
        fn(deps, shop=orders_shop(), **kwargs)
    except Exception:
        log.exception("WhatsApp order draft could not be saved")


def _text_of(message: dict, deps) -> str | None:
    kind = message.get("type")
    if kind == "text":
        return ((message.get("text") or {}).get("body") or "").strip()
    if kind == "interactive":
        reply = (message.get("interactive") or {}).get("button_reply") or {}
        return (reply.get("title") or reply.get("id") or "").strip()
    if kind == "button":
        return ((message.get("button") or {}).get("text") or "").strip()
    if kind == "audio":
        return _transcribe(message, deps)
    return None


def _transcribe(message: dict, deps) -> str:
    audio = message.get("audio") or {}
    media_id = audio.get("id")
    if not media_id:
        return ""
    try:
        data, mime = deps.graph.download_media(str(media_id))
        if not mime or mime == "application/octet-stream":
            mime = audio.get("mime_type") or mime
        data, filename, content_type = prepare_audio(data, mime)
        db = SessionLocal()
        try:
            text = deps.transcribe(data, filename, content_type, db)
        finally:
            db.close()
        return (text or "").strip()
    except Exception:
        log.warning("WhatsApp transcription failed")
        return ""
