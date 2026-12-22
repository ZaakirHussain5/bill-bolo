"""Turn one WhatsApp message into replies. No Meta calls live in here."""

from __future__ import annotations

import base64
import copy as _copy
import logging
import re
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
    from app.db import SessionLocal
    from app.channels import shop_id_for_number
    from app.whatsapp.routing import bind_shop, reset_shop

    from app.whatsapp.config import phone_number_id

    incoming = str(message.get("_phone_number_id") or "")
    # Tests and a server with no number configured keep the existing "default" shop key.
    number_id = incoming if phone_number_id() else (phone_number_id() or "default")
    if phone_number_id() and incoming:
        number_id = incoming
    db = SessionLocal()
    try:
        user_id = shop_id_for_number(db, number_id)
    finally:
        db.close()
    if user_id is None:
        log.warning("WhatsApp message for an unlinked number was ignored")
        if mid:
            deps.store.finish(mid)
        return
    tokens = bind_shop(number_id, user_id)
    try:
        _handle_bound(message, deps, lang, mid, phone, kind)
    finally:
        reset_shop(tokens)


def _handle_bound(message: dict, deps, lang: str, mid: str, phone: str, kind: str) -> None:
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
        reply_lang = message_lang(text, prior) if text else prior
        if text is None:
            deps.graph.send_text(phone, copy.send_voice_or_text(reply_lang))
            deps.store.finish(mid)
            return
        if text == "":
            deps.graph.send_text(phone, copy.didnt_hear(reply_lang))
            deps.store.finish(mid)
            return
        conv = existing or new_conversation(phone, reply_lang)
        # One order id per conversation round, so the answers update the same order.
        draft_id = str(conv.get("draft_id") or mid or drafts.new_id())
        edited = _shop_edited_draft(deps, phone, conv.get("draft_id"))
        if edited is not None:
            draft_id = edited["id"]
            _sync_conv_from_draft(conv, edited)
        conv["reply_ctx"] = {
            "text": text,
            "asking": conv.get("phase") == "asking" and bool(conv.get("pending")),
            "pending": _copy.deepcopy(conv.get("pending")),
            "lines": _copy.deepcopy(conv.get("lines") or []),
            "choices": drafts.payload_from_conv(conv)["choices"],
        }
        if edited is not None:
            # The shop is finishing this order on screen. The chat must not bill it on its own.
            conv["hold_bill"] = True
        outcome = step(conv, text, reply_lang, deps.store.next_bill_number)
        conv.pop("hold_bill", None)
        asking = conv.get("phase") == "asking" and bool(conv.get("pending"))
        held = bool(outcome.held)
        if asking:
            conv["draft_id"] = draft_id
        else:
            conv.pop("draft_id", None)
        deps.store.save_conv(phone, conv)
        order_kind = "voice" if kind == "audio" else "text"
        if held and edited is not None:
            conv["draft_id"] = draft_id
            deps.store.save_conv(phone, conv)
            _note(
                drafts.note_customer_reply,
                deps,
                draft=edited,
                text=text,
                conv=conv,
            )
            _send(deps, phone, outcome, reply_lang)
        elif outcome.order:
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


def _shop_edited_draft(deps, phone: str, draft_id) -> dict | None:
    """The open order for this customer, if the shop has edited it on the orders screen."""
    try:
        draft = deps.store.get_draft(str(draft_id)) if draft_id else None
        if draft is None or draft.get("status") not in drafts.OPEN:
            draft = deps.store.find_open_draft(orders_shop(), phone)
        if draft and draft.get("status") in drafts.OPEN and (draft.get("payload") or {}).get("shop_edited"):
            return draft
    except Exception:
        log.warning("WhatsApp draft lookup failed")
    return None


def _sync_conv_from_draft(conv: dict, draft: dict) -> None:
    """Continue the chat from the order as the shop left it, not from the older chat state."""
    payload = draft.get("payload") or {}
    conv["lines"] = _copy.deepcopy(payload.get("lines") or [])
    conv["effects"] = [
        {
            "type": "ambiguous",
            "heard": choice.get("heard") or "",
            "name": choice.get("heard") or "",
            "qty": choice.get("qty") or "1",
            "unit": choice.get("unit") or None,
            "candidates": _copy.deepcopy(choice.get("candidates") or []),
        }
        for choice in payload.get("choices") or []
    ]
    conv["customer"] = dict(payload.get("customer") or {"name": "", "phone": "", "gstin": "", "state": ""})
    conv["discount_kind"] = payload.get("discount_kind") or ""
    conv["discount_value"] = str(payload.get("discount_value") or "0")
    conv["gst_mode"] = payload.get("gst_mode") or "inclusive"
    if payload.get("created"):
        conv["created_at"] = payload["created"]
    pending = conv.get("pending") if conv.get("phase") == "asking" else None
    if pending and not _pending_still_open(pending, payload):
        # The shop already answered this question on screen.
        conv["pending"] = None
        conv["phase"] = "ready"
        pending = None
    if not pending:
        # Whatever the order still lacks is what the customer's next reply answers.
        nxt = _open_question(payload, conv.get("lang") or "en")
        if nxt:
            conv["pending"] = nxt
            conv["phase"] = "asking"
    conv["draft_id"] = draft["id"]


