"""English is the default reply language; Hinglish and Hindi are selectable.
The parser accepts English, Hinglish and Devanagari Hindi whatever the setting."""

from app.parser import parse


def _post(client, text, lang=None):
    headers = {"X-Bill-Lang": lang} if lang else {}
    response = client.post("/api/bill/utterance", json={"text": text}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_config_defaults_to_english(client):
    body = client.get("/api/config").json()
    assert body["language"] == "en"
    assert body["languages"] == ["en", "hinglish", "hi"]


def test_config_language_env(client, monkeypatch):
    monkeypatch.setenv("APP_LANGUAGE", "hi")
    assert client.get("/api/config").json()["language"] == "hi"
    monkeypatch.setenv("APP_LANGUAGE", "klingon")
    assert client.get("/api/config").json()["language"] == "en"


def test_english_flow(client):
    first = _post(client, "two kilo atta, one Parle-G, three Amul milk")
    assert len(first["bill"]["lines"]) == 3
    assert first["bill"]["payable"] == "178.00"
    assert first["speech"] == "Added 3 items"
    assert first["bill"]["speech_total"] == "Total 178 rupees"

    fixed = _post(client, "no, two milk")
    assert fixed["parsed"]["action"] == "update"
    assert fixed["bill"]["payable"] == "150.00"

    soap = _post(client, "add one soap")
    assert soap["speech"] == "Which one?"

    total = _post(client, "what's the total")
    assert total["speech"] == "Total 150 rupees"

    share = _post(client, "send the bill")
    assert share["parsed"]["action"] == "share"
    assert "Total ₹150" in share["bill"]["whatsapp_text"]


def test_hindi_devanagari_flow(client):
    first = _post(client, "दो किलो आटा, एक पारले-जी, तीन अमूल दूध", lang="hi")
    assert len(first["bill"]["lines"]) == 3
    assert first["bill"]["payable"] == "178.00"
    assert first["bill"]["speech_total"] == "कुल 178 रुपये"
    fixed = _post(client, "नहीं, दो दूध", lang="hi")
    assert fixed["bill"]["payable"] == "150.00"
    soap = _post(client, "और एक साबुन", lang="hi")
    assert soap["speech"] == "कौन सा वाला?"
    share = _post(client, "बिल भेजो", lang="hi")
    assert share["parsed"]["action"] == "share"
    assert "कुल ₹150" in share["bill"]["whatsapp_text"]


def test_hinglish_reply_unchanged(client):
    first = _post(client, "do kilo atta, ek Parle-G, teen Amul doodh", lang="hinglish")
    assert first["bill"]["speech_total"] == "Kul 178 rupaye"
    assert first["speech"] == "Teen cheezein jod di"


def test_query_param_language(client):
    bill = client.get("/api/bill?lang=hi").json()
    assert bill["speech_total"].startswith("कुल")


def test_english_parser_shapes():
    assert parse("a dozen eggs")["items"][0]["unit"] == "dozen"
    half = parse("half a kilo sugar")["items"][0]
    assert str(half["qty"]) == "0.5" and half["name"] == "sugar"
    made = parse("make it two milk")
    assert made["action"] == "update" and made["items"][0]["name"] == "milk"
    removed = parse("remove the soap")
    assert removed["action"] == "remove" and removed["items"][0]["name"] == "soap"
    assert parse("share bill")["action"] == "share"
    assert parse("how much is it")["action"] == "query"
    mixed = parse("one and a half kilo sugar")["items"][0]
    assert str(mixed["qty"]) == "1.5" and mixed["name"] == "sugar"
    two = parse("add two packets of maggi and one soap")
    assert [(row["name"], str(row["qty"])) for row in two["items"]] == [("maggi", "2"), ("soap", "1")]


def test_hindi_parser_shapes():
    eggs = parse("१२ अंडे")["items"][0]
    assert str(eggs["qty"]) == "12"
    assert parse("साबुन हटाओ")["action"] == "remove"
    assert parse("कितना हुआ")["action"] == "query"
    rows = parse("पाँच किलो चावल और दो लीटर तेल")["items"]
    assert [(r["name"], str(r["qty"]), r["unit"]) for r in rows] == [("chawal", "5", "kg"), ("tel", "2", "l")]
