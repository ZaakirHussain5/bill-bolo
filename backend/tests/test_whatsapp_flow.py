"""Webhook delivery: a fake voice note, a text answer, and no double send."""

import base64
import json

import pytest

from app.db import normalize_database_url
from app.whatsapp.audio import prepare_audio
from app.whatsapp.deps import Deps, set_deps
from app.whatsapp.graph import CaptureGraph
from app.whatsapp.payloads import text_payload, voice_payload
from app.whatsapp.signature import sign
from app.whatsapp.store import MemoryStore, SqlStore, open_store


@pytest.fixture(autouse=True)
def _reset_deps():
    yield
    set_deps(None)


def _install(monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "en")
    monkeypatch.setenv("WHATSAPP_SIMULATOR", "")
    store = MemoryStore()
    graph = CaptureGraph()
    scripts: list[str] = []

    def transcribe(audio, filename, content_type, db):
        assert filename == "voice.ogg"
        assert content_type == "audio/ogg"
        assert audio.startswith(b"OggS")
        return scripts.pop(0)

    set_deps(Deps(store=store, graph=graph, transcribe=transcribe))
    return store, graph, scripts


def _post(client, payload):
    from wa_ready import post_order
    from app.whatsapp.deps import get_deps

    return post_order(client, payload, get_deps().graph)


def _texts(graph):
    return [item["body"] for item in graph.sent if item["type"] == "text"]


def _docs(graph):
    return [item for item in graph.sent if item["type"] == "document"]


