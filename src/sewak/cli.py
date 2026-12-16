"""Command line: sewak --text "..." | --voice | --listen  [--live]

Dry-run by default (prints what it would do, one turn). --live posts real input.
Live mode safety:
  - Esc twice within 1 s stops everything.
  - Touching the mouse or keyboard pauses; Sewak resumes after 2 s of quiet.
  - Mouse slammed into a screen corner aborts (pyautogui failsafe).
Every run logs timings to ~/.sewak/runs/<time>.jsonl.
"""

from __future__ import annotations

import argparse
import sys

from . import instant, memory, providers, ui
from .agent import run, run_instant
from .guard import Stop, start_guard
from .safety import shown


def need_voice() -> None:
    try:
        import faster_whisper  # noqa: F401
        import sounddevice  # noqa: F401
    except ImportError:
        sys.exit('Voice needs the voice extra: uv run --extra voice sewak ...  (or pip install "sewak[voice]")')


def need_camera() -> None:
    try:
        import cv2  # noqa: F401
    except ImportError:
        sys.exit('Camera needs the camera extra: uv run --extra camera sewak ...  (or pip install "sewak[camera]")')


def main() -> None:
    ap = argparse.ArgumentParser(prog="sewak", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="what you want done")
    src.add_argument("--voice", action="store_true", help="say what you want done (local Whisper, audio stays on this Mac)")
    src.add_argument("--listen", action="store_true",
                     help="stay running: hold Right Option anywhere, speak, let go; repeat. Ctrl+C quits")
    ap.add_argument("--language", help="speech language: en, ne, hi, es, ... (default: detect)")
    ap.add_argument("--stt-model", default="base", help="Whisper size: tiny, base, small, medium (default base)")
    ap.add_argument("--live", action="store_true", help="post real mouse/keyboard input (default: dry-run)")
    ap.add_argument("--speak", action="store_true", help="say replies aloud with the Mac's own voice")
    ap.add_argument("--camera", action="store_true",
                    help="let Sewak take webcam photos when a task needs to see you (photos go to the model)")
    ap.add_argument("--model", default="claude-code:opus",
                    help="claude-code:opus (default: your Claude Code sign-in), claude-code:sonnet, claude-opus-5-5 (API key), openai:<model>, gemini:<model>, ollama:<model>, local:<model>")
    ap.add_argument("--base-url", help="server URL for local:<model> or a custom OpenAI-compatible endpoint")
    ap.add_argument("--effort", default="low", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--max-turns", type=int, help="default 15 live, 1 dry-run (nothing changes in a dry run)")
    a = ap.parse_args()
    if a.voice or a.listen:
        need_voice()
    if a.camera:
        need_camera()
    if a.live and input("LIVE mode: real clicks and typing. Esc twice stops. Go? [y/N] ").lower() != "y":
        return
    max_turns = a.max_turns or (15 if a.live else 1)
    if a.listen:
        listen_loop(a, max_turns)
        return
    task = a.text
    if a.voice:
        from . import voice

        task = voice.listen(a.stt_model, a.language)
        if not task:
            sys.exit("Heard nothing. Check Microphone access for your terminal in System Settings > Privacy & Security.")
        print(f'heard: "{shown(task)}"')
    handle(task, a, max_turns)


recent: list[str] = []  # this session's requests and results, so listen mode can follow "now do ..."


def background() -> str:
    """What the model should know before it starts: your notes and this session's earlier requests."""
    lines = []
    if notes := memory.notes():
        lines += ["What the user asked you to remember:", *(f"- {n}" for n in notes)]
    if recent:
        lines += ["Earlier requests in this session, already handled:", *recent[-3:]]
    return "\n".join(lines)


def handle(task: str, a: argparse.Namespace, max_turns: int, guard=None) -> None:
    """Everyday requests run instantly; anything else, or an instant command that failed, goes to the model."""
    if (reply := memory.command(task)) is not None:
        ui.show(f"  💬 {shown(reply) if chr(10) not in reply else reply}", "reply")
        return
    try:
        result = _handle(task, a, max_turns, guard)
    except Stop:
        return
    recent.append(f"- {task}" + (f" (result: {result})" if result else ""))


def _handle(task: str, a: argparse.Namespace, max_turns: int, guard) -> str:
    cmds = instant.match(task)
    if cmds and run_instant(cmds, a.live, guard):
        return ""
    opened: tuple[str, ...] = ()
    if not cmds and (parts := instant.split_open(task)):
        first, rest = parts
        if run_instant(first, a.live, guard):
            if not rest:
                return ""
            task, opened = rest, (first[0].line,)
    try:
        return run(task, a.model, a.live, max_turns, a.effort, guard, camera=a.camera, base_url=a.base_url,
                   done_already=opened, background=background(), speak=a.speak)
    except providers.ProviderError as e:
        sys.exit(str(e))


def listen_loop(a: argparse.Namespace, max_turns: int) -> None:
    """Push-to-talk forever: each spoken request becomes one task."""
    from . import voice

    from . import toast

    ptt = voice.PushToTalk()

    def started() -> None:
        voice.chime(voice.START_SOUND)
        toast.show("🎙  Listening…", seconds=toast.MAX_SECONDS)  # hidden as soon as you let go

    def stopped() -> None:
        voice.chime(voice.STOP_SOUND)
        toast.hide()

    ptt.on_start, ptt.on_stop = started, stopped
    guard = start_guard() if a.live else None

    def double_tap() -> None:  # two quick taps on Right Option while Sewak works: stop it
        if guard is not None and not guard.stopped:
            guard.stopped = True
            voice.chime(voice.STOP_SOUND)
            toast.show("Stopped. Hold Right Option for a new request.", seconds=2.5)
            print("   ⏹  stopped: hold Right Option for a new request", flush=True)

    ptt.on_double_tap = double_tap

    def ask(question: str) -> bool:
        """On screen, answered by voice: hold Right Option and say yes or no. No answer is a no."""
        question = question.strip(" ⚠️\ufe0f📷")
        print(f"   ❓ {question}  (hold Right Option, say yes or no)", flush=True)
        voice.chime("/System/Library/Sounds/Glass.aiff")
        toast.show(f"{question}\nHold Right Option and say yes or no", seconds=toast.QUESTION_SECONDS)
        audio = ptt.record(timeout=toast.QUESTION_SECONDS)
        heard = "" if audio is None else voice.transcribe(audio, a.stt_model, a.language)
        ok = voice.is_yes(heard)
        print(f"   heard: {heard!r} -> {'yes' if ok else 'no'}", flush=True)
        toast.show("Okay, doing it." if ok else "Okay, not doing that.", seconds=1.5)
        if guard:
            guard.touched = 0.0  # answering is not touching the task
        return ok
    terminal_show = ui._show

    def show(text: str, kind: str) -> None:
        terminal_show(text, kind)
        if kind == "reply":
            toast.show(text.strip(" 💬✅"))

    ui.use(show, ask)
    if not ptt.start():
        sys.exit("Could not watch the Right Option key. Grant Accessibility and Input Monitoring "
                 "to your terminal in System Settings > Privacy & Security.")
    # Get everything slow ready now, not when you first speak.
    import threading

    from .prompt import system_prompt
    from .screen import size

    threading.Thread(target=voice.load, args=(a.stt_model,), daemon=True).start()
    providers.prewarm(a.model, system_prompt(*size()), a.effort)
    print(f"Sewak is listening ({'LIVE' if a.live else 'dry-run'}). Hold Right Option and speak.")
    print("   While it works: double-tap Right Option (or press Esc twice) to stop it. Ctrl+C quits.")
    try:
        while True:
            audio = ptt.record()
            if voice.silent(audio):
                print("   the microphone gives only silence: allow Microphone for your terminal in System Settings >"
                      " Privacy & Security, then restart the terminal")
                toast.show("Microphone is off for Terminal: see the terminal")
                continue
            task = voice.transcribe(audio, a.stt_model, a.language)
            if not task:
                print("   (heard nothing)")
                toast.show("Didn't catch that. Hold Right Option and try again.", seconds=2.5)
                continue
            print(f'heard: "{shown(task)}"')
            toast.show(f"“{task}”", seconds=2.5)
            if guard:
                guard.stopped = False
            try:
                handle(task, a, max_turns, guard)
            except Exception as e:  # one failed request must not end listening
                print(f"   ✗ that went wrong: {type(e).__name__}: {e}")
                toast.show("Something went wrong. Try again.", seconds=2.5)
            print("Hold Right Option for the next request.")
    except KeyboardInterrupt:
        print("\nbye")
