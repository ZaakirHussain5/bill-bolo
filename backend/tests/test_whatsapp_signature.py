"""Webhook signature and the Meta verification handshake."""

import json

from app.whatsapp.payloads import text_payload
from app.whatsapp.signature import sign, signatures_match


def _post(client, payload, secret, header=None):
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if header is not None:
        headers["X-Hub-Signature-256"] = header
    elif secret:
        headers["X-Hub-Signature-256"] = sign(body, secret)
    return client.post("/api/whatsapp/webhook", content=body, headers=headers)


def test_valid_signature_is_accepted(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    response = _post(client, {"object": "whatsapp_business_account", "entry": []}, "app-secret")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_wrong_signature_is_rejected(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    response = _post(client, {"entry": []}, "app-secret", header=sign(b"{}", "other-secret"))
    assert response.status_code == 403


def test_missing_signature_is_rejected(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    body = b'{"entry":[]}'
    response = client.post(
        "/api/whatsapp/webhook",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 403


def test_tampered_body_is_rejected(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    payload = text_payload("919800011122", "two kilo atta", "wamid.1")
    body = json.dumps(payload).encode()
    signature = sign(body, "app-secret")
    tampered = body.replace(b"atta", b"rice")
    response = client.post(
        "/api/whatsapp/webhook",
        content=tampered,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": signature},
    )
    assert response.status_code == 403


def test_unsigned_is_rejected_without_the_dev_flag(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "")
    response = _post(client, {"entry": []}, secret="")
    assert response.status_code == 403


def test_unsigned_is_allowed_only_when_flagged(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "")
    monkeypatch.setenv("WHATSAPP_ALLOW_UNSIGNED", "1")
    response = _post(client, {"entry": []}, secret="")
    assert response.status_code == 200


def test_signature_helper_compares_the_full_header():
    body = b'{"hello":1}'
    secret = "s3cret"
    assert signatures_match(body, sign(body, secret), secret)
    assert not signatures_match(body, sign(body, secret)[7:], secret)
    assert not signatures_match(body, "sha256=" + "ab" * 32, secret)
    assert not signatures_match(body, "", secret)
    assert not signatures_match(body, sign(body, secret), "")


def test_verify_handshake_returns_the_challenge(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "bolo-verify")
    response = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "bolo-verify",
            "hub.challenge": "1158201444",
        },
    )
    assert response.status_code == 200
    assert response.text == "1158201444"
    assert response.headers["content-type"].startswith("text/plain")


def test_verify_handshake_rejects_a_bad_token(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "bolo-verify")
    response = client.get(
        "/api/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1158201444"},
    )
    assert response.status_code == 403


def test_verify_handshake_rejects_when_unset(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "")
    response = client.get(
        "/api/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"},
    )
    assert response.status_code == 403
