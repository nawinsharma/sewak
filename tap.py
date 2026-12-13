"""Listen-only Quartz event tap on its own thread (keyboard/mouse watching).

Needs Accessibility or Input Monitoring for the terminal. Listen-only: it
observes events, never changes or swallows them.
"""

from __future__ import annotations

import sys
import threading
from typing import Callable


def start_tap(kinds: list[int], handler: Callable[[int, object], None]) -> bool:
    """Call handler(event_type, event) for each event of the given kinds.

    Returns False if macOS refused the tap (missing permission).
    """
    ready = threading.Event()
    ok = [False]

    def run() -> None:
        import Quartz

        mask = 0
        for k in kinds:
            mask |= Quartz.CGEventMaskBit(k)

        def cb(proxy, etype, event, refcon):
            if etype in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                Quartz.CGEventTapEnable(tap, True)  # macOS disables slow taps; turn it back on
                return event
            try:
                handler(etype, event)
            except Exception as e:  # a bug in a handler must not kill the tap
                print(f"tap handler error: {e!r}", file=sys.stderr)
            return event

        tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionListenOnly, mask, cb, None,
        )
        if tap is None:
            ready.set()
            return
        src = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetCurrent(), src, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        ok[0] = True
        ready.set()
        Quartz.CFRunLoopRun()

    threading.Thread(target=run, daemon=True).start()
    ready.wait(2)
    return ok[0]
