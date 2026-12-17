"""Executor: turns a gated command into mouse, keyboard or Accessibility actions."""

from __future__ import annotations

import re
import subprocess
import time

from . import ax, ui
from .commands import Command
from .guard import Guard, Stop
from .safety import ENTER_KEYS, gate, normalize_keys, shown


BROWSERS = {"Google Chrome", "Safari", "Arc", "Firefox", "Brave Browser", "Microsoft Edge"}
MEDIA_KEYS = {"volumeup": 0, "volumedown": 1, "mute": 7, "playpause": 16, "nexttrack": 17, "prevtrack": 18}


def media_key(name: str) -> None:
    """Press a key from the top row of a Mac keyboard (volume, play/pause, next, previous)."""
    import Quartz
    from AppKit import NSEvent

    for state in (0xA, 0xB):  # down, up
        e = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            14, (0, 0), state << 8, 0, 0, None, 8, (MEDIA_KEYS[name] << 16) | (state << 8), -1)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, e.CGEvent())


def execute(cmd: Command, scale: float, live: bool, guard: Guard | None = None, typed_before: str = "",
            elements: list[ax.Element] | None = None, target: tuple[int, str] | None = None, asked: str = "") -> str:
    """Run one command. Returns verdict: ran | dry | skipped | denied | invalid | done | said.

    target: (pid, name) of the app the model was looking at. Input only ever goes
    there: it is brought back to the front first, or nothing is sent.
    scale: screenshot pixels -> screen points. Dry-run prints and posts nothing.
    """
    elements = elements or []
    p = [round(n * scale) for n in cmd.nums] if cmd.verb in ("click", "double", "move", "drag", "draw") else []
    el = None
    if cmd.element is not None:
        el = next((e for e in elements if e.id == cmd.element), None)
        if el is None:
            ui.show(f"  ✗ no element #{cmd.element} this turn: {shown(cmd.line)}", "error")
            return "invalid"
        p = [round(c) for c in el.center]
    elif cmd.verb in ("click", "double") and elements:
        el = ax.hit(elements, p[0], p[1])  # what the pixel click lands on, for the name check
    where = f'  -> #{el.id} {el.role} "{shown(el.name)}"' if el else (f"  -> points {p}" if p else "")
    if cmd.verb == "say":
        ui.show(f"  💬 {shown(cmd.text)}", "reply")
        return "said"
    if cmd.verb == "done":
        ui.show(f"  ✅ {shown(cmd.text)}", "reply")
        return "done"
    under = el.name if el else ""
    if cmd.verb in ("click", "double"):
        under += " | " + ax.names_at(elements, *p[:2])
    focus = ""
    if live and target and cmd.verb in ("press", "type"):  # is this a chat box, where Return sends?
        focus = ax.focused_name(target[0])
    verdict = gate(cmd, typed_before, under, target[1] if target else "", asked, focus)
    if verdict == "deny":
        ui.show(f"  ⛔ denied: {shown(cmd.line)}", "error")
        return "denied"
    if cmd.verb == "wait":
        if live:
            time.sleep(min(cmd.nums[0], 5000) / 1000)
        return "ran" if live else "dry"
    if not live:
        ui.show(f"  · {shown(cmd.line)}{where}" + ("  (would ask)" if verdict == "confirm" else ""), "step")
        return "dry"
    into = f" in {shown(target[1])}" if target else ""
    if verdict == "confirm":
        keys = set(normalize_keys(cmd.text)) if cmd.verb == "press" else set()
        if ENTER_KEYS & keys and typed_before:
            ui.show(f"     Enter would submit: …{shown(typed_before[-80:])}")
        if {"command", "v"} <= keys:
            clip = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout
            ui.show(f"     paste would insert: {shown(clip[:120])!r}")
        sending = cmd.verb == "click" and re.search(r"\b(send|post|submit|reply)\b", under, re.I)
        if (sending or {"command", "shift", "d"} <= keys) and typed_before:
            ui.show(f"     it would send: …{shown(typed_before[-160:])}")
        ok = ui.ask(f"  ⚠️  confirm `{shown(cmd.line)}`{where}{into}?")
        if guard:
            guard.touched = 0.0  # typing the answer is not "touching" the task
        if not ok:
            ui.show("  skipped")
            return "skipped"
    # Another app may be in front by now: the model took seconds, or you answered in the terminal.
    if target is not None and cmd.verb != "open" and not ax.activate(target[0]):
        ui.show(f"  ✗ could not return to {shown(target[1])}; nothing was sent", "error")
        return "invalid"
    ui.show(f"  ▶ {shown(cmd.line)}{where}", "step")

    import pyautogui

    pyautogui.PAUSE = 0.01  # its default sleeps 0.1 s after every call: seconds per drawn line
    if guard:
        guard.self_until = float("inf")  # our own input is not a user touch
    try:
        if cmd.verb == "click" and cmd.element is not None:
            if not ax.press(el):  # AXPress leaves the pointer alone; not every control supports it
                pyautogui.click(p[0], p[1])
        elif cmd.verb == "click":
            pyautogui.click(p[0], p[1], button=cmd.button)
        elif cmd.verb == "double":
            pyautogui.doubleClick(p[0], p[1])
        elif cmd.verb == "move":
            pyautogui.moveTo(p[0], p[1], duration=0.15)
        elif cmd.verb in ("drag", "draw"):  # press, move through every point, release
            # (pyautogui.dragTo fails on macOS with its default button)
            pyautogui.moveTo(p[0], p[1])
            pyautogui.mouseDown(button="left")
            try:
                for x, y in zip(p[2::2], p[3::2]):
                    if guard and guard.stopped:
                        raise Stop
                    pyautogui.moveTo(x, y, duration=0.3 if cmd.verb == "drag" else 0)
                    time.sleep(0.016)  # one screen refresh: faster and drawing apps drop points
            finally:
                pyautogui.mouseUp(button="left")
        elif cmd.verb == "scroll":
            pyautogui.scroll(-cmd.nums[0])  # pyautogui: positive = up
        elif cmd.verb == "type":
            if el is not None and cmd.element is not None and not ax.focus(el):
                pyautogui.click(p[0], p[1])
            role, text_before = ax.focused(target[0]) if target else ("", None)
            if cmd.replace:
                pyautogui.hotkey("command", "a")
            settle = time.monotonic() + 1.5
            while role in ax.LIST_ROLES and time.monotonic() < settle:  # a new note or tab takes a moment to focus
                time.sleep(0.1)
                role, text_before = ax.focused(target[0])
            if role in ax.LIST_ROLES:
                ui.show("  ✗ no text field is focused; nothing was typed", "error")
                return "invalid"
            if not type_text(cmd.text, guard, target):
                ui.show("  ✗ another app came to the front; stopped typing", "error")
                return "invalid"
            if text_before not in (None, cmd.text) and not text_changed(target[0], text_before):
                ui.show("  ✗ the text did not appear", "error")
                return "invalid"
        elif cmd.verb == "window":
            if target is None or not ax.place_window(target[0], cmd.text):
                ui.show("  ✗ this window cannot be moved", "error")
                return "invalid"
        elif cmd.verb == "press" and cmd.text in MEDIA_KEYS:
            media_key(cmd.text)
        elif cmd.verb == "press":
            pyautogui.hotkey(*normalize_keys(cmd.text))
            time.sleep(0.05)  # let the app act on a shortcut before the next step
        elif cmd.verb == "open":
            was = ax.front_app()
            if "://" in cmd.text:  # in the browser already in front, else your default one
                browser = ["-a", target[1]] if target and target[1] in BROWSERS else []
                if subprocess.run(["open", *browser, cmd.text], capture_output=True).returncode:
                    ui.show("  ✗ could not open that page", "error")
                    return "invalid"
                if not browser:
                    ax.wait_front(lambda f: was is not None and f[0] != was[0], timeout=1.5)
                return "ran"
            # argument list, no shell: the name is passed to `open -a` as one argument
            if subprocess.run(["open", "-a", cmd.text], capture_output=True).returncode:
                ui.show(f"  ✗ no app named {shown(cmd.text)!r}", "error")
                return "invalid"
            # `open` returns before the app is in front (its name can differ: "Code")
            if was is None or was[1].casefold() != cmd.text.casefold():  # already in front: nothing to wait for
                ax.wait_front(lambda f: f[1].casefold() == cmd.text.casefold() or (was is not None and f[0] != was[0]), timeout=2)
    finally:
        if guard:
            guard.self_until = time.monotonic() + 0.15  # let our last events drain
    return "ran"


