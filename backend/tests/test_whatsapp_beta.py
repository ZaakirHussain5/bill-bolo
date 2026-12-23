"""WhatsApp-only beta: onboarding, draft, confirm, edit, reports, trial, admin."""

import json

from app.whatsapp.deps import Deps, set_deps
from app.whatsapp.graph import CaptureGraph
from app.whatsapp.payloads import text_payload
from app.whatsapp.signature import sign
from app.whatsapp.store import MemoryStore

PHONE = "919811122233"


def _install(monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    monkeypatch.setenv("WHATSAPP_LANGUAGE", "en")
    store = MemoryStore()
    graph = CaptureGraph()
    set_deps(Deps(store=store, graph=graph, transcribe=lambda *args: ""))
    return store, graph


def _post(client, text, mid, phone=PHONE):
    body = json.dumps(text_payload(phone, text, mid)).encode()
    return client.post(
        "/api/whatsapp/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(body, "app-secret")},
    )


def _texts(graph):
    return [item.get("body") or "" for item in graph.sent if item["type"] in {"text", "buttons"}]


def _docs(graph):
    return [item for item in graph.sent if item["type"] == "document"]


def _onboard(client, phone=PHONE, lang="lang_en"):
    assert _post(client, "hi", f"wamid.hi.{phone}", phone).status_code == 200
    assert _post(client, lang, f"wamid.lang.{phone}", phone).status_code == 200


def test_hi_asks_for_a_language(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    assert _post(client, "hello", "wamid.hello").status_code == 200
    buttons = [item for item in graph.sent if item["type"] == "buttons"]
    assert buttons
    titles = [title for _id, title in buttons[0]["buttons"]]
    assert "English" in titles
    assert "Hinglish" in titles


def test_first_message_that_is_not_a_greeting_asks_for_hi(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _post(client, "two kilo atta", "wamid.early")
    assert any("hi" in text.lower() for text in _texts(graph))
    assert _docs(graph) == []


def test_language_choice_explains_the_free_bills(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _onboard(client, lang="lang_hi")
    joined = "\n".join(_texts(graph))
    assert "5" in joined
    assert "वॉइस" in joined or "वॉइस नोट" in joined


def test_draft_then_yes_sends_the_pdf(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _onboard(client)
    graph.sent.clear()
    _post(client, "two kilo atta, one Parle-G, three Amul milk", "wamid.order")
    assert _docs(graph) == []
    assert any("draft" in text.lower() or "178" in text for text in _texts(graph))
    _post(client, "yes", "wamid.yes")
    assert len(_docs(graph)) == 1
    assert _docs(graph)[0]["pdf"].startswith(b"%PDF")


def test_correction_before_confirm_removes_parle_g(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _onboard(client)
    _post(client, "two kilo atta, one Parle-G", "wamid.order")
    graph.sent.clear()
    _post(client, "no I don't want Parle G", "wamid.fix")
    draft = "\n".join(_texts(graph))
    assert "Parle-G" not in draft
    assert "Atta" in draft or "atta" in draft.lower()
    _post(client, "haan", "wamid.yes")
    assert len(_docs(graph)) == 1


def test_edit_quantity_and_resend(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _onboard(client)
    _post(client, "two kilo atta", "wamid.order")
    _post(client, "yes", "wamid.yes")
    graph.sent.clear()
    _post(client, "edit", "wamid.edit")
    _post(client, "atta quantity 3", "wamid.qty")
    _post(client, "yes", "wamid.send")
    assert _docs(graph)
    assert _docs(graph)[-1]["pdf"].startswith(b"%PDF")


def test_reports_in_chat(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _onboard(client)
    _post(client, "two kilo atta", "wamid.order")
    _post(client, "yes", "wamid.yes")
    graph.sent.clear()
    _post(client, "today sales", "wamid.report")
    answer = "\n".join(_texts(graph))
    assert "Today" in answer
    assert "1 bill" in answer


def test_sixth_bill_is_refused_until_admin_grants_more(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _onboard(client)
    for index in range(5):
        _post(client, "one Parle-G", f"wamid.b{index}")
        _post(client, "yes", f"wamid.y{index}")
    graph.sent.clear()
    _post(client, "one Parle-G", "wamid.sixth")
    _post(client, "yes", "wamid.sixth-yes")
    assert any("trial is over" in text.lower() for text in _texts(graph))
    assert _docs(graph) == []

    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "beta-admin-pass")
    denied = client.get("/api/admin/customers")
    assert denied.status_code == 401
    login = client.post("/api/admin/login", json={"email": "admin@example.com", "password": "beta-admin-pass"})
    assert login.status_code == 200, login.text
    grant = client.post("/api/admin/grant", json={"phone": PHONE, "extra": 2})
    assert grant.status_code == 200, grant.text
    graph.sent.clear()
    _post(client, "one Parle-G", "wamid.seventh")
    _post(client, "yes", "wamid.seventh-yes")
    assert _docs(graph)


def test_language_can_be_changed_later(client, monkeypatch):
    _store, graph = _install(monkeypatch)
    _onboard(client)
    graph.sent.clear()
    _post(client, "language", "wamid.lang")
    assert any(item["type"] == "buttons" for item in graph.sent)
    _post(client, "lang_hi", "wamid.hi2")
    assert any("वॉइस" in text or "बिल" in text for text in _texts(graph))


def test_admin_login_rejects_a_wrong_password(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "beta-admin-pass")
    bad = client.post("/api/admin/login", json={"email": "admin@example.com", "password": "nope"})
    assert bad.status_code == 401
    assert client.get("/api/admin/activity").status_code == 401
