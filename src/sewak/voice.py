"""Voice input: record from the microphone, transcribe locally with Whisper.

Audio never leaves the Mac: faster-whisper runs on the CPU. The model
(~150 MB for "base") downloads once on first use.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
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


HINT = "Open Calculator. Open Google Chrome, Safari, Notes, Finder, System Settings. Search, type, click, scroll."


def load(model: str = "base") -> None:
    """Load Whisper once (first use downloads it). Call early: loading takes a few seconds."""
    if model in _models:
        return
    import logging

    from faster_whisper import WhisperModel

    print(f"   loading Whisper '{model}' (first run downloads it)...", file=sys.stderr)
    logging.getLogger("faster_whisper").setLevel(logging.ERROR)
    try:  # the Mac's graphics chip: about 2.5x faster than the processor
        _models[model] = WhisperModel(model, device="mps")
    except Exception:
        _models[model] = WhisperModel(model, device="cpu", compute_type="int8")


def transcribe(audio, model: str = "base", language: str | None = None) -> str:
    """Whisper speech-to-text. language: ISO code ("en", "ne", "hi") or None to detect."""
    if len(audio) < SAMPLE_RATE // 4:  # under 0.25 s: nothing said
        return ""
    load(model)
    # Words it should expect: Whisper then hears "Calculator", not "Gelkulator".
    segments, _ = _models[model].transcribe(audio, language=language, vad_filter=True, initial_prompt=HINT)
    return " ".join(seg.text.strip() for seg in segments).strip()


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
DOUBLE_TAP_S = 0.45
MODIFIER_NAMES = {54: "Right Command", 55: "Left Command", 56: "Left Shift", 58: "Left Option",
                  59: "Left Control", 60: "Right Shift", 62: "Right Control", 63: "Fn"}
START_SOUND, STOP_SOUND = "/System/Library/Sounds/Tink.aiff", "/System/Library/Sounds/Pop.aiff"


YES = re.compile(r"\b(yes|yeah|yep|yup|sure|ok|okay|do it|go ahead|allow|confirm|please do|ho|haan|han|hajur)\b", re.I)
NO = re.compile(r"\b(no|nope|don'?t|stop|cancel|never|wait|nahi|hoina)\b", re.I)


def is_yes(heard: str) -> bool:
    """A clear yes, and no 'no' in it: 'yes', 'sure, do it'. Anything unclear counts as no."""
    return bool(YES.search(heard)) and not NO.search(heard)


def chime(path: str) -> None:
    """A short system sound, without waiting for it."""
    subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def silent(audio) -> bool:
    """Exactly zero everywhere: macOS records nothing for an app without Microphone permission."""
    return len(audio) > 0 and not audio.any()


class PushToTalk:
    """Hold Right Option anywhere on the Mac to record; let go to stop."""

    def __init__(self) -> None:
        self.pressed = threading.Event()
        self.released = threading.Event()
        self.on_start = self.on_stop = lambda: None  # sounds, on-screen "listening"
        self.on_double_tap = lambda: None  # two quick taps while a request runs: stop it
        self.recording = False
        self._last_tap = 0.0
        self.hinted: set[int] = set()

    def start(self) -> bool:
        import Quartz

        from .tap import start_tap

        return start_tap([Quartz.kCGEventFlagsChanged], self._on_event)

    def _on_event(self, etype: int, event) -> None:
        import Quartz

        code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
        if code != RIGHT_OPTION:
            if code in MODIFIER_NAMES and code not in self.hinted:  # once per key, so typing stays quiet
                self.hinted.add(code)
                print(f"   that was {MODIFIER_NAMES[code]}: hold the Option key to the RIGHT of the space bar", flush=True)
            return
        if Quartz.CGEventGetFlags(event) & Quartz.kCGEventFlagMaskAlternate:
            self.released.clear()
            self.pressed.set()
            now = time.monotonic()
            if not self.recording and now - self._last_tap < DOUBLE_TAP_S:
                self.on_double_tap()
            self._last_tap = now
        else:
            self.released.set()

    def record(self, timeout: float | None = None):
        """Block until the key is held, record until it is let go. Mono float32 16 kHz.
        None if nobody pressed it within `timeout` seconds."""
        import numpy as np
        import sounddevice as sd

        if self.released.is_set():
            self.pressed.clear()  # a press that already ended (e.g. during the last task) is stale
        self.recording = True
        if not self.pressed.wait(timeout):
            self.recording = False
            return None
        self.pressed.clear()
        speak("")  # stop talking when you do
        chunks: list = []
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                            callback=lambda indata, *_: chunks.append(indata.copy())):
            print("🎙  listening...", flush=True)
            self.on_start()
            self.released.wait()  # set already if the key was let go before the mic opened
        self.recording = False
        self.on_stop()
        return np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, dtype="float32")


def listen(model: str = "base", language: str | None = None) -> str:
    return transcribe(record_until_enter(), model, language)
