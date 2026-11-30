"""Generate test clips for the speech-to-text harness with edge-tts (Microsoft neural voices).

Writes eval/audio/<id>.webm (clean, Opus like a browser MediaRecorder) and <id>-noisy.webm
(clean speech mixed with pink noise + a babble-like hum at roughly 10 dB SNR).
Synthetic voices are cleaner than a real shop; treat results as a floor check, not field accuracy.
Needs: pip install edge-tts; ffmpeg on PATH.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "audio"


async def synth(case: dict) -> None:
    mp3 = OUT / f"{case['id']}.mp3"
    await edge_tts.Communicate(case["say"], case["voice"]).save(str(mp3))
    clean = OUT / f"{case['id']}.webm"
    noisy = OUT / f"{case['id']}-noisy.webm"
    # 0.4 s lead-in silence like a VAD pre-roll, 48 kHz mono Opus 32 kbps.
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-af", "adelay=400,apad=pad_dur=0.6",
         "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "32k", str(clean)],
        check=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3),
         "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.06:sample_rate=48000",
         "-f", "lavfi", "-i", "sine=frequency=120:sample_rate=48000",
         "-filter_complex",
         "[0:a]aresample=48000,adelay=400,apad=pad_dur=0.6[s];[2:a]volume=0.03[h];"
         "[s][1:a][h]amix=inputs=3:duration=first:normalize=0[m]",
         "-map", "[m]", "-ac", "1", "-c:a", "libopus", "-b:a", "32k", str(noisy)],
        check=True,
    )
    mp3.unlink()


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    cases = json.loads((ROOT / "stt_cases.json").read_text())
    for case in cases:
        await synth(case)
        print("wrote", case["id"])


if __name__ == "__main__":
    asyncio.run(main())
