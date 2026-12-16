"""Instant commands: everyday requests run in about a millisecond, no model call.

"scroll down", "new tab", "go back", "zoom in", "open chrome", "open camera",
"type hello". Anything else, or anything longer, goes to the model. Instant
commands pass the same safety gate and dry-run/live mode as everything else.
"""

from __future__ import annotations

import difflib
import re
from functools import cache
from pathlib import Path
from urllib.parse import quote_plus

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
    "pause": "playpause", "play": "playpause", "resume": "playpause", "pause music": "playpause",
    "play music": "playpause", "pause the music": "playpause", "next song": "nexttrack", "next track": "nexttrack",
    "skip": "nexttrack", "skip this song": "nexttrack", "previous song": "prevtrack", "previous track": "prevtrack",
    "volume up": "volumeup", "louder": "volumeup", "turn it up": "volumeup",
    "volume down": "volumedown", "quieter": "volumedown", "turn it down": "volumedown",
    "mute": "mute", "unmute": "mute",
}
WINDOW = {
    "left": r"(?:(?:move|snap|put) )?(?:the |this )?(?:window )?(?:to the )?left(?: half)?",
    "right": r"(?:(?:move|snap|put) )?(?:the |this )?(?:window )?(?:to the )?right(?: half)?",
    "full": r"maximi[sz]e(?: (?:the |this )?window)?|fill (?:the )?screen",
    "center": r"cent(?:er|re) (?:the |this )?window",
}
SITES = {"youtube": "https://www.youtube.com", "google": "https://www.google.com",
         "gmail": "https://mail.google.com", "github": "https://github.com", "excalidraw": "https://excalidraw.com",
         "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai", "figma": "https://www.figma.com",
         "netflix": "https://www.netflix.com", "linkedin": "https://www.linkedin.com", "twitter": "https://x.com",
         "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
         "wikipedia": "https://www.wikipedia.org", "amazon": "https://www.amazon.com", "maps": "https://maps.google.com",
         "google docs": "https://docs.google.com", "google drive": "https://drive.google.com"}
BROWSER_NAMES = {"chrome": "Google Chrome", "google chrome": "Google Chrome", "safari": "Safari",
                 "firefox": "Firefox", "arc": "Arc", "brave": "Brave Browser", "edge": "Microsoft Edge"}
DOMAIN = r"(?:[a-z0-9-]+\.)+(?:com|org|net|io|ai|app|dev|co|in|np|edu|gov|uk|eu)"
BROWSER_APPS = {"Google Chrome", "Safari", "Arc", "Firefox", "Brave Browser", "Microsoft Edge"}
SCROLL = {None: 5, "a bit": 2, "a little": 2, "more": 8, "a lot": 15}
APP_ALIASES = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome", "camera": "Photo Booth",
    "photo booth": "Photo Booth", "photobooth": "Photo Booth", "settings": "System Settings",
    "system settings": "System Settings", "vs code": "Visual Studio Code", "vscode": "Visual Studio Code",
    "code": "Visual Studio Code", "mail": "Mail", "messages": "Messages", "notes": "Notes",
    "music": "Music", "photos": "Photos", "finder": "Finder", "calendar": "Calendar", "safari": "Safari",
}
APP_FOLDERS = ("/Applications", "/Applications/Utilities", "/System/Applications",
               "/System/Applications/Utilities", str(Path.home() / "Applications"))


@cache
def installed_apps() -> tuple[str, ...]:
    return tuple(sorted({p.stem for folder in APP_FOLDERS for p in Path(folder).glob("*.app")}))


def site_named(name: str) -> str | None:
    """A well-known website a spoken name means: 'excalator' -> excalidraw.com."""
    close = difflib.get_close_matches(name.casefold(), SITES, n=1, cutoff=0.6)  # few sites: looser is safe
    return SITES[close[0]] if close else None


def app_named(name: str, apps: tuple[str, ...] | None = None) -> str | None:
    """The installed app a spoken name means: 'gelkulator' -> 'Calculator'. None if nothing is close."""
    apps = installed_apps() if apps is None else apps
    by_name = {a.casefold(): a for a in apps}
    if name.casefold() in by_name:
        return by_name[name.casefold()]
    close = difflib.get_close_matches(name.casefold(), by_name, n=1, cutoff=0.7)
    return by_name[close[0]] if close else None


