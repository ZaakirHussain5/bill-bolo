"""Turn WhatsApp media into something the speech-to-text provider accepts.

Voice notes arrive as Ogg Opus. OpenAI gpt-transcribe accepts ogg, so those
are passed through. Anything else is converted to 16 kHz mono WAV with ffmpeg
when that binary is installed.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

# Extensions OpenAI's transcription endpoint documents.
_PASSTHROUGH = {
    "audio/ogg": ("voice.ogg", "audio/ogg"),
    "audio/opus": ("voice.ogg", "audio/ogg"),
    "audio/mpeg": ("voice.mp3", "audio/mpeg"),
    "audio/mp3": ("voice.mp3", "audio/mpeg"),
    "audio/wav": ("voice.wav", "audio/wav"),
    "audio/x-wav": ("voice.wav", "audio/wav"),
    "audio/wave": ("voice.wav", "audio/wav"),
    "audio/webm": ("voice.webm", "audio/webm"),
    "audio/mp4": ("voice.m4a", "audio/mp4"),
    "audio/m4a": ("voice.m4a", "audio/mp4"),
    "audio/x-m4a": ("voice.m4a", "audio/mp4"),
    "audio/flac": ("voice.flac", "audio/flac"),
}


class AudioError(RuntimeError):
    pass


def prepare_audio(data: bytes, mime: str | None) -> tuple[bytes, str, str]:
    """Return ``(bytes, filename, content_type)`` ready for ``app.stt.transcribe``."""
    if not data:
        raise AudioError("empty audio")
    base = (mime or "").split(";")[0].strip().lower()
    if base in _PASSTHROUGH:
        filename, content_type = _PASSTHROUGH[base]
        return data, filename, content_type
    wav = _ffmpeg_to_wav(data)
    return wav, "voice.wav", "audio/wav"


def _ffmpeg_to_wav(data: bytes) -> bytes:
    if shutil.which("ffmpeg") is None:
        raise AudioError("this audio needs ffmpeg, and ffmpeg is not installed")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.bin"
        dst = Path(tmp) / "out.wav"
        src.write_bytes(data)
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", str(src), "-ar", "16000", "-ac", "1", str(dst)],
            capture_output=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0 or not dst.is_file() or dst.stat().st_size == 0:
            raise AudioError("could not convert audio")
        return dst.read_bytes()
