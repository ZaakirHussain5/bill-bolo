"""WhatsApp orders: saved for the web view, delivery state from Meta, masked senders."""

import json
import logging

import httpx
import pytest
from sqlalchemy import create_engine

from app.whatsapp.deps import Deps, set_deps
from app.whatsapp.graph import CaptureGraph, GraphError, WhatsAppGraph, redact
from app.whatsapp.orders import mask_phone, next_state
from app.whatsapp.payloads import status_payload, text_payload, voice_payload
from app.whatsapp.signature import sign
from app.whatsapp.store import MemoryStore, SqlStore

SPOKEN = "do kilo atta, ek Parle-G, teen Amul doodh"


@pytest.fixture(autouse=True)
def _reset_deps():
    yield
    set_deps(None)


def _install(monkeypatch, graph=None, store=None):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "en")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setenv("WHATSAPP_ORDERS_VIEWERS", "")
    store = store or MemoryStore()
    graph = graph or CaptureGraph()
    scripts: list[str] = []

    def transcribe(audio, filename, content_type, db):
        return scripts.pop(0)

    set_deps(Deps(store=store, graph=graph, transcribe=transcribe))
    return store, graph, scripts


def _post(client, payload):
    from wa_ready import post_order
    from app.whatsapp.deps import get_deps

    return post_order(client, payload, get_deps().graph)