_FILLER = re.compile(r"^(?:(?:hey|ok|okay)\s+)?(?:sewak[,\s]+)?(?:please\s+)?|\s+please$")


def normalize(text: str) -> str:
    """'Hey Sewak, please Scroll down.' -> 'scroll down'"""
    t = " ".join(text.lower().split()).strip(" .!?,")
    return _FILLER.sub("", t).strip(" .!?,")


def _open(what: str) -> list[Command]:
    return [Command("open", [], text=what, line=f'open "{what}"')]


def search_url(query: str, youtube: bool = False) -> str:
    base = "https://www.youtube.com/results?search_query=" if youtube else "https://www.google.com/search?q="
    return base + quote_plus(query)


def web(text: str) -> list[Command] | None:
    """'search youtube for lofi', 'play lofi on youtube', 'google flights to Delhi', 'go to apple.com'"""
    t = _FILLER.sub("", " ".join(text.split()).strip(" .!?,"))
    if m := re.fullmatch(r"(?:search|look) (?:on )?(youtube|google|the web) for (.+)"
                         r"|(?:search(?: for)?|find|play) (.+) on (youtube|google)|google (?!chrome\b)(.+)", t, re.I):
        site, query = (m.group(1) or m.group(4) or "google").lower(), m.group(2) or m.group(3) or m.group(5)
        return _open(search_url(query, site == "youtube"))
    if m := re.fullmatch(rf"(?:open|go to|visit) (?:https?://)?((?:www\.)?{DOMAIN})", t, re.I):
        return _open(f"https://{m.group(1).lower()}")
    if (m := re.fullmatch(r"(?:open|go to) (\w+)", t, re.I)) and m.group(1).lower() in SITES:
        return _open(SITES[m.group(1).lower()])
    return None


def split_open(text: str) -> tuple[list[Command], str] | None:
    """'open chrome and search for x' -> (open command, 'search for x').

    Opening the app needs no model, and small local models often forget to.
    """
    m = re.match(r"(.*?\b(?:open|launch|start) .+?)(?:,? and then|,? then|,? and|,) (.+)", " ".join(text.split()), re.I)
    if not m or not (cmds := match(m.group(1))) or cmds[0].verb != "open":
        return None
    rest = m.group(2)
    query = re.fullmatch(r"(?:search|google|look up)(?: for)? (.+)", rest.strip(" .!?"), re.I)
    if query and not re.search(r"\b(?:and|then)\b", query.group(1), re.I):  # "... and open the first one" is a task
        if cmds[0].text in BROWSER_APPS:
            return [*cmds, *_open(search_url(query.group(1)))], ""
        if cmds[0].text == SITES["youtube"]:
            return _open(search_url(query.group(1), youtube=True)), ""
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
    if cmds := web(text):
        return cmds
    for place, pattern in WINDOW.items():
        if re.fullmatch(pattern, t):
            return [Command("window", [], text=place, line=f"window {place}")]
    if m := re.fullmatch(r"scroll (down|up)(?: (a bit|a little|more|a lot))?", t):
        n = SCROLL[m.group(2)] * (1 if m.group(1) == "down" else -1)
        return [Command("scroll", [n], line=f"scroll {n}")]
    if m := re.fullmatch(r"(?:open|launch|start) ([a-z0-9][a-z0-9 .'&+-]*)", t):
        name = m.group(1).strip()
        browser = None
        if b := re.fullmatch(r"(.+?) (?:in|on|with|using) (?:the )?(" + "|".join(BROWSER_NAMES) + ")", name):
            name, browser = b.group(1), BROWSER_NAMES[b.group(2)]
        if len(name.split()) <= 3 and " and " not in f" {name} ":  # "open chrome and search..." is a task
            in_browser = [Command("open", [], text=browser, line=f'open "{browser}"')] if browser else []
            app = None if browser else APP_ALIASES.get(name) or app_named(name)
            if app:
                return [Command("open", [], text=app, line=f'open "{app}"')]
            if site := SITES.get(name) or site_named(name):
                return [*in_browser, *_open(site)]
            # not an app or site we know: the model works out what was meant
    if m := re.fullmatch(r"type (.+)", text.strip().rstrip(".!?"), re.I):  # keep the user's casing
        words = m.group(1).strip().strip('"')
        return [Command("type", [], text=words, line=f'type "{words}"')]
    return None
