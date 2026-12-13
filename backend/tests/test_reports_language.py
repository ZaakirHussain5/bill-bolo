"""Reports "Talk to your data" answers follow the language of the question, whatever the app's
selected language is. Only a question with no detectable language uses the selected language."""

import re

import pytest

from app.reports import question_lang

DEVANAGARI = re.compile(r"[\u0900-\u097F]")


@pytest.fixture()
def sample(client, monkeypatch):
    monkeypatch.setenv("DEMO_REPORTS", "1")
    from app.db import SessionLocal
    from app.sample_shop import seed_sample_shop

    db = SessionLocal()
    try:
        seed_sample_shop(db)
    finally:
        db.close()
    return client


def ask(client, question, ui=None, preset="last_month"):
    headers = {"X-Bill-Lang": ui} if ui else {}
    res = client.post("/api/reports/ask", json={"question": question, "preset": preset}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def numbers(text):
    return sorted(tok.strip(".,") for tok in re.findall(r"\d[\d,.]*", text.replace("₹", "")))


EN = "Show sales for last month"
HINGLISH = "pichle mahine kitni bikri hui"
HINDI = "पिछले महीने कितनी बिक्री हुई"


def test_question_language_detection():
    for q in (EN, "Which item sold the most", "sales", "revenue this week", "GST"):
        assert question_lang(q, "hi") == "en", q
    for q in (HINGLISH, "kis din sabse zyada bikri hui", "konsa item sabse kam bika", "sales dikhao", "GST kitna hua"):
        assert question_lang(q, "en") == "hinglish", q
        assert question_lang(q, "hi") == "hinglish", q
    for q in (HINDI, "सबसे ज्यादा बिकने वाला item कौन सा है"):
        assert question_lang(q, "en") == "hi", q
    for q in ("123", "Maggi"):
        assert question_lang(q, "hi") == "hi" and question_lang(q, "en") == "en", q


@pytest.mark.parametrize("ui", ["en", "hinglish", "hi"])
def test_fast_path_answers_in_the_question_language(sample, ui):
    en = ask(sample, EN, ui)
    hinglish = ask(sample, HINGLISH, ui)
    hindi = ask(sample, HINDI, ui)
    assert en["path"] == hinglish["path"] == hindi["path"] == "fast"
    assert (en["speech_lang"], hinglish["speech_lang"], hindi["speech_lang"]) == ("en", "hinglish", "hi")
    assert not DEVANAGARI.search(en["speech"]) and not DEVANAGARI.search(hinglish["speech"])
    assert DEVANAGARI.search(hindi["speech"]) and DEVANAGARI.search(hindi["headline"])
    assert "rupees" in en["speech"].lower() or "₹" in en["speech"]
    # Same figures in every language.
    assert numbers(en["speech"]) == numbers(hinglish["speech"]) == numbers(hindi["speech"])
    assert numbers(en["headline"]) == numbers(hinglish["headline"]) == numbers(hindi["headline"])
    assert en["table"]["rows"] and len(en["table"]["rows"]) == len(hindi["table"]["rows"])


def test_mismatch_app_english_hindi_question(sample):
    body = ask(sample, "सबसे ज्यादा कौन सा item बिका?", ui="en")
    assert body["path"] == "fast" and body["speech_lang"] == "hi"
    assert DEVANAGARI.search(body["speech"])


def test_mismatch_app_hindi_english_question(sample):
    body = ask(sample, "Which item sold the most?", ui="hi")
    assert body["path"] == "fast" and body["speech_lang"] == "en"
    assert not DEVANAGARI.search(body["speech"]) and not DEVANAGARI.search(body["headline"])


def test_mismatch_hinglish_both_ways(sample):
    assert ask(sample, "sabse zyada kya bika", ui="en")["speech_lang"] == "hinglish"
    body = ask(sample, HINGLISH, ui="hi")
    assert body["speech_lang"] == "hinglish" and not DEVANAGARI.search(body["speech"])


def test_no_language_question_uses_the_selected_language(sample):
    assert ask(sample, "123", ui="hi")["speech_lang"] == "hi"
    assert ask(sample, "123", ui="en")["speech_lang"] == "en"


def test_refused_answers_follow_the_question_language(sample, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    hindi = ask(sample, "स्टॉक में क्या कम है?", ui="en")
    assert hindi["speech_lang"] == "hi" and DEVANAGARI.search(hindi["speech"])
    english = ask(sample, "What is running low?", ui="hi")
    assert english["speech_lang"] == "en" and not DEVANAGARI.search(english["speech"])


def _fake_model(seen):
    def fake(question, _dialect, _error, lang, span=None):
        seen.append(lang)
        words = {
            "en": "In {period} your busiest hour was {hour}, with {bill_count} bills.",
            "hinglish": "{period} mein sabse busy hour {hour} tha, {bill_count} bills ke saath.",
            "hi": "{period} में सबसे व्यस्त घंटा {hour} था, जिसमें {bill_count} बिल बने।",
        }[lang]
        return {
            "answerable": True,
            "sql": "SELECT hour, COUNT(*) AS bill_count FROM shop_bills GROUP BY hour ORDER BY bill_count DESC LIMIT 1",
            "reason": "",
            "headline": words,
            "chart": "none",
            "label_column": "",
            "value_column": "",
            "highlights": [],
        }

    return fake


@pytest.mark.parametrize(
    "question,ui,expected",
    [
        ("What was my busiest hour?", "hi", "en"),
        ("What was my busiest hour?", "en", "en"),
        ("sabse busy hour kaunsa tha", "en", "hinglish"),
        ("sabse busy hour kaunsa tha", "hi", "hinglish"),
        ("सबसे ज्यादा बिक्री किस घंटे में होती है?", "en", "hi"),
        ("सबसे ज्यादा बिक्री किस घंटे में होती है?", "hi", "hi"),
    ],
)
def test_model_path_gets_and_answers_in_the_question_language(sample, monkeypatch, question, ui, expected):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    seen = []
    monkeypatch.setattr("app.reports._complete", _fake_model(seen))
    body = ask(sample, question, ui)
    assert body["path"] == "sql"
    assert seen == [expected]
    assert body["speech_lang"] == expected
    if expected == "hi":
        assert DEVANAGARI.search(body["speech"]) and "बजे" in body["speech"]
    else:
        assert not DEVANAGARI.search(body["speech"])
        assert ("PM" in body["speech"] or "AM" in body["speech"])


def test_model_path_numbers_match_across_languages(sample, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    monkeypatch.setattr("app.reports._complete", _fake_model([]))
    answers = [ask(sample, q, ui)["speech"] for q, ui in (("What was my busiest hour?", "hi"), ("sabse busy hour kaunsa tha", "en"), ("सबसे ज्यादा बिक्री किस घंटे में होती है?", "en"))]
    counts = [re.findall(r"(\d+) (?:bills|बिल)", a) for a in answers]
    assert counts[0] == counts[1] == counts[2] and counts[0]


def test_tts_uses_the_answer_language(client, monkeypatch):
    """The TTS endpoint voices the text in the language the Reports panel sends it."""
    seen = []

    def fake(text, lang=None):
        seen.append((text, lang))
        return b"ID3fake"

    monkeypatch.setattr("app.main.synthesize", fake, raising=False)
    import app.tts

    monkeypatch.setattr(app.tts, "synthesize", fake)
    for lang in ("en", "hinglish", "hi"):
        res = client.post("/api/tts", json={"text": "answer", "lang": lang})
        assert res.status_code == 200
    assert [lang for _t, lang in seen] == ["en", "hinglish", "hi"]


def test_tts_picks_hindi_instructions_for_devanagari_without_a_language(monkeypatch):
    from app.tts import synthesize  # language falls back to detection of the text itself

    seen = {}
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    monkeypatch.setattr("app.tts._CACHE", type("C", (dict,), {"move_to_end": lambda self, k: None})())

    def fake_request(token, model, voice, phrase, instructions):
        seen[phrase] = instructions
        return b"mp3"

    monkeypatch.setattr("app.tts._request", fake_request)
    from app.tts import INSTRUCTIONS

    synthesize("पिछले महीने की बिक्री ₹100 थी")
    synthesize("Last month sales were ₹100")
    assert seen["पिछले महीने की बिक्री ₹100 थी"] == INSTRUCTIONS["hi"]
    assert seen["Last month sales were ₹100"] == INSTRUCTIONS["en"]
