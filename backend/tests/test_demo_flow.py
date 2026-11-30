"""The hackathon demo, with no API keys: parse, match, price, share."""


def _post(client, text, lang="hinglish"):
    response = client.post("/api/bill/utterance", json={"text": text}, headers={"X-Bill-Lang": lang})
    assert response.status_code == 200, response.text
    return response.json()


def test_spoken_sale_correction_disambiguation_total_and_share(client):
    opened = client.get("/api/bill")
    assert opened.status_code == 200

    first = _post(client, "do kilo atta, ek Parle-G, teen Amul doodh")
    assert first["parser"] == "rules"
    assert first["parsed"]["action"] == "add"
    lines = first["bill"]["lines"]
    assert len(lines) == 3
    by_name = {line["name"]: line for line in lines}
    assert by_name["Aashirvaad Atta"]["qty"] == "2"
    assert by_name["Aashirvaad Atta"]["unit"] == "kg"
    assert "atta" in by_name["Aashirvaad Atta"]["heard"].lower()
    assert by_name["Parle-G"]["qty"] == "1"
    assert "parle" in by_name["Parle-G"]["heard"].lower()
    assert by_name["Amul Taaza Milk"]["qty"] == "3"
    assert "doodh" in by_name["Amul Taaza Milk"]["heard"].lower()
    assert by_name["Aashirvaad Atta"]["gst_rate"] == "5"
    assert by_name["Parle-G"]["gst_rate"] == "18"

    corrected = _post(client, "nahi, do doodh")
    assert corrected["parsed"]["action"] == "update"
    milk = next(line for line in corrected["bill"]["lines"] if line["name"] == "Amul Taaza Milk")
    assert milk["qty"] == "2"
    assert len(corrected["bill"]["lines"]) == 3
    assert corrected["bill"]["payable"] == "150.00"
    assert corrected["bill"]["speech_total"] == "Kul 150 rupaye"
    # Paisa identity: taxable + CGST + SGST = gross.
    assert (
        _dec(corrected["bill"]["taxable_total"])
        + _dec(corrected["bill"]["cgst_total"])
        + _dec(corrected["bill"]["sgst_total"])
        == _dec(corrected["bill"]["gross_total"])
    )

    soap = _post(client, "aur ek soap")
    assert soap["speech"] == "Kaunsa wala?"
    ambiguous = [effect for effect in soap["effects"] if effect["type"] == "ambiguous"]
    assert len(ambiguous) == 1
    names = {candidate["name"] for candidate in ambiguous[0]["candidates"]}
    assert "Lifebuoy Soap" in names
    assert "Santoor Soap" in names
    assert len(ambiguous[0]["candidates"]) >= 2
    assert len(soap["bill"]["lines"]) == 3

    total = _post(client, "kitna hua?")
    assert total["parsed"]["action"] == "query"
    assert total["speech"] == "Kul 150 rupaye"
    assert total["bill"]["payable_rupees"] == 150

    share = _post(client, "bill bhejo")
    assert share["parsed"]["action"] == "share"
    assert any(effect["type"] == "share" for effect in share["effects"])
    bill = share["bill"]
    assert bill["whatsapp_url"].startswith("https://wa.me/?text=")
    assert "Aashirvaad" in bill["whatsapp_text"]
    assert bill["upi_uri"].startswith("upi://pay?")
    assert "pa=shop%40upi" in bill["upi_uri"] or "pa=shop@upi" in bill["upi_uri"]
    assert "am=150.00" in bill["upi_uri"]
    assert bill["qr_svg"]
    assert "<svg" in bill["qr_svg"]
    assert bill["breakup"]


def test_remove_unknown_catalogue_and_history(client):
    _post(client, "do kilo atta, ek Parle-G")
    removed = _post(client, "atta hatao")
    assert any(effect["type"] == "removed" for effect in removed["effects"])
    assert [line["name"] for line in removed["bill"]["lines"]] == ["Parle-G"]

    unknown = _post(client, "ek kilo quinoa")
    assert any(effect["type"] == "unknown" for effect in unknown["effects"])
    lines = unknown["bill"]["lines"]
    assert len(lines) == 2
    quinoa = next(line for line in lines if line["name"] == "Quinoa")
    assert quinoa["needs_rate"] is True and quinoa["gross"] is None
    assert unknown["bill"]["ready"] is False and unknown["bill"]["missing_rates"] == 1
    assert unknown["bill"]["payable"] == "10.00"  # only Parle-G is priced
    assert unknown["bill"]["upi_uri"] is None

    blocked = _post(client, "bill bhejo")
    assert any(effect["type"] == "share_blocked" for effect in blocked["effects"])

    bad = client.patch(f"/api/bill/lines/{quinoa['id']}", json={"unit_price": "-4"})
    assert bad.status_code == 400

    priced = client.patch(
        f"/api/bill/lines/{quinoa['id']}",
        json={"unit_price": "220", "gst_rate": "5", "save_to_catalogue": True},
    )
    assert priced.status_code == 200, priced.text
    body = priced.json()
    assert body["ready"] is True
    assert body["payable"] == "230.00"
    assert body["upi_uri"].startswith("upi://pay?")

    catalogue = client.get("/api/catalogue")
    assert catalogue.status_code == 200
    assert any(item["slug"].startswith("quinoa") for item in catalogue.json())
    assert sum(1 for item in catalogue.json() if "soap" in " ".join(item["aliases"]).lower()) >= 2

    history = client.get("/api/bills")
    assert history.status_code == 200
    assert history.json()[0]["item_count"] >= 2

    fresh = client.post("/api/bill/new")
    assert fresh.status_code == 200
    assert fresh.json()["lines"] == []

    reopened = client.post(f"/api/bills/{history.json()[0]['id']}/reopen")
    assert reopened.status_code == 200
    assert any(line["name"] == "Parle-G" for line in reopened.json()["lines"])


def test_browser_stt_does_not_require_a_key(client):
    config = client.get("/api/config")
    assert config.json()["stt_provider"] == "browser"
    assert config.json()["llm_provider"] == "rules"
    refused = client.post("/api/stt", files={"file": ("a.webm", b"abc", "audio/webm")})
    assert refused.status_code == 400


def _dec(value: str):
    from decimal import Decimal

    return Decimal(value)
