"""Voice input: record from the microphone, transcribe locally with Whisper.

Audio never leaves the Mac: faster-whisper runs on the CPU. The model
(~150 MB for "base") downloads once on first use.
"""

from __future__ import annotations

import subprocess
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


_speaking: subprocess.Popen | None = None


def speak(text: str) -> None:
    """Say text with the Mac's own voice, without waiting. A new one replaces the old; "" just stops it."""
    global _speaking
    if _speaking is not None and _speaking.poll() is None:
        _speaking.terminate()
    _speaking = None
    if text:
        _speaking = subprocess.Popen(["say"], stdin=subprocess.PIPE, text=True)  # on stdin: never read as an option
        _speaking.stdin.write(text)
        _speaking.stdin.close()


RIGHT_OPTION = 61  # keycode


class PushToTalk:
    """Hold Right Option anywhere on the Mac to record; let go to stop."""

    def __init__(self) -> None:
        self.pressed = threading.Event()
        self.released = threading.Event()

    def start(self) -> bool:
        import Quartz

        from .tap import start_tap

        return start_tap([Quartz.kCGEventFlagsChanged], self._on_event)

    def _on_event(self, etype: int, event) -> None:
        import Quartz

        if Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode) != RIGHT_OPTION:
            return
        if Quartz.CGEventGetFlags(event) & Quartz.kCGEventFlagMaskAlternate:
            self.released.clear()
            self.pressed.set()
        else:
            self.released.set()

    def record(self):
        """Block until the key is held, record until it is let go. Mono float32 16 kHz."""
        import numpy as np
        import sounddevice as sd

        if self.released.is_set():
            self.pressed.clear()  # a press that already ended (e.g. during the last task) is stale
        self.pressed.wait()
        self.pressed.clear()
        speak("")  # stop talking when you do
        chunks: list = []
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                            callback=lambda indata, *_: chunks.append(indata.copy())):
            print("🎙  listening...", flush=True)
            self.released.wait()  # set already if the key was let go before the mic opened
        return np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, dtype="float32")


def listen(model: str = "base", language: str | None = None) -> str:
    return transcribe(record_until_enter(), model, language)
