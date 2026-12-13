"""Guardrails: big discounts and odd quantities never go on the bill silently."""

import pytest


def say(client, text, ctx=None, lang=None):
    body = {"text": text}
    if ctx:
        body["context"] = ctx
    res = client.post("/api/bill/utterance", json=body, headers={"X-Bill-Lang": lang} if lang else {})
    assert res.status_code == 200, res.text
    return res.json()


def ctx_of(res):
    return (res.get("clarify") or {}).get("context")


def lines(bill):
    return {row["name"]: row["qty"] for row in bill["lines"]}


def demo(client):
    say(client, "two kilo atta, one Parle-G, three Amul milk")


def test_scripted_demo_still_178_then_150(client):
    first = say(client, "two kilo atta, one Parle-G, three Amul milk")
    assert first["bill"]["payable_rupees"] == 178
    second = say(client, "no, two milk")
    assert second["bill"]["payable_rupees"] == 150


def test_corrections_and_merged_repeats_still_work(client):
    say(client, "teen doodh")
    res = say(client, "3 nahi 2 doodh")
    assert lines(res["bill"]) == {"Amul Taaza Milk": "2"}
    say(client, "1 maggi")
    res = say(client, "1 maggi")
    assert lines(res["bill"])["Maggi"] == "2"
    res = say(client, "doodh nahi chahiye")
    assert "Amul Taaza Milk" not in lines(res["bill"])


# ---- discounts -----------------------------------------------------------------


def test_full_discount_by_voice_asks_then_applies_on_yes(client):
    demo(client)
    asked = say(client, "100 percent discount", lang="hinglish")
    assert asked["bill"]["discount_kind"] == ""
    assert asked["clarify"]["kind"] == "confirm_discount"
    assert asked["speech"] == "Poora 100% discount? Haan bolo to lagaun."
    done = say(client, "haan", ctx_of(asked), lang="hinglish")
    assert done["bill"]["discount_kind"] == "percent"
    assert done["bill"]["discount_value"] == "100"
    assert done["bill"]["payable_rupees"] == 0


def test_big_discount_declined_on_no(client):
    demo(client)
    asked = say(client, "60 percent discount")
    assert asked["clarify"]["kind"] == "confirm_discount"
    done = say(client, "nahi", ctx_of(asked))
    assert done["bill"]["discount_kind"] == ""
    assert done["speech"] == "Okay, no discount applied"


def test_big_discount_question_follows_language(client):
    demo(client)
    assert say(client, "100 percent discount", lang="en")["speech"] == "A full 100% discount? Say yes to apply it."
    assert "पूरा 100%" in say(client, "100 percent discount", lang="hi")["speech"]


def test_fifty_percent_applies_without_asking(client):
    demo(client)
    res = say(client, "50 percent discount")
    assert res["bill"]["discount_value"] == "50"
    assert res.get("clarify") is None


def test_flat_discount_at_or_above_subtotal_asks_and_is_capped(client):
    say(client, "2 maggi")  # ₹28
    asked = say(client, "discount 50 rupees")
    assert asked["bill"]["discount_kind"] == ""
    assert asked["clarify"]["kind"] == "confirm_discount"
    done = say(client, "yes", ctx_of(asked))
    assert done["bill"]["discount_kind"] == "flat"
    assert done["bill"]["discount_value"] == "28.00"
    assert done["bill"]["payable_rupees"] == 0


def test_small_flat_discount_applies(client):
    demo(client)
    res = say(client, "10 rupaye discount")
    assert res["bill"]["discount_kind"] == "flat"


def test_items_with_big_discount_adds_items_and_asks(client):
    res = say(client, "do kilo atta, 100 percent discount")
    assert lines(res["bill"]) == {"Aashirvaad Atta": "2"}
    assert res["bill"]["discount_kind"] == ""
    assert res["clarify"]["kind"] == "confirm_discount"


def test_other_words_after_question_drop_the_pending_discount(client):
    demo(client)
    asked = say(client, "100 percent discount")
    res = say(client, "do maggi", ctx_of(asked))
    assert res["bill"]["discount_kind"] == ""
    assert lines(res["bill"])["Maggi"] == "2"


def test_negative_discount_rejected_everywhere(client):
    demo(client)
    res = client.patch("/api/bill/adjustments", json={"discount_kind": "percent", "discount_value": "-5"})
    assert res.status_code == 400
    res = client.patch("/api/bill/adjustments", json={"discount_kind": "flat", "discount_value": "-5"})
    assert res.status_code == 400
    assert client.get("/api/bill").json()["discount_kind"] == ""


def test_manual_flat_discount_never_above_subtotal(client):
    demo(client)
    res = client.patch("/api/bill/adjustments", json={"discount_kind": "flat", "discount_value": "5000"})
    assert res.status_code == 200
    assert res.json()["discount_value"] == "178.00"
    assert res.json()["payable_rupees"] == 0


# ---- quantities ----------------------------------------------------------------


