"""Where Sewak talks to you: the terminal, or the Mac app when serve.py takes over.

kind tells the app how to show a line: reply (an answer to you), step (something
it did), error (something that did not work), info (everything else).
"""

from __future__ import annotations

from collections.abc import Callable


def _print(text: str, kind: str) -> None:
    print(text)


def _input(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().lower() == "y"


_show: Callable[[str, str], None] = _print
_ask: Callable[[str], bool] = _input


def use(show: Callable[[str, str], None], ask: Callable[[str], bool]) -> None:
    global _show, _ask
    _show, _ask = show, ask


def show(text: str, kind: str = "info") -> None:
    _show(text, kind)


def ask(question: str) -> bool:
    """A yes/no question. Anything but a clear yes is a no."""
    return _ask(question)
