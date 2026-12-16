"""The user stays in charge: Esc twice stops, touching mouse or keyboard pauses."""

from __future__ import annotations

import os
import sys
import time

ESC_KEYCODE = 53
QUIET_S = 2.0  # resume after this much user idle time


class Stop(Exception):
    """The user pressed Esc twice."""


class Guard:
    def __init__(self) -> None:
        self.stopped = False
        self.touched = 0.0  # monotonic time of last user input
        self.self_until = 0.0  # ignore non-Esc events until then: they are ours
        self._last_esc = 0.0

    def start(self) -> bool:
        """Start watching. False if macOS refused (needs Accessibility / Input Monitoring)."""
        import Quartz

        from .tap import start_tap

        kinds = [
            Quartz.kCGEventKeyDown, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventRightMouseDown,
            Quartz.kCGEventMouseMoved, Quartz.kCGEventScrollWheel, Quartz.kCGEventLeftMouseDragged,
        ]
        return start_tap(kinds, self._on_event)

    def reset(self) -> None:
        """Forget earlier touches when a new stage starts. A stop is kept: it ends the
        whole request, and only the next request clears it."""
        self.touched = 0.0
        self._last_esc = 0.0

    def _on_event(self, etype: int, event) -> None:
        import Quartz

        now = time.monotonic()
        if Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUnixProcessID) == os.getpid():
            return
        is_esc = etype == Quartz.kCGEventKeyDown and Quartz.CGEventGetIntegerValueField(
            event, Quartz.kCGKeyboardEventKeycode
        ) == ESC_KEYCODE
        if is_esc:  # checked even while we are posting input: the stop must always work
            if now - self._last_esc < 1.0:
                self.stopped = True
            self._last_esc = now
        elif now < self.self_until:
            return  # likely our own input echoing back
        self.touched = now

    def touched_since(self, t: float) -> bool:
        return self.touched > t

    def wait_quiet(self) -> None:
        while not self.stopped and time.monotonic() - self.touched < QUIET_S:
            time.sleep(0.1)


def start_guard() -> Guard:
    guard = Guard()
    if not guard.start():
        sys.exit("Could not watch the keyboard (Esc-twice stop). Allow Accessibility and Input "
                 "Monitoring for Sewak (or your terminal, if you run it there) in System Settings > Privacy & Security. Refusing to run live.")
    return guard