@pytest.mark.parametrize("text", ["-2 maggi", "minus 2 maggi", "minus five maggi", "negative 2 maggi"])
def test_negative_quantity_refused(client, text):
    demo(client)
    res = say(client, text)
    assert "Maggi" not in lines(res["bill"])
    assert not any("Minus" in name or "Negative" in name for name in lines(res["bill"]))
    assert any(e["type"] == "qty_negative" for e in res["effects"])
    assert "negative" in res["speech"].lower()


def test_negative_quantity_reply_in_hinglish(client):
    res = say(client, "-2 maggi", lang="hinglish")
    assert res["speech"].startswith("Quantity minus mein nahi ho sakti")


def test_zero_removes_item_on_bill(client):
    demo(client)
    res = say(client, "0 parle-g")
    assert "Parle-G" not in lines(res["bill"])
    assert "Removed Parle-G" in res["speech"]


def test_zero_word_removes_item_on_bill(client):
    demo(client)
    res = say(client, "zero parle g")
    assert "Parle-G" not in lines(res["bill"])


def test_zero_for_item_not_on_bill_asks(client):
    demo(client)
    res = say(client, "0 maggi")
    assert "Maggi" not in lines(res["bill"])
    assert any(e["type"] == "qty_zero" for e in res["effects"])


def test_huge_quantity_asks_then_adds_on_yes(client):
    demo(client)
    asked = say(client, "500 kilo atta", lang="hinglish")
    assert lines(asked["bill"])["Aashirvaad Atta"] == "2"
    assert asked["clarify"]["kind"] == "confirm_qty"
    assert asked["speech"].startswith("500 kilo Aashirvaad Atta?")
    done = say(client, "haan", ctx_of(asked))
    assert lines(done["bill"])["Aashirvaad Atta"] == "502"


def test_huge_count_declined_on_no(client):
    demo(client)
    asked = say(client, "10000 maggi")
    assert asked["clarify"]["kind"] == "confirm_qty"
    done = say(client, "no", ctx_of(asked))
    assert "Maggi" not in lines(done["bill"])


def test_huge_update_asks(client):
    demo(client)
    asked = say(client, "atta 500 kilo kar do")
    assert asked["clarify"]["kind"] == "confirm_qty"
    assert lines(asked["bill"])["Aashirvaad Atta"] == "2"


def test_absurd_quantity_refused_even_with_yes(client):
    demo(client)
    res = say(client, "1000000 maggi")
    assert "Maggi" not in lines(res["bill"])
    assert any(e["type"] == "qty_too_big" for e in res["effects"])


def test_normal_quantities_unaffected(client):
    res = say(client, "500 gram atta, 2 darjan ande, 50 kilo chawal")
    got = lines(res["bill"])
    assert got.get("Aashirvaad Atta") == "0.5"
    assert res.get("clarify") is None or res["clarify"]["kind"] != "confirm_qty"


# ---- manual edits through the API ---------------------------------------------


def line_id(client, name):
    return next(row["id"] for row in client.get("/api/bill").json()["lines"] if row["name"] == name)


def test_manual_line_qty_bounds(client):
    demo(client)
    lid = line_id(client, "Aashirvaad Atta")
    assert client.patch(f"/api/bill/lines/{lid}", json={"qty": "-1"}).status_code == 400
    assert client.patch(f"/api/bill/lines/{lid}", json={"qty": "5000"}).status_code == 400  # kg ceiling 1000
    ok = client.patch(f"/api/bill/lines/{lid}", json={"qty": "3"})
    assert ok.status_code == 200 and lines(ok.json())["Aashirvaad Atta"] == "3"
    zero = client.patch(f"/api/bill/lines/{lid}", json={"qty": "0"})
    assert zero.status_code == 200 and "Aashirvaad Atta" not in lines(zero.json())


def test_manual_choose_qty_ceiling(client):
    item = next(row for row in client.get("/api/catalogue").json() if row["name"] == "Maggi")
    assert client.post("/api/bill/choose", json={"item_id": item["id"], "qty": "20000"}).status_code == 400
    assert client.post("/api/bill/choose", json={"item_id": item["id"], "qty": "-2"}).status_code == 400
    assert client.post("/api/bill/choose", json={"item_id": item["id"], "qty": "2"}).status_code == 200


def test_whatsapp_draft_edit_uses_same_qty_ceiling(client, monkeypatch):
    from test_whatsapp_drafts import _line, _open

    _store, _graph, order = _open(client, monkeypatch)
    oid = order["id"]
    atta = _line(order, "Atta")  # sold by kg: ceiling 1000
    assert client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "5000"}).status_code == 400
    assert client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "-3"}).status_code == 400
    ok = client.patch(f"/api/whatsapp/orders/{oid}/lines/{atta['index']}", json={"qty": "4"})
    assert ok.status_code == 200
    catalogue = client.get("/api/catalogue").json()
    maggi = next(item for item in catalogue if item["name"] == "Maggi")
    assert client.post(f"/api/whatsapp/orders/{oid}/lines", json={"item_id": maggi["id"], "qty": "20000"}).status_code == 400
