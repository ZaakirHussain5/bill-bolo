"""Editable WhatsApp orders: saved when the bot asks, edited on the orders screen, finished or discarded."""

import json

import pytest
from sqlalchemy import create_engine

from app.whatsapp.deps import Deps, get_deps, set_deps
from app.whatsapp.graph import CaptureGraph, GraphError
from app.whatsapp.payloads import text_payload
from app.whatsapp.signature import sign
from app.whatsapp.store import MemoryStore, SqlStore

PHONE = "919845725232"
ORDER = "ek soap, ek kilo quinoa, do kilo atta"


@pytest.fixture(autouse=True)
def _reset_deps():
    yield
    set_deps(None)


class LockedGraph(CaptureGraph):
    """Meta with the business account locked: every send fails."""

    def send_text(self, to, body):
        raise GraphError("WhatsApp send failed (400)", status=400, code="131031", detail="Business Account locked")

    def send_document(self, to, data, filename, caption):
        raise GraphError("WhatsApp send failed (400)", status=400, code="131031", detail="Business Account locked")


def _install(monkeypatch, graph=None, store=None):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "en")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setenv("WHATSAPP_ORDERS_VIEWERS", "")
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.delenv("WHATSAPP_SIMULATOR", raising=False)
    store = store or MemoryStore()
    graph = graph or CaptureGraph()
    set_deps(Deps(store=store, graph=graph, transcribe=lambda *a, **k: ""))
    return store, graph


def _post(client, payload):
    from wa_ready import post_order
    from app.whatsapp.deps import get_deps

    from wa_ready import post_signed, ready_phone

    try:
        phone = payload["entry"][0]["changes"][0]["value"]["messages"][0]["from"]
    except (KeyError, IndexError, TypeError):
        phone = ""
    if phone:
        ready_phone(client, str(phone))
    return post_signed(client, payload)


def _orders(client):
    response = client.get("/api/whatsapp/orders")
    assert response.status_code == 200
    return response.json()["orders"]


def _texts(graph):
    return [item["body"] for item in graph.sent if item["type"] == "text"]


def _open(client, monkeypatch, **kwargs):
    store, graph = _install(monkeypatch, **kwargs)
    assert _post(client, text_payload(PHONE, ORDER, "wamid.IN.Q")).status_code == 200
    orders = _orders(client)
    assert len(orders) == 1
    return store, graph, orders[0]


def _line(order, name):
    return next(line for line in order["lines"] if name in line["name"])


def test_question_saves_a_needs_info_order(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    assert order["id"] == "wamid.IN.Q"
    assert order["status"] == "needs_info"
    assert order["kind"] == "text"
    assert order["sender"] == "+91 98••• ••232"
    assert "Santoor Soap" in order["question"]
    assert order["question"] in " ".join(_texts(graph))
    assert order["heard"] == ORDER
    assert order["bill_number"] is None
    names = [c["name"] for c in order["choices"][0]["candidates"]]
    assert any("Santoor" in name for name in names)
    assert _line(order, "Quinoa")["unit_price"] == ""
    assert _line(order, "Atta")["unit_price"]
    assert {b["kind"] for b in order["blockers"]} == {"choice", "price"}
    assert order["delivery"]["status"] == "accepted"
    # Only a masked sender leaves the server.
    assert PHONE not in json.dumps(order)
    # The customer's answer keeps updating the same order.
    assert _post(client, text_payload(PHONE, "Santoor", "wamid.IN.A")).status_code == 200
    again = _orders(client)
    assert again[0]["id"] == "wamid.IN.Q"
    assert again[0]["choices"] == []
    assert any("Santoor" in line["name"] for line in again[0]["lines"])
    assert again[0]["heard"] == ORDER + "\nSantoor"


def test_question_reply_failure_is_recorded_not_retried(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch, graph=LockedGraph())
    assert order["status"] == "needs_info"
    assert order["delivery"]["status"] == "failed"
    assert "131031" in order["delivery"]["error"]
    # Handled: Meta's retry of the same message is not processed again.
    assert store.claim("wamid.IN.Q") is False


@pytest.mark.skip(reason="The shop web editor is not the WhatsApp beta product.")
def test_edit_lines_choose_add_and_remove(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    santoor = next(c for c in order["choices"][0]["candidates"] if "Santoor" in c["name"])
    chosen = client.post(f"/api/whatsapp/orders/{oid}/choices/0", json={"item_id": santoor["item_id"]})
    assert chosen.status_code == 200, chosen.text
    order = chosen.json()["order"]
    assert order["choices"] == []
    soap = _line(order, "Santoor")
    assert soap["unit_price"] == "35.00" and soap["qty"] == "1"

    quinoa = _line(order, "Quinoa")
    bad = client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "0"})
    assert bad.status_code == 400
    bad = client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"gst_rate": "7"})
    assert bad.status_code == 400
    bad = client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"qty": "-2"})
    assert bad.status_code == 400
    priced = client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "90", "gst_rate": "12"})
    assert priced.status_code == 200
    order = priced.json()["order"]
    assert order["status"] == "pending"
    assert order["blockers"] == []

    atta = _line(order, "Atta")
    more = client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "3"})
    order = more.json()["order"]
    assert _line(order, "Atta")["qty"] == "3"

    catalogue = client.get("/api/catalogue").json()
    parle = next(item for item in catalogue if item["name"].startswith("Parle"))
    added = client.post(f"/api/whatsapp/orders/{oid}/lines", json={"item_id": parle["id"], "qty": "2"})
    assert added.status_code == 200
    order = added.json()["order"]
    assert _line(order, "Parle")["qty"] == "2"
    again = client.post(f"/api/whatsapp/orders/{oid}/lines", json={"item_id": parle["id"]})
    assert _line(again.json()["order"], "Parle")["qty"] == "3"

    gone = client.delete(f"/api/whatsapp/orders/{oid}/lines/{_line(again.json()['order'], 'Parle')['index']}")
    order = gone.json()["order"]
    assert not any("Parle" in line["name"] for line in order["lines"])
    # 35 soap + 90 quinoa + 3 x 42 atta, GST inclusive.
    assert order["totals"]["payable"] == "251.00"
    assert order["total"] == "251.00"
    assert float(order["totals"]["gst"]) > 0
    # Nothing was sent to the customer while editing.
    assert len(_texts(graph)) == 1


