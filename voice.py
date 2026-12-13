"""Voice input: record from the microphone, transcribe locally with Whisper.

Audio never leaves the Mac: faster-whisper runs on the CPU. The model
(~150 MB for "base") downloads once on first use.
"""

from __future__ import annotations

import sys
import threading

SAMPLE_RATE = 16000
_models: dict[str, object] = {}


def record_until_enter():
    """Press Enter to start, Enter to stop. Returns mono float32 audio at 16 kHz."""
    import numpy as np
    import sounddevice as sd

    chunks: list = []
    input("🎙  press Enter and speak; press Enter again when done ")
    stop = threading.Event()

    def cb(indata, frames, t, status):
        chunks.append(indata.copy())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=cb):
        print("   listening...", flush=True)
        threading.Thread(target=lambda: (input(), stop.set()), daemon=True).start()
        stop.wait()
    return np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, dtype="float32")


def transcribe(audio, model: str = "base", language: str | None = None) -> str:
    """Whisper speech-to-text. language: ISO code ("en", "ne", "hi") or None to detect."""
    if len(audio) < SAMPLE_RATE // 4:  # under 0.25 s: nothing said
        return ""
    from faster_whisper import WhisperModel

    if model not in _models:
        print(f"   loading Whisper '{model}' (first run downloads it)...", file=sys.stderr)
        _models[model] = WhisperModel(model, device="cpu", compute_type="int8")
    segments, _ = _models[model].transcribe(audio, language=language, vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


def listen(model: str = "base", language: str | None = None) -> str:
    return transcribe(record_until_enter(), model, language)