def _voice_order(client, monkeypatch, **kwargs):
    store, graph, scripts = _install(monkeypatch, **kwargs)
    graph_media = getattr(graph, "media", None)
    if graph_media is not None:
        graph_media["media-1"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    scripts.append(SPOKEN)
    assert _post(client, voice_payload("919845725232", "media-1", "wamid.IN.1")).status_code == 200
    return store, graph


def test_mask_phone():
    assert mask_phone("919845725232") == "+91 98••• ••232"
    assert mask_phone("+91 98457 25232") == "+91 98••• ••232"
    assert mask_phone("15551560713") == "+1 55••• ••713"
    assert mask_phone("9845725232") == "98••• ••232"
    assert mask_phone("") == "Unknown sender"


def test_voice_note_saves_an_order_with_meta_accepted(client, monkeypatch):
    store, graph = _voice_order(client, monkeypatch)
    rows = store.list_orders("default")
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == "wamid.IN.1"
    assert row["sender_masked"] == "+91 98••• ••232"
    assert row["total"] == "178.00"
    assert row["delivery"] == "accepted"
    assert row["kind"] == "voice"
    items = json.loads(row["items"])
    assert [item["name"] for item in items][:1]
    assert all(set(item) == {"name", "name_hi", "qty", "unit", "unit_price", "amount"} for item in items)
    # The transcript and the full number are never stored.
    raw = json.dumps(row, ensure_ascii=False)
    assert SPOKEN not in raw and "Parle-G," not in raw
    assert "919845725232" not in raw


def test_orders_endpoint_lists_newest_first_for_the_demo_session(client, monkeypatch):
    store, graph = _voice_order(client, monkeypatch)
    graph.media["media-2"] = (b"OggSvoice-2", "audio/ogg; codecs=opus")

    response = client.get("/api/whatsapp/orders")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["replies_live"] is False
    assert body["storage"] == "memory"
    assert body["durable"] is False
    order = body["orders"][0]
    assert order["source"] == "whatsapp"
    assert order["kind"] == "voice"
    assert order["sender"] == "+91 98••• ••232"
    assert order["total"] == "178.00"
    assert order["delivery"]["status"] == "accepted"
    assert "heard" not in json.dumps(order)
    assert SPOKEN not in json.dumps(order, ensure_ascii=False)

    later = {**store.list_orders("default")[0], "id": "wamid.IN.2", "created_at": "2099-01-01T10:00:00+05:30"}
    store.record_order(later)
    ids = [row["id"] for row in client.get("/api/whatsapp/orders").json()["orders"]]
    assert ids == ["wamid.IN.2", "wamid.IN.1"]


def test_viewer_allowlist(client, monkeypatch):
    _voice_order(client, monkeypatch)
    monkeypatch.setenv("WHATSAPP_ORDERS_VIEWERS", "owner@example.com")
    assert client.get("/api/whatsapp/orders").status_code == 403


def test_status_callbacks_move_delivery_and_failed_wins(client, monkeypatch):
    store, graph = _voice_order(client, monkeypatch)
    summary_id = [item["id"] for item in graph.sent if item["type"] == "text"][-1]
    assert _post(client, status_payload(summary_id, "delivered")).status_code == 200
    assert store.list_orders("default")[0]["delivery"] == "delivered"
    _post(client, status_payload(summary_id, "sent"))
    assert store.list_orders("default")[0]["delivery"] == "delivered"
    error = [{"code": 131031, "title": "Business account has been locked"}]
    _post(client, status_payload(summary_id, "failed", error))
    row = store.list_orders("default")[0]
    assert row["delivery"] == "failed"
    assert "131031" in row["delivery_error"]


def test_status_for_unknown_message_is_ignored(client, monkeypatch):
    store, _graph = _install(monkeypatch)[:2]
    assert _post(client, status_payload("wamid.unknown", "read")).status_code == 200
    assert store.list_orders("default") == []


class FailingGraph(CaptureGraph):
    def send_text(self, to, body):
        raise GraphError("WhatsApp send failed (400)", status=400, code="131030", detail="Recipient not allowed")

    def send_document(self, to, data, filename, caption):
        raise GraphError("WhatsApp send failed (400)", status=400, code="131030", detail="Recipient not allowed")


def test_failed_reply_keeps_the_order_and_is_not_retried(client, monkeypatch):
    from app.whatsapp.deps import Deps, set_deps
    from wa_ready import ready_phone

    store, graph, scripts = _install(monkeypatch)
    ready_phone(client, "919845725232")
    failing = FailingGraph()
    failing.media["media-1"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    scripts.append(SPOKEN)
    set_deps(Deps(store=store, graph=failing, transcribe=lambda *a, **k: scripts.pop(0)))
    assert _post(client, voice_payload("919845725232", "media-1", "wamid.IN.1")).status_code == 200
    from wa_ready import post_signed
    from app.whatsapp.payloads import text_payload

    post_signed(client, text_payload("919845725232", "yes", "wamid.IN.1.yes"))
    rows = store.list_orders("default")
    assert len(rows) == 1
    assert rows[0]["delivery"] == "failed"
    assert rows[0]["delivery_error"] == "Meta error 131030: Recipient not allowed"
    failing.media["media-1"] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
    _post(client, voice_payload("919845725232", "media-1", "wamid.IN.1"))
    assert len(store.list_orders("default")) == 1


def test_text_question_does_not_create_an_order(client, monkeypatch):
    store, graph, _scripts = _install(monkeypatch)
    _post(client, text_payload("919845725232", "hello", "wamid.T.1"))
    assert store.list_orders("default") == []


def test_orders_are_scoped_to_the_whatsapp_number(client, monkeypatch):
    store, graph = _voice_order(client, monkeypatch)
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "other-number")
    assert client.get("/api/whatsapp/orders").json()["orders"] == []


def test_sql_store_round_trip(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'wa.db'}")
    store = SqlStore(engine)
    order = {
        "id": "wamid.X",
        "shop": "s1",
        "sender_masked": "+91 98••• ••232",
        "created_at": "2026-12-10T19:00:00+05:30",
        "bill_number": 7,
        "items": [{"name": "Atta", "name_hi": "", "qty": "2", "unit": "kg", "unit_price": "45.00", "amount": "90.00"}],
        "unpriced": [],
        "total": "90.00",
        "delivery": "sending",
    }
    store.record_order(order)
    store.record_order({**order, "id": "wamid.Y", "created_at": "2026-12-10T19:05:00+05:30"})
    store.set_delivery("wamid.X", "accepted", "", ("wamid.OUT.1",))
    assert store.apply_status("wamid.OUT.1", "read") == "wamid.X"
    assert store.apply_status("wamid.nope", "read") is None
    rows = store.list_orders("s1")
    assert [row["id"] for row in rows] == ["wamid.Y", "wamid.X"]
    assert rows[1]["delivery"] == "read"
    assert json.loads(rows[1]["items"])[0]["name"] == "Atta"
    assert store.list_orders("s2") == []
    # Recording again (a retry) updates the row instead of adding one.
    store.record_order(order)
    assert len(store.list_orders("s1")) == 2


def test_next_state():
    assert next_state("sending", "accepted") == "accepted"
    assert next_state("read", "delivered") == "read"
    assert next_state("failed", "read") == "failed"
    assert next_state("read", "failed") == "failed"
    assert next_state("sent", "warning") == "sent"


TOKEN = "EAAGtesttoken1234567890abcdefXYZ"


def _graph(handler):
    return WhatsAppGraph(TOKEN, "PNID", "v26.0", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_graph_returns_meta_message_id_and_logs_it(caplog):
    def handler(request):
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        return httpx.Response(200, json={"messaging_product": "whatsapp", "messages": [{"id": "wamid.OK.1"}]})

    with caplog.at_level(logging.INFO, logger="billbolo.whatsapp"):
        assert _graph(handler).send_text("919845725232", "hi") == "wamid.OK.1"
    assert "wamid.OK.1" in caplog.text
    assert TOKEN not in caplog.text


def test_graph_error_body_is_logged_with_the_token_redacted(caplog):
    def handler(request):
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": f"(#131030) Recipient phone number not in allowed list access_token={TOKEN}",
                    "type": "OAuthException",
                    "code": 131030,
                    "error_data": {"messaging_product": "whatsapp", "details": "Recipient phone number not in allowed list"},
                    "fbtrace_id": "Abc123",
                }
            },
        )

    with caplog.at_level(logging.INFO, logger="billbolo.whatsapp"):
        with pytest.raises(GraphError) as caught:
            _graph(handler).send_text("919845725232", "hi")
    assert caught.value.code == "131030"
    assert TOKEN not in caught.value.short()
    assert "131030" in caplog.text and "Abc123" in caplog.text
    assert TOKEN not in caplog.text


def test_redact():
    assert TOKEN not in redact(f"Bearer {TOKEN} and access_token={TOKEN}&x=1")
    assert redact("secret-abc", "secret-abc") == "[redacted]"
