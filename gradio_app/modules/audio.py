"""Convert worker PCM events into a WAV file for Gradio playback."""

from __future__ import annotations

import base64
import uuid
import wave

from config import AUDIO_DIR


def wav_from_pcm(chunks: list[bytes], rate: int, stem: str) -> str | None:
    if not chunks or not rate:
        return None
    filename = f"{stem}-{uuid.uuid4().hex[:10]}.wav"
    path = AUDIO_DIR / filename
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(int(rate))
        target.writeframes(b"".join(chunks))
    return str(path)


def decode_pcm(value: str) -> bytes:
    return base64.b64decode(value)
