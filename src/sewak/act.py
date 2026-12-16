"""Executor: turns a gated command into mouse, keyboard or Accessibility actions."""

from __future__ import annotations

import subprocess
import time

from . import ax
from .commands import Command
from .guard import Guard, Stop
from .safety import ENTER_KEYS, gate, normalize_keys, shown


def execute(cmd: Command, scale: float, live: bool, guard: Guard | None = None, typed_before: str = "",
            elements: list[ax.Element] | None = None, app: str = "") -> str:
    """Run one command. Returns verdict: ran | dry | skipped | denied | invalid | done | said.

    scale: screenshot pixels -> screen points. Dry-run prints and posts nothing.
    """
    elements = elements or []
    p = [round(n * scale) for n in cmd.nums] if cmd.verb in ("click", "double", "move", "drag") else []
    el = None
    if cmd.element is not None:
        el = next((e for e in elements if e.id == cmd.element), None)
        if el is None:
            print(f"  ✗ no element #{cmd.element} this turn: {shown(cmd.line)}")
            return "invalid"
        p = [round(c) for c in el.center]
    elif cmd.verb in ("click", "double") and elements:
        el = ax.hit(elements, p[0], p[1])  # what the pixel click lands on, for the name check
    where = f'  -> #{el.id} {el.role} "{shown(el.name)}"' if el else (f"  -> points {p}" if p else "")
    if cmd.verb == "say":
        print(f"  💬 {shown(cmd.text)}")
        return "said"
    if cmd.verb == "done":
        print(f"  ✅ {shown(cmd.text)}")
        return "done"
    if cmd.verb in ("type", "press", "click", "double"):
        now = current_app(app)  # the front app may have changed since the element list was read
        if app and now != app and el is not None:
            if cmd.element is not None:
                print(f"  ✗ front app changed ({shown(app)} -> {shown(now)}); element list is stale")
                return "invalid"
            el = None  # a pixel click no longer lands on the listed element
        app = f"{app} {now}"  # the terminal rule applies if either app is a terminal
    verdict = gate(cmd, typed_before, el.name if el else "", app)
    if verdict == "deny":
        print(f"  ⛔ denied: {shown(cmd.line)}")
        return "denied"
    if cmd.verb == "wait":
        if live:
            time.sleep(min(cmd.nums[0], 5000) / 1000)
        return "ran" if live else "dry"
    if not live:
        print(f"  · {shown(cmd.line)}{where}" + ("  (would ask)" if verdict == "confirm" else ""))
        return "dry"
    if verdict == "confirm":
        before = ax.front_app()
        keys = set(normalize_keys(cmd.text)) if cmd.verb == "press" else set()
        if ENTER_KEYS & keys and typed_before:
            print(f"     Enter would submit: …{shown(typed_before[-80:])}")
        if {"command", "v"} <= keys:
            clip = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout
            print(f"     paste would insert: {shown(clip[:120])!r}")
        ok = input(f"  ⚠️  confirm `{shown(cmd.line)}`? [y/N] ").strip().lower() == "y"
        if guard:
            guard.touched = 0.0  # typing the answer is not "touching" the task
        if not ok:
            print("  skipped")
            return "skipped"
        # Answering made the terminal the front app: go back, or the input would land in it.
        if before is not None and not ax.activate(before[0]):
            print(f"  ✗ could not return to {shown(before[1])}; nothing was sent")
            return "invalid"
    print(f"  ▶ {shown(cmd.line)}{where}")

    import pyautogui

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
        elif cmd.verb == "drag":
            pyautogui.moveTo(p[0], p[1])
            pyautogui.dragTo(p[2], p[3], duration=0.3)
        elif cmd.verb == "scroll":
            pyautogui.scroll(-cmd.nums[0])  # pyautogui: positive = up
        elif cmd.verb == "type":
            if el is not None and cmd.element is not None and not ax.focus(el):
                pyautogui.click(p[0], p[1])
            type_text(cmd.text, guard)
        elif cmd.verb == "press":
            pyautogui.hotkey(*normalize_keys(cmd.text))
        elif cmd.verb == "open":
            was = ax.front_app()
            # argument list, no shell: the name is passed to `open -a` as one argument
            if subprocess.run(["open", "-a", cmd.text], capture_output=True).returncode:
                print(f"  ✗ no app named {shown(cmd.text)!r}")
                return "invalid"
            # `open` returns before the app is in front (its name can differ: "Code")
            ax.wait_front(lambda f: f[1].casefold() == cmd.text.casefold() or (was is not None and f[0] != was[0]))
    finally:
        if guard:
            guard.self_until = time.monotonic() + 0.15  # let our last events drain
    return "ran"


def current_app(fallback: str) -> str:
    """Name of the app in front right now; the fallback where AppKit is unavailable."""
    try:
        return (ax.front_app() or (0, fallback))[1]
    except Exception:
        return fallback


def type_text(text: str, guard: Guard | None) -> None:
    """Type in chunks so Esc-twice can cut long text short."""
    import pyautogui

    for i in range(0, len(text), 20):
        if guard and guard.stopped:
            raise Stop
        chunk = text[i : i + 20]
        if chunk.isascii():
            pyautogui.write(chunk, interval=0.01)
        else:
            type_unicode(chunk)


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
