"""Layout text is stored for the shop and rejected when it is not a real GSTIN."""


def test_layout_round_trip_and_defaults(client):
    first = client.get("/api/settings/layout")
    assert first.status_code == 200
    assert first.json()["paper"] == "a4"
    assert first.json()["footer"] == "Thank you, visit again"
    assert "logoDataUrl" not in first.json()

    saved = client.put(
        "/api/settings/layout",
        json={
            "businessName": "Sharma General Store",
            "address": "12 MG Road, Bengaluru 560001",
            "phone": "9845012345",
            "gstin": "29abcde1234f1z5",
            "footer": "Thank you, visit again",
            "showLogo": True,
            "showAddress": True,
            "showPhone": False,
            "showGstin": True,
            "showFooter": True,
            "paper": "80",
            "logoDataUrl": "data:image/png;base64,AAAA",
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["businessName"] == "Sharma General Store"
    assert body["gstin"] == "29ABCDE1234F1Z5"
    assert body["paper"] == "80"
    assert body["showPhone"] is False
    assert "logoDataUrl" not in body

    again = client.get("/api/settings/layout")
    assert again.json()["businessName"] == "Sharma General Store"
    assert again.json()["paper"] == "80"


def test_layout_rejects_a_bad_gstin_or_unknown_paper(client):
    bad_gstin = client.put("/api/settings/layout", json={"gstin": "NOPE", "paper": "58"})
    assert bad_gstin.status_code == 400
    # Unknown paper falls back to A4 rather than failing the whole save.
    saved = client.put("/api/settings/layout", json={"businessName": "Corner Shop", "paper": "letter"})
    assert saved.status_code == 200
    assert saved.json()["paper"] == "a4"
    assert saved.json()["businessName"] == "Corner Shop"
