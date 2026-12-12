"""The model never sees the discount words, and a slow model does not block the bill."""

from app.llm import start_parse


def test_start_parse_attaches_the_rule_discount(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    seen = []

    def fake_request(text, hint, provider):
        seen.append(text)
        return {"action": "add", "items": [{"name": "Parle-G", "qty": 1, "unit": None, "heard": text}]}

    monkeypatch.setattr("app.llm._llm_request", fake_request)
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        parsed, provider = start_parse("ek parle g aur 10 percent discount", db).result()
        assert provider == "openai"
        assert seen == ["ek parle g"]
        assert parsed["discount"] == {"kind": "percent", "value": "10"}
        assert [item["name"] for item in parsed["items"]] == ["Parle-G"]

        only, provider = start_parse("fifty rupees discount do", db).result()
        assert provider == "rules" and only["action"] == "discount"
        assert len(seen) == 1
    finally:
        db.close()


def test_model_failure_falls_back_to_rules(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")

    def broken(text, hint, provider):
        raise RuntimeError("model down")

    monkeypatch.setattr("app.llm._llm_request", broken)
    body = client.post("/api/bill/utterance", json={"text": "do kilo atta"}).json()
    assert body["parser"] == "rules"
    assert [line["name"] for line in body["bill"]["lines"]] == ["Aashirvaad Atta"]
