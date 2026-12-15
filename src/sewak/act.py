"""Executor: turns a gated command into mouse, keyboard or Accessibility actions."""

from __future__ import annotations

import subprocess
import time

from . import ax
from .commands import Command
from .guard import Guard, Stop
from .safety import ENTER_KEYS, gate, normalize_keys, shown


def execute(cmd: Command, scale: float, live: bool, guard: Guard | None = None, typed_before: str = "",
            elements: list[ax.Element] | None = None) -> str:
    """Run one command. Returns verdict: ran | dry | skipped | denied | invalid | done | said.

    scale: screenshot pixels -> screen points. Dry-run prints and posts nothing.
    """
    elements = elements or []
    p = [round(n * scale) for n in cmd.nums]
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
    verdict = gate(cmd, typed_before, el.name if el else "")
    if verdict == "deny":
        print(f"  ⛔ denied: {shown(cmd.line)}")
        return "denied"
    if cmd.verb == "open" and (not cmd.text or cmd.text.startswith("-") or len(cmd.text) > 80):
        print(f"  ✗ bad app name: {shown(cmd.line)}")  # a leading - would be read as an option to `open`
        return "invalid"
    if cmd.verb == "wait":
        if live:
            time.sleep(min(cmd.nums[0], 5000) / 1000)
        return "ran" if live else "dry"
    if not live:
        print(f"  · {shown(cmd.line)}{where}" + ("  (would ask)" if verdict == "confirm" else ""))
        return "dry"
    if verdict == "confirm":
        if cmd.verb == "press" and ENTER_KEYS & set(normalize_keys(cmd.text)) and typed_before:
            print(f"     Enter would submit: …{shown(typed_before[-80:])}")
        ok = input(f"  ⚠️  confirm `{shown(cmd.line)}`? [y/N] ").strip().lower() == "y"
        if guard:
            guard.touched = 0.0  # typing the answer is not "touching" the task
        if not ok:
            print("  skipped")
            return "skipped"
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
            # argument list, no shell: the name is passed to `open -a` as one argument
            if subprocess.run(["open", "-a", cmd.text], capture_output=True).returncode:
                print(f"  ✗ no app named {shown(cmd.text)!r}")
                return "invalid"
    finally:
        if guard:
            guard.self_until = time.monotonic() + 0.15  # let our last events drain
    return "ran"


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
