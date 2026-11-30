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
    assert len(unknown["bill"]["lines"]) == 1

    added = client.post(
        "/api/bill/add-new",
        json={
            "name": "Quinoa",
            "name_hi": "क्विनोआ",
            "aliases": ["quinoa"],
            "unit": "kg",
            "price": "220",
            "gst_rate": "5",
            "category": "staples",
            "qty": "1",
            "heard": "ek kilo quinoa",
        },
    )
    assert added.status_code == 200, added.text
    names = [line["name"] for line in added.json()["lines"]]
    assert "Quinoa" in names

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
