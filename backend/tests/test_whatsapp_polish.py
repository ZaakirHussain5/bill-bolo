"""WhatsApp polish: shop edits survive customer replies, stale saves get 409, details editing, per-message language."""

import pytest

from app.whatsapp.deps import set_deps
from app.whatsapp.payloads import text_payload
from test_whatsapp_drafts import ORDER, PHONE, _install, _line, _orders, _post, _texts


DRAFTS = pytest.importorskip("app.whatsapp.drafts")
pytestmark = pytest.mark.skip(reason="The shop web editor is not the WhatsApp beta product.")


@pytest.fixture(autouse=True)
def _reset_deps():
    yield
    set_deps(None)


def _draft(client, oid):
    return next(o for o in _orders(client) if o["id"] == oid)


def _open(client, monkeypatch, text=ORDER, phone=PHONE):
    store, graph = _install(monkeypatch)
    assert _post(client, text_payload(phone, text, "wamid.P.1")).status_code == 200
    return store, graph, _orders(client)[0]


def _rev(order):
    return {"X-WA-Rev": str(order["rev"])}


def test_customer_answer_keeps_shop_edits(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    assert order["rev"] == 1 and order["shop_edited"] is False
    quinoa = _line(order, "Quinoa")
    order = client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "90"}).json()["order"]
    atta = _line(order, "Atta")
    order = client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "5"}).json()["order"]
    assert order["shop_edited"] is True
    assert _post(client, text_payload(PHONE, "Santoor", "wamid.P.2")).status_code == 200
    after = _draft(client, oid)
    assert _line(after, "Quinoa")["unit_price"] == "90.00"
    assert _line(after, "Atta")["qty"] == "5"
    assert any("Santoor" in line["name"] for line in after["lines"])
    assert after["choices"] == []
    assert after["status"] == "pending"
    assert after["customer_reply"]["text"] == "Santoor"
    assert after["customer_reply"]["count"] == 1
    assert len([o for o in _orders(client) if o["status"] == "billed"]) == 0


def test_shop_choice_is_not_replaced_by_customer_answer(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    lux = next(c for c in order["choices"][0]["candidates"] if "Lux" in c["name"])
    client.post(f"/api/whatsapp/orders/{oid}/choices/0", json={"item_id": lux["item_id"]})
    _post(client, text_payload(PHONE, "Santoor", "wamid.P.3"))
    after = _draft(client, oid)
    names = [line["name"] for line in after["lines"]]
    assert any("Lux" in n for n in names)
    assert not any("Santoor" in n for n in names)
    assert after["customer_reply"]["count"] == 1


def test_customer_rate_does_not_overwrite_shop_rate(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    client.delete(f"/api/whatsapp/orders/{oid}/choices/0")
    order = _draft(client, oid)
    quinoa = _line(order, "Quinoa")
    client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "90"})
    _post(client, text_payload(PHONE, "70", "wamid.P.4"))
    after = _draft(client, oid)
    assert _line(after, "Quinoa")["unit_price"] == "90.00"


def test_customer_rate_answers_open_price_question(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    client.delete(f"/api/whatsapp/orders/{oid}/choices/0")
    order = _draft(client, oid)
    atta = _line(order, "Atta")
    client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "3"})
    _post(client, text_payload(PHONE, "70", "wamid.P.5"))
    after = _draft(client, oid)
    assert _line(after, "Quinoa")["unit_price"] == "70.00"
    assert _line(after, "Atta")["qty"] == "3"


def test_removed_line_stays_removed_and_new_items_are_added(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    atta = _line(order, "Atta")
    client.delete(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}")
    _post(client, text_payload(PHONE, "aur do maggi", "wamid.P.6"))
    after = _draft(client, oid)
    names = [line["name"] for line in after["lines"]]
    assert not any("Atta" in n for n in names)
    assert any("Maggi" in n for n in names)
    assert len(after["choices"]) == 1


def test_complete_customer_reply_does_not_bill_an_edited_order(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    atta = _line(order, "Atta")
    client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "4"})
    before = store._bill_no
    _post(client, text_payload(PHONE, "do kilo atta, ek parle g", "wamid.P.7"))
    orders = _orders(client)
    mine = [o for o in orders if o["id"] == oid][0]
    assert mine["status"] in {"needs_info", "pending"}
    assert _line(mine, "Atta")["qty"] == "4"
    assert any("Parle" in line["name"] for line in mine["lines"])
    assert not any(o["status"] == "billed" for o in orders)
    assert store._bill_no == before


