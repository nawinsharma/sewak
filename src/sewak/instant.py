"""Instant commands: everyday requests run in about a millisecond, no model call.

"scroll down", "new tab", "go back", "zoom in", "open chrome", "open camera",
"type hello". Anything else, or anything longer, goes to the model. Instant
commands pass the same safety gate and dry-run/live mode as everything else.
"""

from __future__ import annotations

import re

from .commands import Command

KEYS = {
    "new tab": "cmd+t", "close tab": "cmd+w", "close this tab": "cmd+w", "reopen tab": "cmd+shift+t",
    "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab", "prev tab": "ctrl+shift+tab",
    "go back": "cmd+[", "back": "cmd+[", "go forward": "cmd+]", "forward": "cmd+]",
    "reload": "cmd+r", "refresh": "cmd+r", "reload page": "cmd+r", "refresh page": "cmd+r",
    "zoom in": "cmd+=", "zoom out": "cmd+-", "reset zoom": "cmd+0",
    "copy": "cmd+c", "copy that": "cmd+c", "paste": "cmd+v", "paste it": "cmd+v", "cut": "cmd+x",
    "undo": "cmd+z", "undo that": "cmd+z", "redo": "cmd+shift+z", "select all": "cmd+a",
    "find": "cmd+f", "search page": "cmd+f", "new window": "cmd+n", "minimize": "cmd+m",
    "full screen": "ctrl+cmd+f", "fullscreen": "ctrl+cmd+f", "switch app": "cmd+tab",
    "page down": "pagedown", "page up": "pageup", "go to top": "cmd+up", "go to bottom": "cmd+down",
    "escape": "escape", "cancel": "escape",
}
SCROLL = {None: 5, "a bit": 2, "a little": 2, "more": 8, "a lot": 15}
APP_ALIASES = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome", "camera": "Photo Booth",
    "photo booth": "Photo Booth", "photobooth": "Photo Booth", "settings": "System Settings",
    "system settings": "System Settings", "vs code": "Visual Studio Code", "vscode": "Visual Studio Code",
    "code": "Visual Studio Code", "mail": "Mail", "messages": "Messages", "notes": "Notes",
    "music": "Music", "photos": "Photos", "finder": "Finder", "calendar": "Calendar", "safari": "Safari",
}
_FILLER = re.compile(r"^(?:(?:hey|ok|okay)\s+)?(?:sewak[,\s]+)?(?:please\s+)?|\s+please$")


def normalize(text: str) -> str:
    """'Hey Sewak, please Scroll down.' -> 'scroll down'"""
    t = " ".join(text.lower().split()).strip(" .!?,")
    return _FILLER.sub("", t).strip(" .!?,")


def split_open(text: str) -> tuple[list[Command], str] | None:
    """'open chrome and search for x' -> (open command, 'search for x').

    Opening the app needs no model, and small local models often forget to.
    """
    m = re.match(r"(.*?\b(?:open|launch|start) .+?)(?:,? and then|,? then|,? and|,) (.+)", " ".join(text.split()), re.I)
    if not m or not (cmds := match(m.group(1))) or cmds[0].verb != "open":
        return None
    rest = m.group(2)
    if cmds[0].text == "Notes" and (note := re.fullmatch(r"(?:write|type|add|note)(?: down)? (.+)", rest, re.I)):
        # a new note, so nothing lands in whichever old note is open
        cmds = [*cmds, Command("press", [], text="cmd+n", line="press cmd+n"), *(match(f"type {note.group(1)}") or [])]
        rest = ""
    return cmds, rest


def match(text: str) -> list[Command] | None:
    """Commands for an everyday request, or None to ask the model."""
    t = normalize(text)
    if t in KEYS:
        return [Command("press", [], text=KEYS[t], line=f"press {KEYS[t]}")]
    if m := re.fullmatch(r"scroll (down|up)(?: (a bit|a little|more|a lot))?", t):
        n = SCROLL[m.group(2)] * (1 if m.group(1) == "down" else -1)
        return [Command("scroll", [n], line=f"scroll {n}")]
    if m := re.fullmatch(r"(?:open|launch|start) ([a-z0-9][a-z0-9 .'&+-]*)", t):
        name = m.group(1).strip()
        if len(name.split()) <= 3 and " and " not in f" {name} ":  # "open chrome and search..." is a task
            app = APP_ALIASES.get(name, name.title())
            return [Command("open", [], text=app, line=f'open "{app}"')]
    if m := re.fullmatch(r"type (.+)", text.strip().rstrip(".!?"), re.I):  # keep the user's casing
        words = m.group(1).strip().strip('"')
        return [Command("type", [], text=words, line=f'type "{words}"')]
    return None