@pytest.mark.skip(reason="The shop web editor is not the WhatsApp beta product.")
def test_finish_makes_the_bill_and_replies(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    blocked = client.post(f"/api/whatsapp/orders/{oid}/finish")
    assert blocked.status_code == 400
    santoor = next(c for c in order["choices"][0]["candidates"] if "Santoor" in c["name"])
    client.post(f"/api/whatsapp/orders/{oid}/choices/0", json={"item_id": santoor["item_id"]})
    quinoa = _line(_orders(client)[0], "Quinoa")
    client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "90"})

    done = client.post(f"/api/whatsapp/orders/{oid}/finish")
    assert done.status_code == 200, done.text
    bill = done.json()["order"]
    assert bill["status"] == "billed"
    assert bill["bill_number"] == 1
    assert bill["total"] == "209.00"
    assert bill["has_pdf"] is True
    assert "Santoor" in bill["share_text"]
    assert bill["delivery"]["status"] == "accepted"
    docs = [item for item in graph.sent if item["type"] == "document"]
    assert len(docs) == 1 and docs[0]["to"] == PHONE and docs[0]["filename"] == "Bill-1.pdf"
    assert "₹209.00" in _texts(graph)[-1]

    assert client.post(f"/api/whatsapp/orders/{oid}/finish").status_code == 409
    pdf = client.get(f"/api/whatsapp/orders/{oid}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    listed = _orders(client)
    assert [o["status"] for o in listed] == ["billed"]
    # The chat no longer waits on the question the shop answered.
    conv = store.get_conv(PHONE)
    assert conv is not None


@pytest.mark.skip(reason="The shop web editor is not the WhatsApp beta product.")
def test_finish_with_meta_locked_keeps_the_bill(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    client.delete(f"/api/whatsapp/orders/{oid}/choices/0")
    quinoa = _line(_orders(client)[0], "Quinoa")
    client.delete(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}")
    set_deps(Deps(store=store, graph=LockedGraph(), transcribe=lambda *a, **k: ""))
    done = client.post(f"/api/whatsapp/orders/{oid}/finish")
    assert done.status_code == 200
    bill = done.json()["order"]
    assert bill["status"] == "billed" and bill["total"] == "84.00"
    assert bill["delivery"]["status"] == "failed"
    assert "Business Account locked" in bill["delivery"]["error"]


def test_discard(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    assert client.post(f"/api/whatsapp/orders/{oid}/discard").json() == {"ok": True, "id": oid}
    assert _orders(client) == []
    assert client.post(f"/api/whatsapp/orders/{oid}/discard").status_code == 404
    assert client.get(f"/api/whatsapp/orders/{oid}/pdf").status_code == 404
    assert "draft_id" not in store.get_conv(PHONE)


def test_complete_note_still_bills_straight_away(client, monkeypatch):
    store, graph = _install(monkeypatch)
    assert _post(client, text_payload(PHONE, "do kilo atta, ek Parle-G", "wamid.IN.C")).status_code == 200
    assert _post(client, text_payload(PHONE, "yes", "wamid.IN.C.yes")).status_code == 200
    orders = _orders(client)
    assert len(orders) == 1
    assert orders[0]["id"] == "wamid.IN.C" and orders[0]["status"] == "billed" and orders[0]["has_pdf"]
    assert client.post("/api/whatsapp/orders/wamid.IN.C/discard").status_code == 409
    assert client.patch("/api/whatsapp/orders/wamid.IN.C/lines/0", json={"qty": "5"}).status_code == 409


@pytest.mark.skip(reason="The preview test hook is not the WhatsApp beta chat.")
def test_test_hook_is_off_in_production_and_only_takes_fictional_numbers(client, monkeypatch):
    store, graph = _install(monkeypatch)
    assert client.post("/api/whatsapp/test/incoming", json={"text": ORDER}).status_code == 404
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("WHATSAPP_SIMULATOR", "1")
    assert client.post("/api/whatsapp/test/incoming", json={"text": ORDER}).status_code == 404
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.delenv("WHATSAPP_SIMULATOR")
    assert client.post("/api/whatsapp/test/incoming", json={"text": ORDER, "phone": PHONE}).status_code == 400
    from wa_ready import ready_phone

    ready_phone(client, "15550100001")
    played = client.post("/api/whatsapp/test/incoming", json={"text": ORDER})
    assert played.status_code == 200
    assert "Santoor Soap" in " ".join(item["body"] for item in played.json()["replies"])
    assert graph.sent == []
    order = _orders(client)[0]
    assert order["status"] == "needs_info"
    assert order["delivery"]["status"] == "failed"
    assert "not sent" in order["delivery"]["error"]
    client.delete(f"/api/whatsapp/orders/{order['id']}/choices/0")
    quinoa = _line(_orders(client)[0], "Quinoa")
    client.patch(f"/api/whatsapp/orders/{order['id']}/lines/{quinoa['index']}", json={"unit_price": "90"})
    bill = client.post(f"/api/whatsapp/orders/{order['id']}/finish").json()["order"]
    # Never sent to a fictional number: the reply fails as not configured.
    assert bill["delivery"]["status"] == "failed"
    assert graph.sent == []


def test_sql_store_drafts_roundtrip(tmp_path):
    store = SqlStore(create_engine(f"sqlite:///{tmp_path / 'wa.db'}"))
    store.save_draft({"id": "d1", "shop": "s", "phone": PHONE, "status": "needs_info", "payload": {"lines": []}, "heard": "x"})
    row = store.get_draft("d1")
    assert row["payload"] == {"lines": []} and row["phone"] == PHONE
    assert [r["id"] for r in store.list_drafts("s")] == ["d1"]
    store.set_delivery("d1", "failed", "Meta error 131031: locked", ("wamid.x",))
    assert store.get_draft("d1")["delivery"] == "failed"
    assert store.claim_draft("d1") is True
    assert store.claim_draft("d1") is False
    assert store.delete_draft("d1") is True
    assert store.get_draft("d1") is None


@pytest.mark.skip(reason="The preview test hook is not the WhatsApp beta chat.")
def test_test_cleanup_removes_only_test_orders(client, monkeypatch):
    store, graph = _install(monkeypatch)
    assert client.post("/api/whatsapp/test/cleanup").status_code == 404
    monkeypatch.setenv("VERCEL_ENV", "preview")
    _post(client, text_payload(PHONE, "do kilo atta", "wamid.REAL"))
    client.post("/api/whatsapp/test/incoming", json={"text": "do kilo atta"})
    client.post("/api/whatsapp/test/incoming", json={"text": ORDER, "phone": "15550100002"})
    assert len(_orders(client)) >= 1
    done = client.post("/api/whatsapp/test/cleanup").json()
    assert done["found"] == 2 and done["orders"] == 1 and done["drafts"] == 2
    # A real bill (#1) came before the test bill (#2), so the counter goes back to 1.
    assert done["bill_numbers"] == [2] and done["rewound"] is True
    assert [o["id"] for o in _orders(client)] == ["wamid.REAL"]
    assert store.next_bill_number() == 2
