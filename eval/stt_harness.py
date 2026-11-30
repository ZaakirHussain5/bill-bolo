"""Real-audio check: audio clip -> speech-to-text -> parser -> bill, per language.

Usage (from the repo root):
  STT_PROVIDER=openai OPENAI_API_KEY=... python eval/stt_harness.py          # in-process app
  python eval/stt_harness.py --base-url https://bill-bolo.vercel.app         # a running deployment
  python eval/stt_harness.py --provider local-whisper --whisper-model small  # offline baseline
Options: --variant clean|noisy|both (default both), --model to override STT_MODEL, --json out.json

Clips come from eval/make_audio.py (synthetic neural voices). They are cleaner than a real
shop counter, so a pass here is necessary, not sufficient. Never prints API keys.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
CASES = ROOT / "eval" / "stt_cases.json"
AUDIO = ROOT / "eval" / "audio"
LANG_NAMES = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi"}


def _client(base_url: str | None):
    if base_url:
        import httpx

        return httpx.Client(base_url=base_url, timeout=60.0)
    os.environ["DATABASE_PATH"] = str(Path(tempfile.mkdtemp(prefix="bb-stt-")) / "stt.db")
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    client.__enter__()
    return client


def _local_whisper(model_name: str):
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device="cpu", compute_type="int8")

    import subprocess

    import numpy as np

    def run(path: Path, lang: str) -> str:
        pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                             check=True, capture_output=True).stdout
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = model.transcribe(audio, language="en" if lang == "en" else "hi", beam_size=1)
        return " ".join(s.text.strip() for s in segments).strip()

    return run


def check(case: dict, result: dict) -> tuple[bool, str]:
    bill = result["bill"]
    effects = [e["type"] for e in result.get("effects", [])]
    if "expect_effect" in case:
        ok = case["expect_effect"] in effects
        return ok, f"effects={effects}"
    got = sorted((line["name"], str(line["qty"]).rstrip("0").rstrip(".") if "." in str(line["qty"]) else str(line["qty"])) for line in bill["lines"])
    want = sorted((n, q) for n, q in case["expect_items"])
    ok = got == want
    if ok and case.get("expect_payable"):
        ok = bill["payable"] == case["expect_payable"]
    return ok, f"items={got} payable={bill['payable']}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url")
    ap.add_argument("--provider", choices=["app", "local-whisper"], default="app")
    ap.add_argument("--whisper-model", default="small")
    ap.add_argument("--model")
    ap.add_argument("--variant", choices=["clean", "noisy", "both"], default="both")
    ap.add_argument("--only", help="comma-separated case ids")
    ap.add_argument("--json")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    for name in ("httpx", "httpx2", "faster_whisper"):
        logging.getLogger(name).setLevel(logging.WARNING)
    if args.model:
        os.environ["STT_MODEL"] = args.model
    client = _client(args.base_url)
    cfg = client.get("/api/config").json()
    local = _local_whisper(args.whisper_model) if args.provider == "local-whisper" else None
    if not local and cfg["stt_provider"] == "browser":
        print("Server STT is off (no key / STT_PROVIDER=browser). Set STT_PROVIDER and its key.")
        return 2
    label = f"local faster-whisper {args.whisper_model}" if local else f"{cfg['stt_provider']} ({os.environ.get('STT_MODEL') or 'default model'})"
    print(f"STT: {label}\n")
    cases = json.loads(CASES.read_text())
    if args.only:
        keep = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in keep]
    variants = ["clean", "noisy"] if args.variant == "both" else [args.variant]
    rows = []
    for case in cases:
        for variant in variants:
            path = AUDIO / (f"{case['id']}.webm" if variant == "clean" else f"{case['id']}-noisy.webm")
            headers = {"X-Bill-Lang": case["lang"]}
            started = time.perf_counter()
            if local:
                text = local(path, case["lang"])
            else:
                with path.open("rb") as fh:
                    r = client.post("/api/stt", files={"file": (path.name, fh.read(), "audio/webm")}, headers=headers)
                if r.status_code != 200:
                    rows.append({"id": case["id"], "lang": case["lang"], "variant": variant, "ok": False,
                                 "transcript": f"<STT HTTP {r.status_code}: {r.text[:120]}>", "detail": ""})
                    print(f"FAIL {case['id']:4} {variant:5} STT HTTP {r.status_code}")
                    continue
                text = r.json()["text"]
            stt_ms = int((time.perf_counter() - started) * 1000)
            client.post("/api/bill/new")
            res = client.post("/api/bill/utterance", json={"text": text}, headers=headers).json()
            ok, detail = check(case, res)
            rows.append({"id": case["id"], "lang": case["lang"], "variant": variant, "ok": ok, "said": case["say"],
                         "transcript": text, "detail": detail, "stt_ms": stt_ms})
            print(f"{'PASS' if ok else 'FAIL'} {case['id']:4} {variant:5} {stt_ms:5}ms  heard: {text!r}\n{'':17}{detail}")
    print("\nSummary")
    for lang in ("en", "hinglish", "hi"):
        for variant in variants:
            sub = [r for r in rows if r["lang"] == lang and r["variant"] == variant]
            if sub:
                print(f"  {LANG_NAMES[lang]:9} {variant:5} {sum(r['ok'] for r in sub)}/{len(sub)}")
    total = sum(r["ok"] for r in rows)
    print(f"  Overall   {total}/{len(rows)}")
    if args.json:
        Path(args.json).write_text(json.dumps({"stt": label, "rows": rows}, ensure_ascii=False, indent=2))
    return 0 if total == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