def test_unedited_order_still_follows_the_chat(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    _post(client, text_payload(PHONE, "Santoor", "wamid.P.8"))
    after = _orders(client)[0]
    assert after["choices"] == []
    assert any("Santoor" in line["name"] for line in after["lines"])
    assert after["customer_reply"] is None


def test_stale_save_gets_409_and_fresh_order(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    quinoa = _line(order, "Quinoa")
    first = client.patch(
        f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "90"}, headers=_rev(order)
    )
    assert first.status_code == 200
    stale = client.patch(
        f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "50"}, headers=_rev(order)
    )
    assert stale.status_code == 409
    detail = stale.json()["detail"]
    assert detail["code"] == "stale" and detail["order"]["rev"] == first.json()["order"]["rev"]
    assert _line(_draft(client, oid), "Quinoa")["unit_price"] == "90.00"
    # Without the header, older clients still work.
    assert client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "80"}).status_code == 200


def test_stale_after_customer_reply(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    atta = _line(order, "Atta")
    edited = client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "5"}).json()["order"]
    _post(client, text_payload(PHONE, "Santoor", "wamid.P.9"))
    stale = client.delete(f"/api/whatsapp/orders/{oid}/lines/0", headers=_rev(edited))
    assert stale.status_code == 409
    fresh = stale.json()["detail"]["order"]
    ok = client.post(f"/api/whatsapp/orders/{oid}/finish", headers=_rev(fresh))
    assert ok.status_code in {200, 400}


def test_details_customer_and_discount(client, monkeypatch):
    store, graph, order = _open(client, monkeypatch)
    oid = order["id"]
    bad = client.patch(f"/api/whatsapp/orders/{oid}/details", json={"discount_kind": "percent", "discount_value": "150"})
    assert bad.status_code == 400
    saved = client.patch(
        f"/api/whatsapp/orders/{oid}/details", json={"customer_name": "  Ramesh  Kumar ", "discount_kind": "percent", "discount_value": "10"}
    )
    assert saved.status_code == 200, saved.text
    out = saved.json()["order"]
    assert out["customer_name"] == "Ramesh Kumar"
    assert out["discount_kind"] == "percent" and out["discount_value"] == "10"
    santoor = next(c for c in out["choices"][0]["candidates"] if "Santoor" in c["name"])
    client.post(f"/api/whatsapp/orders/{oid}/choices/0", json={"item_id": santoor["item_id"]})
    out = _draft(client, oid)
    quinoa = _line(out, "Quinoa")
    out = client.patch(f"/api/whatsapp/orders/{oid}/lines/{quinoa['index']}", json={"unit_price": "90"}).json()["order"]
    assert out["totals"]["discount"] == "20.90"
    bill = client.post(f"/api/whatsapp/orders/{oid}/finish").json()["order"]
    assert bill["customer_name"] == "Ramesh Kumar"
    assert bill["total"] == "188.00"
    unit = client.patch(f"/api/whatsapp/orders/{oid}/details", json={"customer_name": "x"})
    assert unit.status_code == 409


def test_language_per_message():
    from app.whatsapp import flow as wa_flow
    assert wa_flow.message_lang("one soap and one kilo quinoa", "hinglish") == "en"
    assert wa_flow.message_lang("please send 1 soap, 1 kg quinoa", "hinglish") == "en"
    assert wa_flow.message_lang("ek soap, ek kilo quinoa", "en") == "hinglish"
    assert wa_flow.message_lang("एक किलो क्विनोआ", "en") == "hi"
    # A bare number or skip keeps the language of the question.
    assert wa_flow.message_lang("80", "hinglish") == "hinglish"
    assert wa_flow.message_lang("skip", "hi") == "hi"
    assert wa_flow.message_lang("Santoor", "hinglish") == "hinglish"


def test_english_text_gets_english_question(client, monkeypatch):
    store, graph = _install(monkeypatch)
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "hinglish")
    _post(client, text_payload("919800000021", "one soap and one kilo quinoa", "wamid.L.1"))
    assert _texts(graph)[-1].startswith("Which one?")
    graph.sent.clear()
    _post(client, text_payload("919800000022", "ek soap, ek kilo quinoa", "wamid.L.2"))
    assert "Which one?" in _texts(graph)[-1] or "Kaunsa" in _texts(graph)[-1]
    graph.sent.clear()
    _post(client, text_payload("919800000023", "एक साबुन और एक किलो क्विनोआ", "wamid.L.3"))
    assert "कौन सा" in _texts(graph)[-1]
