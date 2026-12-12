"""Bill discount, GST mode and IGST, including the spoken forms."""

from decimal import Decimal


def _dec(value: str) -> Decimal:
    return Decimal(value)


def test_adjustments_reprice_before_tax_and_round(client):
    sale = client.post("/api/bill/utterance", json={"text": "two kilo atta, one Parle-G, three Amul milk"})
    assert sale.status_code == 200, sale.text
    assert sale.json()["bill"]["payable"] == "178.00"
    assert sale.json()["bill"]["gst_mode"] == "inclusive"
    assert sale.json()["bill"]["tax_split_applied"] == "cgst_sgst"

    discounted = client.patch(
        "/api/bill/adjustments",
        json={"discount_kind": "percent", "discount_value": "10"},
    )
    assert discounted.status_code == 200, discounted.text
    bill = discounted.json()
    assert bill["discount_kind"] == "percent"
    assert bill["discount_value"] == "10"
    assert bill["subtotal"] == "178.00"
    assert bill["discount_total"] == "17.80"
    assert bill["taxable_total"] == "151.62"
    assert bill["cgst_total"] == "4.29"
    assert bill["sgst_total"] == "4.29"
    assert bill["igst_total"] == "0.00"
    assert bill["gross_total"] == "160.20"
    assert bill["round_off"] == "-0.20"
    assert bill["payable"] == "160.00"
    assert _dec(bill["taxable_total"]) + _dec(bill["cgst_total"]) + _dec(bill["sgst_total"]) == _dec(bill["gross_total"])
    assert "Discount ₹17.80" in bill["whatsapp_text"]
    assert "Subtotal ₹178.00" in bill["whatsapp_text"]

    too_much = client.patch("/api/bill/adjustments", json={"discount_kind": "percent", "discount_value": "150"})
    assert too_much.status_code == 400
    # The rejected write leaves the 10% discount in place.
    assert client.get("/api/bill").json()["discount_value"] == "10"


def test_line_discount_flat_bill_discount_and_igst(client):
    client.post("/api/bill/utterance", json={"text": "one parle g"})
    line_id = client.get("/api/bill").json()["lines"][0]["id"]
    lined = client.patch(
        f"/api/bill/lines/{line_id}",
        json={"discount_kind": "percent", "discount_value": "10"},
    )
    assert lined.status_code == 200, lined.text
    assert lined.json()["lines"][0]["discount_kind"] == "percent"
    # ₹10 inclusive, 10% off, gross ₹9.00 before any bill discount.
    assert lined.json()["lines"][0]["gross"] == "9.00"
    assert lined.json()["discount_total"] == "1.00"

    other_state = client.patch(
        "/api/bill/adjustments",
        json={"shop_state": "Karnataka", "tax_split": "auto"},
    )
    assert other_state.status_code == 200
    client.patch("/api/bill/customer", json={"state": "Maharashtra"})
    bill = client.get("/api/bill").json()
    assert bill["shop_state"] == "Karnataka"
    assert bill["tax_split_applied"] == "igst"
    assert bill["igst_total"] != "0.00"
    assert bill["cgst_total"] == "0.00"
    assert "IGST" in bill["whatsapp_text"]

    forced = client.patch("/api/bill/adjustments", json={"tax_split": "cgst_sgst", "gst_mode": "exclusive"})
    assert forced.status_code == 200
    body = forced.json()
    assert body["tax_split_applied"] == "cgst_sgst"
    assert body["gst_mode"] == "exclusive"
    # Exclusive treats the ₹10 shelf price as taxable, then the 10% line discount.
    assert body["taxable_total"] == "9.00"
    assert _dec(body["gross_total"]) > _dec(body["taxable_total"])


def test_voice_discount_phrases(client):
    client.post("/api/bill/utterance", json={"text": "two kilo atta, one Parle-G, three Amul milk"})

    percent = client.post("/api/bill/utterance", json={"text": "paanch percent discount"})
    assert percent.status_code == 200, percent.text
    assert percent.json()["parsed"]["action"] == "discount"
    assert percent.json()["parsed"]["discount"] == {"kind": "percent", "value": "5"}
    assert percent.json()["bill"]["discount_kind"] == "percent"
    assert percent.json()["bill"]["discount_value"] == "5"
    assert percent.json()["speech"] == "5 percent discount applied"
    assert percent.json()["bill"]["lines"]  # the sale is still there

    flat = client.post("/api/bill/utterance", json={"text": "20 rupaye discount"})
    assert flat.json()["bill"]["discount_kind"] == "flat"
    assert flat.json()["bill"]["discount_value"] == "20.00"
    assert flat.json()["bill"]["discount_total"] == "20.00"
    assert flat.json()["bill"]["gross_total"] == "158.00"

    words = client.post("/api/bill/utterance", json={"text": "bees rupees discount"})
    assert words.json()["bill"]["discount_value"] == "20.00"

    symbol = client.post("/api/bill/utterance", json={"text": "5% off"})
    assert symbol.json()["parsed"]["discount"]["kind"] == "percent"
    assert symbol.json()["bill"]["discount_value"] == "5"

    hindi = client.post(
        "/api/bill/utterance",
        json={"text": "पाँच प्रतिशत छूट"},
        headers={"X-Bill-Lang": "hi"},
    )
    assert hindi.json()["parsed"]["action"] == "discount"
    assert hindi.json()["bill"]["discount_kind"] == "percent"
    assert hindi.json()["speech"] == "5 प्रतिशत छूट लगा दी"

    cleared = client.post("/api/bill/utterance", json={"text": "discount hatao"})
    assert cleared.json()["bill"]["discount_kind"] == ""
    assert cleared.json()["bill"]["payable"] == "178.00"
    assert cleared.json()["speech"] == "Discount removed"

    sale = client.post("/api/bill/utterance", json={"text": "ek kilo chini"})
    assert sale.json()["parsed"]["action"] == "add"


def test_with_before_a_discount_is_not_an_item(client):
    res = client.post("/api/bill/utterance", json={"text": "add 3 amul milk and 2 kg atta with 5 percent off"}).json()
    names = [line["name"] for line in res["bill"]["lines"]]
    assert not any("with" in name.lower() for name in names), names
    assert res["bill"]["discount_kind"] == "percent" and res["bill"]["discount_value"] == "5"
    assert res["bill"]["cgst_total"] == res["bill"]["sgst_total"]
