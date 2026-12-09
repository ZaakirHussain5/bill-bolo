#!/usr/bin/env python3
"""Post fake WhatsApp webhooks and print what Bill Bolo would reply.

No Meta app and no OPENAI_API_KEY. Speech-to-text is stubbed with the
transcript printed below; the payload itself is a normal voice-note webhook
(audio/ogg, voice: true). With a key, those same bytes go to gpt-transcribe.

    PYTHONPATH=backend python scripts/whatsapp_sim.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "whatsapp-sim.db"))
os.environ.setdefault("LLM_PROVIDER", "")
os.environ.setdefault("STT_PROVIDER", "browser")
os.environ.setdefault("UPI_VPA", "billbolo@upi")
os.environ.setdefault("UPI_PAYEE_NAME", "Bill Bolo")
os.environ["WHATSAPP_APP_SECRET"] = "simulator-secret"
os.environ["WHATSAPP_ALLOW_UNSIGNED"] = ""
os.environ["WHATSAPP_SIMULATOR"] = ""
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("SARVAM_API_KEY", None)

sys.path.insert(0, str(ROOT / "backend"))

import logging

logging.basicConfig(level=logging.INFO)

from fastapi.testclient import TestClient  # noqa: E402

from app.db import init_db  # noqa: E402

init_db()

from app.main import app  # noqa: E402
from app.whatsapp.deps import Deps, set_deps  # noqa: E402
from app.whatsapp.graph import CaptureGraph  # noqa: E402
from app.whatsapp.payloads import text_payload, voice_payload  # noqa: E402
from app.whatsapp.signature import sign  # noqa: E402
from app.whatsapp.store import MemoryStore  # noqa: E402

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("fontTools").setLevel(logging.WARNING)

SECRET = "simulator-secret"
PHONE = "919800011122"

SCENARIOS = [
    {
        "title": "Hindi voice note. Every item is in the catalogue, so there is no question.",
        "lang": "hi",
        "turns": [
            {"type": "audio", "transcript": "दो किलो आटा, एक पारले-जी, तीन अमूल दूध"},
        ],
    },
    {
        "title": "English voice note with an unknown price, then a text answer.",
        "lang": "en",
        "turns": [
            {"type": "audio", "transcript": "one kilo quinoa and two kilo atta"},
            {"type": "text", "text": "90"},
        ],
    },
]


def main() -> None:
    store = MemoryStore()
    graph = CaptureGraph()
    scripts: list[str] = []

    def transcribe(audio: bytes, filename: str, content_type: str | None, _db) -> str:
        if filename != "voice.ogg" or not audio.startswith(b"OggS"):
            raise RuntimeError("expected an ogg voice note")
        return scripts.pop(0)

    set_deps(Deps(store=store, graph=graph, transcribe=transcribe))
    client = TestClient(app)
    sent_at = 0
    hindi_pdf = b""

    for scenario in SCENARIOS:
        os.environ["WHATSAPP_LANGUAGE"] = scenario["lang"]
        print("=" * 72)
        print(scenario["title"])
        print("=" * 72)
        for index, turn in enumerate(scenario["turns"], start=1):
            message_id = f"wamid.{scenario['lang']}.{index}"
            if turn["type"] == "audio":
                media_id = f"media-{scenario['lang']}-{index}"
                graph.media[media_id] = (b"OggS" + b"\x00" * 24, "audio/ogg; codecs=opus")
                scripts.append(turn["transcript"])
                payload = voice_payload(PHONE, media_id, message_id)
                print(f"\nShopkeeper → voice note  (stubbed transcript: {turn['transcript']})")
            else:
                payload = text_payload(PHONE, turn["text"], message_id)
                print(f"\nShopkeeper → text: {turn['text']}")
            body = json.dumps(payload, ensure_ascii=False).encode()
            print("POST /api/whatsapp/webhook")
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            response = client.post(
                "/api/whatsapp/webhook",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Hub-Signature-256": sign(body, SECRET),
                },
            )
            print(f"← {response.status_code} {response.json()}")
            if response.status_code != 200:
                raise SystemExit("webhook rejected the signed payload")
        for item in graph.sent[sent_at:]:
            if item["type"] == "read":
                continue
            if item["type"] == "text":
                print("\nBill Bolo →")
                print(item["body"])
            elif item["type"] == "document":
                print(f"\nBill Bolo → document {item['filename']}  ({item['caption']})")
                if scenario["lang"] == "hi" and not hindi_pdf:
                    hindi_pdf = item["pdf"]
        sent_at = len(graph.sent)
        print()

    if not hindi_pdf:
        raise SystemExit("Hindi scenario did not produce a PDF")
    _write_screenshot(hindi_pdf)
    print("Wrote docs/screenshots/whatsapp-bill-hi.png")


def _write_screenshot(pdf: bytes) -> None:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf)
    image = doc[0].render(scale=3.2).to_pil().convert("RGB")
    gray = image.convert("L")
    # Crop the empty page below and beside the receipt.
    bbox = gray.point(lambda p: 0 if p > 248 else 255).getbbox()
    if bbox is None:
        cropped = image
    else:
        left, top, right, bottom = bbox
        pad = 48
        cropped = image.crop(
            (
                max(0, left - pad),
                max(0, top - pad),
                min(image.width, right + pad),
                min(image.height, bottom + pad),
            )
        )
    shot = ROOT / "docs" / "screenshots" / "whatsapp-bill-hi.png"
    cropped.save(shot)
    artifacts = Path("/opt/cursor/artifacts")
    artifacts.mkdir(parents=True, exist_ok=True)
    cropped.save(artifacts / "whatsapp-bill-hi.png")
    (artifacts / "whatsapp-bill-hi.pdf").write_bytes(pdf)


if __name__ == "__main__":
    main()