def test_voice_note_is_transcribed_and_billed(client, monkeypatch):
    _store, graph, scripts = _install(monkeypatch)
    graph.media["media-1"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    scripts.append("do kilo atta, ek Parle-G, teen Amul doodh")
    response = _post(client, voice_payload("919800011122", "media-1", "wamid.VOICE.1"))
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert any(item["type"] == "read" for item in graph.sent)
    joined = " ".join(_texts(graph))
    assert "₹178.00" in joined
    assert "?" not in joined
    assert len(_docs(graph)) == 1
    assert _docs(graph)[0]["filename"] == "Bill-1.pdf"
    assert _docs(graph)[0]["pdf"].startswith(b"%PDF")

    again = _post(client, voice_payload("919800011122", "media-1", "wamid.VOICE.1"))
    assert again.status_code == 200
    assert len(_docs(graph)) == 1


def test_reply_follows_the_customer_not_the_shop_language(client, monkeypatch):
    """A Hindi note is answered in Hindi even when the shop default is English, and the reverse."""
    _store, graph, scripts = _install(monkeypatch)
    graph.media["media-hi"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    scripts.append("एक किलो क्विनोआ")
    first = _post(client, voice_payload("919811100001", "media-hi", "wamid.HI"))
    assert first.status_code == 200
    asked = " ".join(_texts(graph))
    assert "rate" in asked.lower()

    second = _post(client, text_payload("919811100001", "90", "wamid.HI2"))
    assert second.status_code == 200
    assert any("Total" in text or "178" in text or "90" in text for text in _texts(graph))

    monkeypatch.setenv("WHATSAPP_LANGUAGE", "hi")
    graph.sent.clear()
    english = _post(client, text_payload("919811100002", "two kilo atta", "wamid.EN"))
    assert english.status_code == 200
    bill = " ".join(_texts(graph))
    assert "Total" in bill or "draft" in bill.lower()
    assert "कुल" not in bill

    monkeypatch.setenv("WHATSAPP_LANGUAGE", "en")
    graph.media["media-hg"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    scripts.append("do kilo atta, ek Parle-G")
    graph.sent.clear()
    hinglish = _post(client, voice_payload("919811100003", "media-hg", "wamid.HG"))
    assert hinglish.status_code == 200
    summary = " ".join(_texts(graph))
    assert "Atta" in summary or "Parle" in summary


def test_bad_signature_does_not_send(client, monkeypatch):
    _store, graph, scripts = _install(monkeypatch)
    graph.media["media-1"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    scripts.append("do kilo atta")
    payload = voice_payload("919800011122", "media-1", "wamid.NO")
    body = json.dumps(payload).encode()
    response = client.post(
        "/api/whatsapp/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(body, "nope")},
    )
    assert response.status_code == 403
    assert graph.sent == []


def test_text_answer_after_a_voice_question(client, monkeypatch):
    _store, graph, scripts = _install(monkeypatch)
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "hi")
    graph.media["media-q"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    scripts.append("एक किलो क्विनोआ")
    first = _post(client, voice_payload("919800011122", "media-q", "wamid.Q"))
    assert first.status_code == 200
    assert "rate" in " ".join(_texts(graph)).lower()
    assert _docs(graph) == []

    second = _post(client, text_payload("919800011122", "90", "wamid.A"))
    assert second.status_code == 200
    assert "₹90.00" in _texts(graph)[-1]
    assert len(_docs(graph)) == 1


def test_simulator_endpoint(client, monkeypatch):
    set_deps(None)
    monkeypatch.setenv("WHATSAPP_SIMULATOR", "")
    hidden = client.post(
        "/api/whatsapp/simulate",
        json={"turns": [{"type": "text", "text": "do kilo atta"}]},
    )
    assert hidden.status_code == 404

    monkeypatch.setenv("WHATSAPP_SIMULATOR", "1")
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "en")
    response = client.post(
        "/api/whatsapp/simulate",
        json={
            "phone": "919800011122",
            "lang": "en",
            "turns": [
                {"type": "text", "text": "hi"},
                {"type": "text", "text": "lang_en"},
                {"type": "audio", "transcript": "ek kilo quinoa, do kilo atta"},
                {"type": "text", "text": "skip"},
                {"type": "text", "text": "yes"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    messages = response.json()["messages"]
    joined = " ".join(item.get("body") or "" for item in messages)
    assert "rate" in joined.lower()
    assert messages[-1]["type"] == "document"
    assert "Aashirvaad" in joined
    pdf = base64.b64decode(messages[-1]["pdf_base64"])
    assert pdf.startswith(b"%PDF")


def test_sqlite_store_roundtrip(tmp_path):
    from sqlalchemy import create_engine

    engine = create_engine(
        f"sqlite:///{tmp_path / 'wa.db'}",
        connect_args={"check_same_thread": False},
    )
    store = SqlStore(engine)
    assert store.backend() == "sqlite"
    assert store.claim("wamid.1") is True
    assert store.claim("wamid.1") is False
    store.fail("wamid.1")
    assert store.claim("wamid.1") is True
    store.finish("wamid.1")
    assert store.claim("wamid.1") is False
    store.save_conv("+91 98000 11122", {"phase": "asking", "lines": [{"name": "Atta"}]})
    loaded = store.get_conv("919800011122")
    assert loaded["lines"][0]["name"] == "Atta"
    assert store.next_bill_number() == 1
    assert store.next_bill_number() == 2


def test_chats_share_the_app_database(client, monkeypatch):
    from sqlalchemy import inspect

    from app.db import engine

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("WHATSAPP_STATE", raising=False)
    store = open_store()
    assert store.backend() == "sqlite"
    names = set(inspect(engine).get_table_names())
    assert "bills" in names
    assert "wa_conversations" in names


def test_postgres_url_normalization():
    assert normalize_database_url("postgres://user:pass@db.example/bolo") == "postgresql+psycopg://user:pass@db.example/bolo"
    assert normalize_database_url("postgresql://user:pass@db.example/bolo") == "postgresql+psycopg://user:pass@db.example/bolo"
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@db.example/bolo")
        == "postgresql+psycopg://user:pass@db.example/bolo"
    )


def test_ogg_voice_note_is_not_converted():
    data, name, mime = prepare_audio(b"OggSabc", "audio/ogg; codecs=opus")
    assert data == b"OggSabc"
    assert name == "voice.ogg"
    assert mime == "audio/ogg"


def test_other_audio_uses_ffmpeg(monkeypatch):
    def fake_which(_name):
        return "/usr/bin/ffmpeg"

    def fake_run(cmd, **_kwargs):
        from pathlib import Path

        Path(cmd[-1]).write_bytes(b"RIFFwav")

        class Proc:
            returncode = 0

        return Proc()

    monkeypatch.setattr("app.whatsapp.audio.shutil.which", fake_which)
    monkeypatch.setattr("app.whatsapp.audio.subprocess.run", fake_run)
    data, name, mime = prepare_audio(b"\x00amr", "audio/amr")
    assert data == b"RIFFwav"
    assert name == "voice.wav"
    assert mime == "audio/wav"
