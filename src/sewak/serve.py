"""The brain behind the Mac app: JSON lines on stdin and stdout, no network port.

    app -> brain   {"type": "task", "text": ..., "live": bool, "model": ..., "speak": bool}
                   {"type": "answer", "id": n, "ok": bool}    {"type": "stop"}
    brain -> app   {"type": "ready"}   {"type": "line", "kind": ..., "text": ...}
                   {"type": "ask", "id": n, "text": ...}   {"type": "finished"}

The app owns this process: when the app goes away stdin closes, and so does this.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import sys
import threading

from . import cli, ui
from .guard import Guard, start_guard

DECORATION = " \n✗💬✅⛔▶·⚡⏸⏹📷⚠️️"
DEFAULT_MODEL = "claude-code:opus"


def friendly(text: str) -> str:
    """A command line in plain words: 'click #7  -> #7 button "Send"' -> 'Click “Send”'.
    What is typed or pressed is always shown as it is."""
    text = text.replace("  (would ask)", " (would ask first)")
    text = re.sub(r"^confirm `(.*?)`(.*)\?$", r"\1\2?", text, flags=re.S)
    text = re.sub(r' *-> points \[[\d, ]+\]', "", text)
    if m := re.match(r'(click|double|type|set) #\d+ ?(.*?) *-> #\d+ (\w+) "(.*?)"(.*)$', text, re.S):
        verb, typed, role, name, rest = m.groups()
        place = f"“{name}”" if name else f"a {role}"
        text = {"click": f"click {place}", "double": f"double-click {place}", "type": f"type {typed} into {place}",
                "set": f"replace the text in {place} with {typed}"}[verb] + rest
    else:
        text = re.sub(r' *-> #\d+ \w+ "(.*?)"', r" on “\1”", text)
    text = re.sub(r'^open "(.*?)"', r"open \1", text)
    return text[:1].upper() + text[1:]


class Brain:
    def __init__(self, out) -> None:
        self.out = out
        self.lock = threading.Lock()
        self.tasks: queue.Queue[dict | None] = queue.Queue()
        self.answers: queue.Queue[tuple[int, bool]] = queue.Queue()
        self.asked = 0
        self.guard: Guard | None = None
        self.stopped = threading.Event()

    def send(self, **event) -> None:
        with self.lock:
            self.out.write(json.dumps(event) + "\n")
            self.out.flush()

    def show(self, text: str, kind: str) -> None:
        text = text.strip(DECORATION)
        if kind == "step":
            text = friendly(text)
        if text:
            self.send(type="line", kind=kind, text=text)

    def ask(self, question: str) -> bool:
        if self.stopped.is_set():
            return False
        self.asked += 1
        self.send(type="ask", id=self.asked, text=friendly(question.strip(DECORATION)))
        while True:
            number, ok = self.answers.get()
            if number in (self.asked, -1):  # a late answer to an earlier question does not count; -1: stop
                return ok

    def stop(self) -> None:
        self.stopped.set()
        if self.guard is not None:
            self.guard.stopped = True
        self.answers.put((-1, False))

    def listen(self, lines) -> None:
        """Reader thread: stop and answers must get through while a task runs."""
        for line in lines:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            kind = message.get("type")
            if kind == "task":
                self.tasks.put(message)
            elif kind == "answer":
                self.answers.put((int(message.get("id", 0)), message.get("ok") is True))
            elif kind == "stop":
                self.stop()
        self.stop()
        self.tasks.put(None)

    def work(self, message: dict) -> None:
        live = message.get("live") is True
        args = argparse.Namespace(
            model=message.get("model") or DEFAULT_MODEL, live=live, effort="low", base_url=None,
            camera=False, speak=message.get("speak") is True)
        self.stopped.clear()
        while not self.answers.empty():
            self.answers.get_nowait()
        try:
            if live and self.guard is None:
                self.guard = start_guard()
            if self.guard is not None:
                self.guard.stopped = self.stopped.is_set()
            cli.handle(str(message.get("text", "")), args, 15 if live else 1, self.guard if live else None)
        except SystemExit as e:  # the rest of Sewak explains fatal problems this way
            self.send(type="line", kind="error", text=str(e))
        except Exception as e:
            print(f"task failed: {e!r}", file=sys.stderr)
            self.send(type="line", kind="error", text=f"Something went wrong: {type(e).__name__}")
        self.send(type="finished")


def main() -> None:
    # Keep the pipe to the app clean: anything that prints by itself goes to the log (stderr).
    out = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    brain = Brain(out)
    ui.use(brain.show, brain.ask)
    threading.Thread(target=brain.listen, args=(sys.stdin,), daemon=True).start()
    brain.send(type="ready")

    def prewarm() -> None:  # Claude and the screen size ready before the first request
        try:
            from . import providers
            from .prompt import system_prompt
            from .screen import size

            providers.prewarm(DEFAULT_MODEL, system_prompt(*size()))
        except BaseException as e:  # no Screen Recording yet, say: the first request reports it
            print(f"prewarm skipped: {e!r}", file=sys.stderr)

    threading.Thread(target=prewarm, daemon=True).start()
    while (message := brain.tasks.get()) is not None:  # main thread: AppKit needs its run loop
        brain.work(message)


if __name__ == "__main__":
    main()
