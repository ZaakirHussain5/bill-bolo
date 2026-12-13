"""Retractions through the WhatsApp webhook, as text messages and as transcribed voice notes.

WhatsApp parses with the rules parser and bills each finished message straight away,
so a retraction has to work inside the same message as the adds.
"""

import itertools
import json

import pytest

from app.whatsapp.deps import Deps, set_deps
from app.whatsapp.graph import CaptureGraph
from app.whatsapp.payloads import text_payload, voice_payload
from app.whatsapp.store import MemoryStore

_ids = itertools.count(1)


@pytest.fixture(autouse=True)
def _reset_deps():
    yield
    set_deps(None)


def _install(monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "en")
    monkeypatch.setenv("WHATSAPP_SIMULATOR", "")
    store, graph, scripts = MemoryStore(), CaptureGraph(), []

    def transcribe(audio, filename, content_type, db):
        return scripts.pop(0)

    set_deps(Deps(store=store, graph=graph, transcribe=transcribe))
    return graph, scripts


def _send(client, graph, scripts, mode, text):
    from app.whatsapp.signature import sign

    n = next(_ids)
    phone = "9197000%05d" % (n // 1)
    if mode == "voice":
        graph.media["media-%d" % n] = (b"OggSvoice-note", "audio/ogg; codecs=opus")
        scripts.append(text)
        payload = voice_payload(phone, "media-%d" % n, "wamid.R.%d" % n)
    else:
        payload = text_payload(phone, text, "wamid.R.%d" % n)
    body = json.dumps(payload).encode()
    before = len(graph.sent)
    response = client.post(
        "/api/whatsapp/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(body, "app-secret")},
    )
    assert response.status_code == 200
    sent = graph.sent[before:]
    texts = " ".join(item["body"] for item in sent if item["type"] == "text")
    billed = any(item["type"] == "document" for item in sent)
    return texts, billed


# Each message should bill rice only: Parle G was taken back in the same message.
REMOVED = [
    "2 parle G,1 packet rice, no I don't want Parle G",  # the final-demo sentence
    "2 parle G, 1 packet rice, no I don\u2019t want Parle G",
    "2 Parle-G, 1 packet rice. No, I don't want Parle-G.",  # speech-to-text sentence punctuation
    "Two Parle-G, one packet rice. No, I don't want Parle-G.",
    "2 Parle G 1 packet rice no I don't want Parle G",  # speech-to-text with no punctuation
    "2 Parle G, 1 packet rice, no, I don't want Parle G",
    "2 parle G, 1 packet rice, I don't want Parle G",
    "2 parle G, 1 packet rice, cancel Parle G",
    "2 parle G, 1 packet rice, remove Parle G",
    "2 parle G. 1 packet rice. Remove Parle G.",
    "2 parle G 1 packet rice remove parle G",
    "2 parle G, 1 packet rice, Parle G nahi chahiye",
    "2 parle G, 1 packet rice, Parle G mat do",
    "2 parle G, 1 packet rice, Parle G hata do",
    "2 parle G, 1 packet rice, \u092a\u093e\u0930\u094d\u0932\u0947 \u091c\u0940 \u0928\u0939\u0940\u0902 \u091a\u093e\u0939\u093f\u090f",
    "\u0926\u094b \u092a\u093e\u0930\u094d\u0932\u0947 \u091c\u0940, \u090f\u0915 \u092a\u0948\u0915\u0947\u091f \u091a\u093e\u0935\u0932\u0964 \u0928\u0939\u0940\u0902, \u092e\u0941\u091d\u0947 \u092a\u093e\u0930\u094d\u0932\u0947 \u091c\u0940 \u0928\u0939\u0940\u0902 \u091a\u093e\u0939\u093f\u092f\u0947\u0964",
]


@pytest.mark.parametrize("mode", ["text", "voice"])
@pytest.mark.parametrize("text", REMOVED)
def test_retraction_in_same_message_removes_parle_g(client, monkeypatch, mode, text):
    graph, scripts = _install(monkeypatch)
    reply, billed = _send(client, graph, scripts, mode, text)
    assert billed, reply
    assert ("Sona Masoori Rice" in reply) or ("\u091a\u093e\u0935\u0932" in reply), reply
    assert "Parle" not in reply and "\u092a\u093e\u0930\u094d\u0932\u0947" not in reply, reply
    assert "\u20b958.00" in reply, reply


@pytest.mark.parametrize("mode", ["text", "voice"])
def test_negating_an_item_not_in_the_order_keeps_the_bill(client, monkeypatch, mode):
    graph, scripts = _install(monkeypatch)
    reply, billed = _send(client, graph, scripts, mode, "2 parle G, 1 packet rice, don't want Maggi")
    assert billed, reply
    assert "Parle-G" in reply and "Sona Masoori Rice" in reply, reply
    assert "Maggi" not in reply, reply
    assert "\u20b978.00" in reply, reply
