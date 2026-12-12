"""The language switcher is on-screen only. Listening and speaking follow the utterance."""

import json

from app.i18n import reset_lang, set_lang
from app.langdetect import detect_lang
from app.stt import transcribe
from app.tts import INSTRUCTIONS, _CACHE


class _Response:
    def __init__(self, payload=None, content=b"ID3"):
        self.status_code = 200
        self.content = content
        self.text = ""
        self._payload = payload or {}

    def json(self):
        return self._payload


def test_detector_english_hinglish_and_devanagari():
    assert detect_lang("two kilo atta, one Parle-G, three Amul milk", fallback="hi") == "en"
    assert detect_lang("no, two milk", fallback="hi") == "en"
    assert detect_lang("what's the total", fallback="hinglish") == "en"
    assert detect_lang("Which item do you want 2 of?", fallback="hi") == "en"
    assert detect_lang("do kilo atta, ek Parle-G, teen Amul doodh", fallback="en") == "hinglish"
    assert detect_lang("nahi, do doodh", fallback="en") == "hinglish"
    assert detect_lang("kitna hua", fallback="en") == "hinglish"
    assert detect_lang("bill bhejo", fallback="en") == "hinglish"
    assert detect_lang("दो किलो आटा, एक पारले-जी, तीन अमूल दूध", fallback="en") == "hi"
    assert detect_lang("नहीं, दो दूध", fallback="en") == "hi"
    assert detect_lang("और एक साबुन", fallback="en") == "hi"
    # A number, a skip, or a brand alone keeps the fallback.
    assert detect_lang("90", fallback="hi") == "hi"
    assert detect_lang("skip", fallback="hinglish") == "hinglish"
    assert detect_lang("Maggi", fallback="en") == "en"
    assert detect_lang("atta", fallback="hi") == "hi"
    assert detect_lang("", fallback="hinglish") == "hinglish"


def _capture(monkeypatch, module):
    seen: list[dict] = []

    def fake_post(url, headers=None, data=None, files=None, timeout=None, json=None):
        seen.append({"url": url, "data": dict(data or {}), "json": dict(json or {})})
        if "sarvam.ai" in url:
            return _Response({"transcript": "do kilo atta"})
        if "/audio/speech" in url:
            return _Response(content=b"ID3fake-mp3")
        return _Response({"text": "do kilo atta"})

    monkeypatch.setattr(f"{module}.httpx.post", fake_post)
    return seen


