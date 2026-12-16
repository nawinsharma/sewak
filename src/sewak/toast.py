"""Short messages on screen: what Sewak heard, what it says, that it is listening.

Runs as its own small process (`python -m sewak.toast`) so the main loop never has
to drive AppKit. Fed JSON lines on stdin: {"text": ..., "seconds": n} shows a
message, {"text": ""} hides it. Never takes focus or clicks; left out of screenshots.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading

MAX_SECONDS = 4.0
QUESTION_SECONDS = 30.0  # a question stays until it is answered (or this long)

_helper: subprocess.Popen | None = None


def show(text: str, seconds: float = 3.5) -> None:
    """Show text near the top of the screen for a few seconds (messages at most MAX_SECONDS,
    questions at most QUESTION_SECONDS), or until hide()."""
    global _helper
    if _helper is None or _helper.poll() is not None:
        try:
            _helper = subprocess.Popen([sys.executable, "-m", "sewak.toast"], stdin=subprocess.PIPE, text=True)
        except OSError:
            return
    try:
        _helper.stdin.write(json.dumps({"text": text, "seconds": seconds}) + "\n")
        _helper.stdin.flush()
    except OSError:
        _helper = None  # it went away; the next message starts a new one


def hide() -> None:
    if _helper is not None:
        show("")


def main() -> None:
    import Quartz
    from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered, NSColor,
                        NSFont, NSPanel, NSScreen, NSStatusWindowLevel, NSTextField, NSTimer)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(((0, 0), (10, 10)), 1 << 7, NSBackingStoreBuffered, False)
    panel.setLevel_(NSStatusWindowLevel)
    panel.setIgnoresMouseEvents_(True)
    panel.setOpaque_(False)
    panel.setBackgroundColor_(NSColor.clearColor())
    panel.setHasShadow_(True)
    panel.setSharingType_(0)  # NSWindowSharingNone: not in Sewak's own screenshots
    panel.setCollectionBehavior_((1 << 0) | (1 << 8))  # all spaces, over full-screen apps
    label = NSTextField.labelWithString_("")
    label.setFont_(NSFont.systemFontOfSize_weight_(17, 0.3))
    label.setTextColor_(NSColor.whiteColor())
    label.setMaximumNumberOfLines_(4)
    label.setPreferredMaxLayoutWidth_(560)
    view = panel.contentView()
    view.setWantsLayer_(True)
    view.layer().setBackgroundColor_(Quartz.CGColorCreateGenericGray(0.08, 0.88))
    view.layer().setCornerRadius_(14)
    view.addSubview_(label)

    pending: list[dict | None] = []
    hide_at = [0.0]

    def read() -> None:
        for line in sys.stdin:
            try:
                pending.append(json.loads(line))
            except ValueError:
                continue
        # Sewak has gone (its end of the pipe closed): leave now, without relying on the run loop.
        os._exit(0)

    def tick(timer) -> None:
        try:
            show_pending()
        except Exception as e:  # never let one bad message stop the timer that hides the window
            print(f"toast: {e!r}", file=sys.stderr)
            panel.orderOut_(None)

    def show_pending() -> None:
        import time

        while pending:
            message = pending.pop(0)
            text = str(message.get("text", ""))[:300]
            if not text:
                panel.orderOut_(None)
                continue
            label.setStringValue_(text)
            label.sizeToFit()
            w, h = label.frame().size.width, label.frame().size.height
            label.setFrameOrigin_((18, 12))
            screen = NSScreen.mainScreen() or (NSScreen.screens() or [None])[0]
            if screen is None:  # display asleep: nothing to show on
                continue
            frame = screen.visibleFrame()
            panel.setFrame_display_(((frame.origin.x + (frame.size.width - w - 36) / 2,
                                      frame.origin.y + frame.size.height - h - 24 - 40), (w + 36, h + 24)), True)
            panel.orderFrontRegardless()
            hide_at[0] = time.monotonic() + min(float(message.get("seconds", 3.5)), QUESTION_SECONDS)
        if panel.isVisible() and time.monotonic() > hide_at[0]:
            panel.orderOut_(None)

    threading.Thread(target=read, daemon=True).start()
    NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.05, True, tick)
    app.run()


if __name__ == "__main__":
    main()
