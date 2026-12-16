"""The agent loop: screenshot -> model -> stream-execute each line -> wait for the screen -> repeat."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from . import ax, providers, ui
from .act import execute, release_all
from .commands import parse_line
from .guard import Guard, Stop, start_guard
from .prompt import build_context, system_prompt
from .safety import shown, typed_chars
from . import screen
from .screen import screenshot, to_jpeg_b64

RUNS_DIR = Path.home() / ".sewak" / "runs"
KEEP_RUNS = 50


class Log:
    """One JSONL file per run with timings, for tuning latency.

    Timings and verbs only: never the task or typed text. Private to the user
    (0700 dir, 0600 files); only the newest KEEP_RUNS files are kept.
    """

    def __init__(self) -> None:
        RUNS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        for old in sorted(RUNS_DIR.glob("*.jsonl"))[:-KEEP_RUNS + 1]:
            old.unlink(missing_ok=True)
        self.path = RUNS_DIR / time.strftime("%Y%m%d-%H%M%S.jsonl")
        fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        self.f = os.fdopen(fd, "a")

    def __call__(self, type_: str, **fields) -> None:
        self.f.write(json.dumps({"t": round(time.time(), 3), "type": type_, **fields}) + "\n")
        self.f.flush()


def signature(front: tuple[int, str] | None) -> tuple:
    """A cheap stand-in for a screenshot: the front app and its listed elements."""
    try:
        now = ax.front_app()
        return now, ax.format_table(ax.elements(now)[1], 1.0)
    except Exception:
        return front, ""


def settle(front: tuple[int, str] | None, timeout: float = 1.5, quiet: float = 0.5) -> None:
    """After acting: wait until the window changed and holds still. Return early when nothing
    changes (drawing on a canvas, a key the app ignores); give up waiting at `timeout`."""
    t0 = time.monotonic()
    first = last = signature(front)
    changed = False
    while time.monotonic() - t0 < timeout:
        time.sleep(0.1)
        now = signature(front)
        if changed and now == last:
            return
        changed = changed or now != first
        if not changed and time.monotonic() - t0 > quiet:
            return
        last = now


def run_instant(cmds: list, live: bool, guard: Guard | None = None) -> bool:
    """Run instant commands with no model call. False if one failed (then ask the model)."""
    if live:
        guard = guard or start_guard()
        guard.reset()
    target = ax.work_app() if live else None
    t0 = time.monotonic()
    try:
        for cmd in cmds:
            if guard and guard.stopped:
                raise Stop
            verdict = execute(cmd, 1.0, live, guard, target=target, asked=cmd.text)  # your own words
            if guard and guard.stopped:
                raise Stop
            if verdict in ("invalid", "denied"):
                return False
            if verdict == "skipped":
                return True  # you said no: do not hand it to the model instead
            if live and cmd.verb == "open":
                target = ax.work_app()
    except Stop:
        ui.show("\n⏹  stopped")
        raise  # the rest of the request must not go on
    finally:
        if live:
            release_all()
    ui.show(f"  ⚡ instant ({(time.monotonic() - t0) * 1000:.0f} ms, no model)", "step")
    return True


MAX_COMMANDS = 10  # per turn, as the prompt asks; stops a model that repeats itself forever
MIN_ELEMENTS = 8  # fewer controls than this (games, canvases) and the model gets a screenshot
MAX_LOOKS = 3  # camera and screenshot turns do not count toward max_turns, up to this many


def run(task: str, model: str, live: bool, max_turns: int, effort: str, guard: Guard | None = None,
        camera: bool = False, base_url: str | None = None, done_already: tuple[str, ...] = (),
        background: str = "", speak: bool = False) -> str:
    """Work on a task until it is done. Returns the model's summary ("" if it did not finish)."""
    import pyautogui

    if live:
        guard = guard or start_guard()
        guard.reset()
        ui.show("Esc twice stops. Touching mouse/keyboard pauses.")
    else:
        guard = None

    log = Log()
    log("start", model=model, live=live, effort=effort)
    summary = ""
    typed = ""  # all text typed this task, for the split-phrase deny check
    history: list[str] = list(done_already)  # commands already run, as text (no old images: cheap)
    width, height = screen.size()
    photo = None  # webcam frame for the next turn, after a look
    looks = paused = 0
    last_front = None
    said = False
    last_turn, stuck = None, 0  # the same steps on the same screen: going nowhere
    want_picture = False  # the model asked, or the last step failed

    try:
        turn = 0
        while turn < max_turns + looks:
            turn += 1
            if guard:
                guard.wait_quiet()
                if guard.stopped:
                    raise Stop
            scale = pyautogui.size().width / width
            t_ax = time.monotonic()
            app_name, els = "", []
            front = last_front = ax.work_app(last_front)  # never Sewak's own terminal, which you may have clicked to answer
            if live and front is not None and (ax.front_app() or front)[0] != front[0]:
                ax.activate(front[0])
            try:
                app_name, els = ax.elements(front)
            except Exception as e:  # AX is a bonus: the screenshot still works without it
                log("ax_error", error=repr(e))
            log("ax", turn=turn, app=app_name, elements=len(els), ms=round((time.monotonic() - t_ax) * 1000))
            # A picture is the slow and private part of a turn: send it only when the list is not enough.
            picture = want_picture or sum(e.role != "text" for e in els) < MIN_ELEMENTS
            want_picture = False
            context = build_context(task, app_name, els, scale, history, camera, picture, background)
            ui.show(f"turn {turn}")
            t0 = time.monotonic()
            first_token = None
            ran = 0
            steps: list[str] = []
            buf, outcome = "", None  # outcome: None | "done" | "paused" | "look" | "look again"

            def handle(line: str) -> str | None:
                nonlocal typed, ran, want_picture, looks, said, summary
                cmd = parse_line(line)
                if cmd is None:
                    return None
                ran += 1
                if guard and guard.stopped:
                    raise Stop
                if guard and guard.touched_since(t0):
                    return "paused"
                if cmd.verb == "look":
                    return take_photo()
                if cmd.verb == "screenshot":
                    if picture:
                        history.append("screenshot   <- it is already attached")
                        return None
                    want_picture = True
                    looks += looks < MAX_LOOKS
                    return "look"
                t_line = time.monotonic() - t0
                verdict = execute(cmd, scale, live, guard, typed, els, front, task)
                if verdict in ("ran", "dry"):
                    typed = (typed + typed_chars(cmd))[-500:]
                log("cmd", turn=turn, verb=cmd.verb, chars=len(cmd.text), verdict=verdict,
                    at_ms=round(t_line * 1000), dispatch_ms=round((time.monotonic() - t0 - t_line) * 1000))
                if speak and (verdict == "said" or verdict == "done" and not said):
                    from .voice import speak as say_aloud

                    say_aloud(cmd.text)
                    said = True
                steps.append(cmd.line)
                entry = cmd.line
                if cmd.element is not None:  # ids change every turn: record what #N was
                    target = next((e for e in els if e.id == cmd.element), None)
                    entry += f'   [{target.role} "{target.name}"]' if target else ""
                if verdict in ("ran", "dry", "said"):
                    history.append(entry)
                elif verdict in ("denied", "skipped", "invalid"):
                    want_picture = True
                    history.append(f"{entry}   <- {verdict.upper()}, do something else")
                if verdict == "done":
                    summary = cmd.text
                    return "done"
                # The rest of the reply assumed this step worked and the same window: look again first.
                if live and (verdict in ("denied", "skipped", "invalid") or cmd.verb == "open"):
                    return "look again"
                if live and verdict == "ran" and front and (ax.front_app() or front)[0] != front[0]:
                    return "look again"  # that step switched apps (cmd+tab, a link)
                return "look again" if ran >= MAX_COMMANDS else None

            def take_photo() -> str | None:
                nonlocal photo, looks
                if not camera:
                    ui.show("  📷 camera is off (start with --camera)")
                    history.append("look   <- camera is OFF: tell the user to start Sewak with --camera")
                    return None
                if looks >= MAX_LOOKS:
                    history.append("look   <- photo limit reached for this task")
                    return None
                from .camera import snapshot

                # The model asked, not you: every photo needs your yes, dry-run included.
                ok = ui.ask(f"  📷 Sewak wants a camera photo for: {shown(task)[:80]}. Allow?")
                if guard:
                    guard.touched = 0.0  # answering is not "touching" the task
                if not ok:
                    history.append("look   <- the user said no to a camera photo")
                    return None
                ui.show("  📷 taking a camera photo")
                photo = snapshot()
                if photo is None:
                    history.append("look   <- camera unavailable (Camera permission for the terminal?)")
                    return None
                looks += 1
                history.append("look   [camera photo attached this turn]")
                log("cmd", turn=turn, verb="look", verdict="ran")
                return "look"

            # A screenshot costs ~0.3 s: taken only for the turns that send one.
            parts: list[providers.Part] = [("image", to_jpeg_b64(screenshot()))] if picture else []
            if photo is not None:  # camera photo from the last turn's look, shown once
                parts += [("text", "Camera photo, taken just now (the user, not the screen):"),
                          ("image", to_jpeg_b64(photo))]
                photo = None
            parts.append(("text", context))

            reply = providers.stream(model, system_prompt(width, height), parts, effort, base_url)
            try:
                for delta in reply:  # stream-execute: each line runs as soon as it's complete
                    if guard and guard.stopped:
                        raise Stop
                    if first_token is None:
                        first_token = time.monotonic() - t0
                    buf += delta
                    while "\n" in buf and outcome is None:
                        line, buf = buf.split("\n", 1)
                        outcome = handle(line)
                    if outcome:
                        break
            except providers.Refused:
                sys.exit("The model refused the request.")
            finally:
                reply.close()  # stop generating once we have what we need
            if outcome is None and buf.strip():
                outcome = handle(buf)

            total = time.monotonic() - t0
            log("turn", turn=turn, first_token_ms=round((first_token or 0) * 1000),
                total_ms=round(total * 1000), outcome=outcome, picture=picture)
            ui.show(f"  ({total:.1f}s, first token {first_token or 0:.1f}s)")
            if outcome == "done":
                return summary
            if outcome == "paused":
                ui.show("  ⏸  paused: you touched the mouse/keyboard. Resuming after 2 s of quiet. Esc twice to stop.")
                history.append("(user interrupted; look at the screen again)")
                if paused < 10:  # your touching the mouse should not use up the task's turns
                    paused += 1
                    max_turns += 1
            this_turn = (app_name, ax.format_table(els, scale), steps)
            stuck = stuck + 1 if live and steps and this_turn == last_turn else 0
            last_turn = this_turn
            if stuck == 1:
                history.append("(those same steps changed nothing: do it differently, or say what is blocking you)")
                want_picture = True
            elif stuck > 1:
                ui.show("  ✗ stuck: the same steps keep changing nothing", "error")
                return ""
            t1 = time.monotonic()
            if live:
                settle(front)
            log("settle", turn=turn, ms=round((time.monotonic() - t1) * 1000))
        ui.show(f"stopped after {turn} turns")
        return ""
    except (Stop, KeyboardInterrupt):
        ui.show("\n⏹  stopped")
        log("stop", reason="esc" if guard and guard.stopped else "ctrl-c")
        return ""
    finally:
        if live:
            release_all()
        providers.end_task()
        log("end")
        ui.show(f"log: {log.path}")
