"""Spoken replies stay off when no key is configured. The key is never returned."""


def test_tts_without_a_key_is_unavailable(client):
    response = client.post("/api/tts", json={"text": "Added atta"})
    assert response.status_code == 503
    assert "key" not in response.text.lower()
    assert "sk-" not in response.text
