"""Real voice-note transcripts through the WhatsApp webhook, not only the parser."""

import json

import pypdfium2 as pdfium

from app.whatsapp.deps import Deps, set_deps
from app.whatsapp.graph import CaptureGraph
from app.whatsapp.payloads import text_payload, voice_payload
from app.whatsapp.signature import sign
from app.whatsapp.store import MemoryStore


def _install(monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    monkeypatch.setenv("LLM_PROVIDER", "")
    store = MemoryStore()
    graph = CaptureGraph()
    scripts: list[str] = []

    def transcribe(audio, filename, content_type, db):
        return scripts.pop(0)

    set_deps(Deps(store=store, graph=graph, transcribe=transcribe))
    return graph, scripts


def _post(client, payload):
    body = json.dumps(payload).encode()
    response = client.post(
        "/api/whatsapp/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(body, "app-secret")},
    )
    assert response.status_code == 200
    return response


def _onboard(client, phone, lang):
    _post(client, text_payload(phone, "hi", f"hi-{phone}"))
    _post(client, text_payload(phone, lang, f"lang-{phone}"))


def _voice(client, graph, scripts, phone, transcript, mid):
    scripts.append(transcript)
    graph.media[mid] = (b"OggSvoice", "audio/ogg; codecs=opus")
    graph.sent.clear()
    _post(client, voice_payload(phone, mid, mid))
    return _reply(graph)


def _text(client, graph, phone, text, mid):
    graph.sent.clear()
    _post(client, text_payload(phone, text, mid))
    return _reply(graph)


def _reply(graph):
    parts = []
    pdf = b""
    for item in graph.sent:
        if item["type"] == "text":
            parts.append(item["body"])
        elif item["type"] == "document":
            pdf = item["pdf"]
            parts.append(item["filename"])
    return "\n".join(parts), pdf


def _pdf_text(pdf: bytes) -> str:
    doc = pdfium.PdfDocument(pdf)
    return doc[0].get_textpage().get_text_bounded()


def test_retraction_inside_the_note(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000001"
    _onboard(client, phone, "lang_en")
    reply, _ = _voice(client, graph, scripts, phone, "2 Parle G, 1 packet rice, no I don't want Parle G", "v1")
    assert "Parle-G" not in reply
    assert "Rice" in reply
    assert "draft bill" in reply.lower()


def test_quantity_change_inside_the_note(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000002"
    _onboard(client, phone, "lang_hinglish")
    reply, _ = _voice(client, graph, scripts, phone, "do kilo atta, ek Maggi, atta teen kilo kar do", "v2")
    assert "3" in reply and "Atta" in reply
    assert "Maggi" in reply
    assert "₹126.00" in reply


def test_nahi_quantity_correction(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000003"
    _onboard(client, phone, "lang_hinglish")
    reply, _ = _voice(client, graph, scripts, phone, "paanch ande, nahi chhe", "v3")
    assert "Eggs" in reply
    assert "6" in reply
    assert "₹42.00" in reply


def test_remove_one_item_while_adding_another(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000004"
    _onboard(client, phone, "lang_en")
    reply, _ = _voice(client, graph, scripts, phone, "2 parle g aur 1 kilo atta, parle g hatao, 1 maggi daalo", "v4")
    assert "Parle-G" not in reply
    assert "Atta" in reply and "Maggi" in reply


def test_cancel_the_whole_note(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000005"
    _onboard(client, phone, "lang_en")
    reply, pdf = _voice(client, graph, scripts, phone, "do kilo atta, ek parle g, rehne do", "v5")
    assert "Atta" not in reply
    assert pdf == b""
    reply, pdf = _voice(client, graph, scripts, phone, "do kilo atta, cancel", "v6")
    assert "draft" not in reply.lower()
    assert pdf == b""


def test_spoken_rates_are_used(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    cases = [
        ("919860000011", "atta 10 kilo 45 rupaye kilo", "₹45.00", "₹450.00"),
        ("919860000012", "do Parle G 10 rupaye wale", "₹10.00", "₹20.00"),
        ("919860000013", "rice 60 per kg 2 kg", "₹60.00", "₹120.00"),
        ("919860000014", "atta das kilo paintalis rupaye kilo", "₹45.00", "₹450.00"),
        ("919860000015", "do kilo atta 90 rupaye", "₹90.00", "₹180.00"),
        ("919860000016", "2 kilo atta for 90 rupaye", "₹45.00", "₹90.00"),
    ]
    for phone, note, rate, total in cases:
        _onboard(client, phone, "lang_en")
        reply, _ = _voice(client, graph, scripts, phone, note, f"v-{phone}")
        assert rate in reply, reply
        assert total in reply, reply
        assert "rate" not in reply.lower()


def test_customer_details_on_draft_and_pdf(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000021"
    _onboard(client, phone, "lang_hinglish")
    reply, _ = _voice(client, graph, scripts, phone, "Ramesh ke liye bill banao, 2 kg chawal", "v21")
    assert "Ramesh" in reply
    assert "Rice" in reply or "Chawal" in reply
    reply, pdf = _text(client, graph, phone, "haan", "yes-21")
    assert pdf.startswith(b"%PDF")
    assert "Ramesh" in _pdf_text(pdf)

    phone = "919860000022"
    _onboard(client, phone, "lang_en")
    reply, _ = _voice(
        client, graph, scripts, phone, "bill for Sharma ji, phone 9811122233, address 12 MG Road, 2 kilo atta", "v22"
    )
    assert "Sharma Ji" in reply
    assert "9811122233" in reply
    assert "12 MG Road" in reply
    reply, pdf = _text(client, graph, phone, "yes", "yes-22")
    text = _pdf_text(pdf)
    assert "Sharma Ji" in text and "9811122233" in text and "12 MG Road" in text


def test_bill_without_customer_details_still_works(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000023"
    _onboard(client, phone, "lang_en")
    reply, _ = _voice(client, graph, scripts, phone, "2 kilo atta", "v23")
    assert "Atta" in reply
    reply, pdf = _text(client, graph, phone, "yes", "yes-23")
    assert pdf.startswith(b"%PDF")


def test_combo_rate_retraction_and_customer(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000024"
    _onboard(client, phone, "lang_en")
    reply, _ = _voice(
        client,
        graph,
        scripts,
        phone,
        "Ramesh ke liye bill, atta 2 kilo 45 rupaye kilo, 2 Parle G, no I don't want Parle G, phone 9811122233",
        "v24",
    )
    assert "Ramesh" in reply and "9811122233" in reply
    assert "₹45.00" in reply and "₹90.00" in reply
    assert "Parle-G" not in reply


def test_hindi_retraction_in_hindi(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000025"
    _onboard(client, phone, "lang_hi")
    reply, _ = _voice(client, graph, scripts, phone, "दो किलो आटा, एक पारले जी, नहीं मुझे पारले जी नहीं चाहिए", "v25")
    assert "पारले" not in reply and "Parle" not in reply
    assert "आटा" in reply or "Atta" in reply
    assert "ड्राफ्ट" in reply


def test_correction_after_draft_then_edit_confirmed_bill(client, monkeypatch):
    graph, scripts = _install(monkeypatch)
    phone = "919860000026"
    _onboard(client, phone, "lang_hinglish")
    reply, _ = _voice(client, graph, scripts, phone, "do kilo atta, ek Parle G", "v26")
    assert "Parle-G" in reply
    reply, _ = _voice(client, graph, scripts, phone, "nahi Parle G nahi chahiye", "v27")
    assert "Parle-G" not in reply
    assert reply.count("Aashirvaad Atta") == 1
    reply, pdf = _text(client, graph, phone, "haan", "yes-26")
    assert pdf.startswith(b"%PDF")
    _text(client, graph, phone, "edit", "edit-26")
    reply, _ = _voice(client, graph, scripts, phone, "atta teen kilo kar do", "v28")
    assert "3" in reply
    reply, pdf = _text(client, graph, phone, "haan", "yes-27")
    assert pdf.startswith(b"%PDF")
    assert "3" in _pdf_text(pdf)