def text_changed(pid: int, before: str, timeout: float = 1.0) -> bool:
    """Did typing reach the focused field? True as well when the field can no longer be read."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ax.focused(pid)[1] != before:
            return True
        time.sleep(0.05)
    return False


def type_text(text: str, guard: Guard | None, target: tuple[int, str] | None = None) -> bool:
    """Type in chunks so Esc-twice can cut long text short. False if the target app lost the front."""
    import pyautogui

    for i in range(0, len(text), 20):
        if guard and guard.stopped:
            raise Stop
        if target is not None and (ax.front_app() or target)[0] != target[0]:
            return False
        chunk = text[i : i + 20]
        if chunk.isascii():
            pyautogui.write(chunk, interval=0.01)
        else:
            type_unicode(chunk)
    return True


def type_unicode(text: str) -> None:
    """Type any text (pyautogui.write drops non-ASCII) as Unicode key events. Never touches the clipboard."""
    import Quartz

    for ch in text:
        for down in (True, False):
            e = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
            Quartz.CGEventKeyboardSetUnicodeString(e, len(ch.encode("utf-16-le")) // 2, ch)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, e)
        time.sleep(0.01)


def release_all() -> None:
    """Stop path: never leave a button or modifier held down."""
    import pyautogui

    pyautogui.mouseUp()
    for k in ("command", "shift", "option", "ctrl"):
        pyautogui.keyUp(k)