def test_openai_stt_accepts_every_language(monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-not-a-secret")
    monkeypatch.setenv("STT_MODEL", "gpt-transcribe")
    seen = _capture(monkeypatch, "app.stt")
    for lang in ("en", "hinglish", "hi"):
        token = set_lang(lang)
        try:
            assert transcribe(b"abc", "clip.webm", "audio/webm", None) == "do kilo atta"
        finally:
            reset_lang(token)
    assert seen[0]["data"] == seen[1]["data"] == seen[2]["data"]
    body = seen[0]["data"]
    assert body["languages[]"] == ["en", "hi"]
    assert "language" not in body
    assert "Parle-G" in body["keywords[]"]
    assert "दो किलो आटा" in body["prompt"]
    assert "do kilo atta" in body["prompt"]
    assert "two kilo atta" in body["prompt"]
    assert "Bearer test-not-a-secret" not in json.dumps(body)


def test_openai_stt_http_ignores_the_dropdown(client, monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-not-a-secret")
    monkeypatch.setenv("STT_MODEL", "gpt-transcribe")
    seen = _capture(monkeypatch, "app.stt")
    for lang in ("en", "hinglish", "hi"):
        response = client.post(
            "/api/stt",
            files={"file": ("clip.webm", b"abc", "audio/webm")},
            headers={"X-Bill-Lang": lang},
        )
        assert response.status_code == 200, response.text
        assert response.json()["text"] == "do kilo atta"
    assert seen[0]["data"] == seen[1]["data"] == seen[2]["data"]
    assert seen[0]["data"]["languages[]"] == ["en", "hi"]
    assert "Parle-G" in seen[0]["data"]["keywords[]"]


def test_legacy_openai_stt_does_not_pin_one_language(monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-not-a-secret")
    monkeypatch.setenv("STT_MODEL", "whisper-1")
    seen = _capture(monkeypatch, "app.stt")
    for lang in ("en", "hi"):
        token = set_lang(lang)
        try:
            transcribe(b"abc", "clip.webm", "audio/webm", None)
        finally:
            reset_lang(token)
    assert seen[0]["data"] == seen[1]["data"]
    body = seen[0]["data"]
    assert "language" not in body
    assert "languages[]" not in body
    assert "Parle-G" in body["prompt"]
    assert "Hinglish" in body["prompt"]


def test_sarvam_stt_auto_detects_and_keeps_brand_hints(monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "test-not-a-secret")
    monkeypatch.delenv("SARVAM_LANGUAGE", raising=False)
    monkeypatch.delenv("SARVAM_MODE", raising=False)
    seen = _capture(monkeypatch, "app.stt")
    for lang in ("en", "hinglish", "hi"):
        token = set_lang(lang)
        try:
            assert transcribe(b"abc", "clip.webm", "audio/webm", None) == "do kilo atta"
        finally:
            reset_lang(token)
    assert seen[0]["data"] == seen[1]["data"] == seen[2]["data"]
    body = seen[0]["data"]
    assert body["language_code"] == "unknown"
    assert body["mode"] == "transcribe"
    assert "Parle-G" in json.loads(body["keyterms"])
    monkeypatch.setenv("SARVAM_LANGUAGE", "hi-IN")
    monkeypatch.setenv("SARVAM_MODE", "codemix")
    transcribe(b"abc", "clip.webm", "audio/webm", None)
    assert seen[-1]["data"]["language_code"] == "hi-IN"
    assert seen[-1]["data"]["mode"] == "codemix"


def _say(client, text, lang):
    response = client.post("/api/bill/utterance", json={"text": text}, headers={"X-Bill-Lang": lang})
    assert response.status_code == 200, response.text
    return response.json()


def test_screen_follows_header_and_voice_follows_the_utterance(client):
    client.post("/api/bill/new")
    hindi = _say(client, "दो किलो आटा, एक पारले-जी, तीन अमूल दूध", "en")
    assert hindi["speech"] == "Added 3 items"
    assert hindi["spoken"] == "3 चीज़ें जोड़ दीं"
    assert hindi["speech_lang"] == "hi"
    assert hindi["bill"]["speech_total"] == "Total 178 rupees"
    soap = _say(client, "और एक साबुन", "en")
    assert soap["speech"] == "Which one?"
    assert soap["spoken"] == "कौन सा वाला?"

    client.post("/api/bill/new")
    hinglish = _say(client, "do kilo atta, ek Parle-G, teen Amul doodh", "hi")
    assert hinglish["speech"] == "3 चीज़ें जोड़ दीं"
    assert hinglish["spoken"] == "Teen cheezein jod di"
    assert hinglish["speech_lang"] == "hinglish"
    assert hinglish["bill"]["speech_total"].startswith("कुल")
    follow = _say(client, "kitna hua", "en")
    assert follow["speech"] == "Total 178 rupees"
    assert follow["spoken"] == "Kul 178 rupaye"
    assert follow["speech_lang"] == "hinglish"

    client.post("/api/bill/new")
    english = _say(client, "two kilo atta, one Parle-G, three Amul milk", "hinglish")
    assert english["speech"] == "Teen cheezein jod di"
    assert english["spoken"] == "Added 3 items"
    assert english["speech_lang"] == "en"
    assert english["bill"]["speech_total"] == "Kul 178 rupaye"
    client.post("/api/bill/new")
    question = _say(client, "आटा", "en")
    assert question["speech"] == "How many kilos of Aashirvaad Atta?"
    assert question["spoken"] == "कितने किलो Aashirvaad Atta?"
    assert question["speech_lang"] == "hi"
    assert question["clarify"]["question"] == question["speech"]
    # "3" has no language of its own, so the voice falls back to the dropdown.
    answered = client.post(
        "/api/bill/utterance",
        json={"text": "3", "context": question["clarify"]["context"]},
        headers={"X-Bill-Lang": "en"},
    ).json()
    assert answered["speech_lang"] == "en"
    assert answered["speech"] == answered["spoken"] == "Added one item"


def test_tts_uses_the_phrase_language_not_the_dropdown(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-not-a-secret")
    monkeypatch.delenv("TTS_MODEL", raising=False)
    _CACHE.clear()
    seen = _capture(monkeypatch, "app.tts")

    def speak(text, header, lang=None):
        body = {"text": text, "lang": lang} if lang else {"text": text}
        response = client.post("/api/tts", json=body, headers={"X-Bill-Lang": header})
        assert response.status_code == 200, response.text
        assert response.content.startswith(b"ID3")
        assert b"test-not-a-secret" not in response.content

    speak("Added 3 items", "hi")
    assert "Indian English" in seen[-1]["json"]["instructions"]
    speak("Teen cheezein jod di", "en")
    assert "Hinglish" in seen[-1]["json"]["instructions"]
    speak("3 चीज़ें जोड़ दीं", "en")
    assert "हिंदी" in seen[-1]["json"]["instructions"]
    # Explicit lang wins, which is how the counter asks for the detected voice.
    speak("Added 3 items", "en", lang="hi")
    assert seen[-1]["json"]["instructions"] == INSTRUCTIONS["hi"]
    # Nothing to detect: the on-screen language is the fallback.
    speak("90", "hi")
    assert seen[-1]["json"]["instructions"] == INSTRUCTIONS["hi"]
    speak("90", "en")
    assert seen[-1]["json"]["instructions"] == INSTRUCTIONS["en"]