def _pending_still_open(pending: dict, payload: dict) -> bool:
    kind = pending.get("kind")
    if kind == "which":
        heard = str(pending.get("heard") or "").strip().casefold()
        return any(str(c.get("heard") or "").strip().casefold() == heard for c in payload.get("choices") or [])
    if kind == "price":
        name = pending.get("line_name")
        return any(line.get("name") == name and not line.get("unit_price") for line in payload.get("lines") or [])
    if kind in {"need_qty", "need_item", "no_item"}:
        return not payload.get("lines")
    return False


# Plain English words that can stand alone as a message.
_ENGLISH_WORDS = {
    "hello", "hi", "bill", "total", "milk", "soap", "rice", "sugar", "salt", "oil", "bread", "eggs",
    "butter", "tea", "coffee", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
}

_SHORT_ANSWERS = {"skip", "ok", "okay", "yes", "no", "haan", "ha", "nahi", "ji"}


def message_lang(text: str, prior: str) -> str:
    """Language for this message's reply, judged per message.

    Devanagari is Hindi and roman Hindi words are Hinglish. A Latin message with
    no Hindi words ("one soap and one kilo quinoa", "quinoa") is English, even if
    the shop default or the previous message was Hinglish. Only a bare number or
    a one-word answer such as "2", "skip" or "Santoor" keeps the previous language.
    """
    # Ambiguous text comes back as whichever fallback it is given.
    as_en = detect_lang(text, fallback="en")
    as_hi = detect_lang(text, fallback="hi")
    if as_en == as_hi:
        return as_en
    words = re.findall(r"[A-Za-z]+", text or "")
    if len(words) >= 2:
        return "en"
    if len(words) == 1 and words[0].lower() in _ENGLISH_WORDS:
        return "en"
    return prior or "en"


def _open_question(payload: dict, lang: str) -> dict | None:
    choices = payload.get("choices") or []
    if choices:
        choice = choices[0]
        return {
            "kind": "which",
            "question": "",
            "candidates": _copy.deepcopy(choice.get("candidates") or []),
            "qty": choice.get("qty") or "1",
            "unit": choice.get("unit") or None,
            "heard": choice.get("heard") or "",
        }
    for line in payload.get("lines") or []:
        if not line.get("unit_price"):
            return {"kind": "price", "question": "", "line_name": line.get("name")}
    return None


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
            wamids.append(_send_one(deps, phone, message, lang))
        except Exception as exc:
            if _transient(exc):
                try:
                    wamids.append(_send_one(deps, phone, message, lang))
                    continue
                except Exception as retry_exc:
                    exc = retry_exc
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


def _send_one(deps, phone: str, message, lang: str) -> str:
    if message.kind == "text":
        return deps.graph.send_text(phone, message.body) or ""
    if message.kind == "document":
        try:
            return deps.graph.send_document(phone, message.pdf, message.filename, message.caption) or ""
        except Exception as exc:
            log.warning("WhatsApp PDF send failed: %s", _short(exc))
            return deps.graph.send_text(phone, copy.pdf_failed(lang)) or ""
    return ""


def _transient(exc: Exception) -> bool:
    """Retry a send once when Meta or the network failed, not when the bill was refused."""
    if isinstance(exc, GraphError):
        return exc.status >= 500 or exc.status == 429
    name = type(exc).__name__
    return name in {"TimeoutException", "ConnectError", "ReadTimeout", "NetworkError"}


def resend_bill(deps, draft: dict) -> None:
    """Send an already-made bill again. Does not take a new bill number."""
    from app.whatsapp.machine import bill_outcome

    bill = (draft.get("payload") or {}).get("bill") or {}
    if draft.get("status") != "billed" or not bill.get("number"):
        raise ValueError("Only a billed order can be sent again")
    lang = bill.get("lang") or "en"
    outcome = bill_outcome(
        bill["lines"],
        unpriced=list(bill.get("unpriced") or []),
        created=bill.get("created") or draft.get("created_at") or "",
        customer=dict(bill.get("customer") or {}),
        discount_kind=bill.get("discount_kind") or "",
        discount_value=str(bill.get("discount_value") or "0"),
        gst_mode=bill.get("gst_mode") or "inclusive",
        lang=lang,
        number=int(bill["number"]),
    )
    _deliver_order(deps, draft.get("phone") or "", draft["id"], outcome, lang, draft.get("kind") or "voice")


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
        except Exception:
            log.warning("WhatsApp transcription failed, retrying once")
            text = deps.transcribe(data, filename, content_type, db)
        finally:
            db.close()
        return (text or "").strip()
    except Exception:
        log.warning("WhatsApp transcription failed")
        return ""
