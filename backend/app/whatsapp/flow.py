"""Turn one WhatsApp message into replies. No Meta calls live in here."""

from __future__ import annotations

import base64
import logging

from app.db import SessionLocal
from app.i18n import reset_lang, set_lang
from app.whatsapp import copy
from app.whatsapp.audio import prepare_audio
from app.whatsapp.config import shop_lang
from app.whatsapp.machine import new_conversation, step
from app.whatsapp.payloads import text_message, voice_message
from app.whatsapp.store import canon_phone

log = logging.getLogger("billbolo.whatsapp")


def handle_message(message: dict, deps, lang: str) -> None:
    mid = str(message.get("id") or "")
    phone = canon_phone(str(message.get("from") or ""))
    kind = message.get("type") or "?"
    log.info("WhatsApp %s from …%s", kind, phone[-4:] if len(phone) >= 4 else "????")
    try:
        if not phone:
            deps.store.finish(mid)
            return
        try:
            deps.graph.mark_read(mid)
        except Exception:
            log.warning("WhatsApp mark-as-read skipped")
        text = _text_of(message, deps)
        if text is None:
            deps.graph.send_text(phone, copy.send_voice_or_text(lang))
            deps.store.finish(mid)
            return
        if text == "":
            deps.graph.send_text(phone, copy.didnt_hear(lang))
            deps.store.finish(mid)
            return
        conv = deps.store.get_conv(phone) or new_conversation(phone, lang)
        outcome = step(conv, text, lang, deps.store.next_bill_number)
        deps.store.save_conv(phone, conv)
        _send(deps, phone, outcome, lang)
        deps.store.finish(mid)
    except Exception:
        log.exception("WhatsApp message failed")
        if mid:
            deps.store.fail(mid)
        if phone:
            try:
                deps.graph.send_text(phone, copy.went_wrong(lang))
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


def _send(deps, phone: str, outcome, lang: str) -> None:
    for message in outcome.messages:
        if message.kind == "text":
            deps.graph.send_text(phone, message.body)
        elif message.kind == "document":
            try:
                deps.graph.send_document(phone, message.pdf, message.filename, message.caption)
            except Exception:
                log.warning("WhatsApp PDF send failed")
                deps.graph.send_text(phone, copy.pdf_failed(lang))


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
