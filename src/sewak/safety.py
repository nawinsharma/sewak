"""Safety gate: every command is denied, confirmed with the user, or allowed.

Order: hard deny (dangerous shell text, never typed) > confirm (Enter, delete
keys, control characters, shell metacharacters, risky words, a target element
with a risky name) > allow. Nothing overrides deny.
"""

from __future__ import annotations

import difflib
import re
from urllib.parse import urlsplit

from .commands import Command

RISKY = re.compile(r"\b(send|delete|remove|pay|buy|purchase|submit|password|checkout|transfer)\b", re.I)
SECRET_WORDS = re.compile(r"\b(password|passcode|pin|otp|cvv|card number|ssn|seed phrase|private key)\b", re.I)
# Shortcuts that send at once: Mail (cmd+shift+d), many apps (cmd+return is caught with Return).
SEND_SHORTCUTS = [{"command", "shift", "d"}]
# Typed text that could wreck the machine if it lands in a terminal.
DENY = re.compile(
    r"\bsudo\b|\brm\s+-[a-z]*[rf]|\bmkfs\b|\bdd\s+if=|\bchmod\s+-R\b|\bchown\s+-R\b"
    r"|\b(curl|wget)\b[^\n|]*\|\s*(ba|z)?sh\b|:\(\)\s*\{|\bshutdown\b|\breboot\b|\bdiskutil\s+erase",
    re.I,
)
SHELL_META = re.compile(r"[|;&$`<>]")
MAX_TYPE = 2000
# Apps where typed text runs as code. Inside them every keystroke asks first.
TERMINALS = re.compile(r"terminal|iterm|warp|ghostty|alacritty|kitty|wezterm|hyper|tabby|console", re.I)
SCRIPT_HOSTS = re.compile(TERMINALS.pattern + r"|script editor|automator|shortcuts", re.I)
APP_NAME = re.compile(r"[\w][\w .'&()+-]{0,79}")  # a plain app name: no slash, no leading dash
SHIFTED = dict(zip("`1234567890-=[]\\;',./", '~!@#$%^&*()_+{}|:"<>?'))  # US layout

ENTER_KEYS = {"return", "enter", "\n", "\r"}
DELETE_KEYS = {"delete", "backspace"}
# Apps where cmd+Delete throws away a whole file, message, note or photo, not a bit of text.
DATA_APPS = re.compile(r"finder|mail|messages|notes|photos|reminders|calendar|contacts|music|files|outlook|slack", re.I)
MODIFIERS = ("command", "option", "ctrl", "shift", "fn")
KEY_ALIASES = {
    "cmd": "command", "win": "command", "super": "command", "meta": "command",
    "opt": "option", "alt": "option", "control": "ctrl",
    "num_enter": "enter", "kp_enter": "enter",
    "del": "delete", "forwarddelete": "delete",
}


def normalize_keys(combo: str) -> list[str]:
    """'enter+cmd' -> ['command', 'enter']: canonical pyautogui names, modifiers first.

    The gate and the executor both use this list, so an alias or a reordered
    combo cannot look harmless to one and act differently in the other.
    """
    keys = [KEY_ALIASES.get(k, k) for k in combo.lower().split("+") if k]
    return sorted(keys, key=lambda k: 0 if k in MODIFIERS else 1)


def typed_chars(cmd: Command) -> str:
    """Text a command puts into the focused field: typed text, or a bare key like `press s`.

    Lets the deny check see a phrase spelled out one key press at a time.
    """
    if cmd.verb == "type":
        return cmd.text
    if cmd.verb == "press":
        keys = normalize_keys(cmd.text)
        if len(keys) == 1 and (len(keys[0]) == 1 or keys[0] == "space"):
            return " " if keys[0] == "space" else keys[0]
        if len(keys) == 2 and keys[0] == "shift" and len(keys[1]) == 1:  # shift+\ types |
            return SHIFTED.get(keys[1], keys[1].upper())
    return ""


SEARCH_HOSTS = {"google.com", "youtube.com"}


def gate_url(url: str, asked: str) -> str:
    """Web pages only. A site you did not name asks first: a page could have talked
    the model into it, and an address can carry your data away."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
    except ValueError:
        return "deny"
    if (parts.scheme not in ("http", "https") or not host or parts.username is not None
            or host == "localhost" or re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?|0x[0-9a-f]+", host, re.I)
            or len(url) > MAX_TYPE or any(c.isspace() or not c.isprintable() for c in url)):
        return "deny"
    named = re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.\w)", asked, re.I)
    return "allow" if host in SEARCH_HOSTS or named or said_like(host, asked) else "confirm"


def said_like(host: str, asked: str) -> bool:
    """Did the user name this site, spelled out or misheard?
    Spelled out must give the exact host ('n-a-w-i-n.space' -> nawin.space). Misheard names
    count only for a short list of well-known sites ('excalator' -> excalidraw.com)."""
    from .instant import SITES

    words = re.findall(r"[a-z0-9.-]+", asked.lower())
    if host in (w.replace("-", "").strip(".") for w in words):
        return True
    known = {urlsplit(url).hostname.removeprefix("www."): name for name, url in SITES.items()}
    if host not in known:
        return False
    name = known[host].split()[0]
    return any(difflib.SequenceMatcher(None, name, w).ratio() >= 0.6 for w in re.findall(r"[a-z0-9]+", asked.lower()))


BROWSER_APPS = {"Google Chrome", "Safari", "Firefox", "Arc", "Brave Browser", "Microsoft Edge", "Opera", "Vivaldi"}
ADDRESS_BAR = re.compile(r"address|search|url|location", re.I)


def gate(cmd: Command, typed_before: str = "", target: str = "", app: str = "", asked: str = "",
         focus: str = "", focus_value: str = "") -> str:
    """'deny' | 'confirm' | 'allow'.

    typed_before: text already typed this task, so a deny phrase split across
    several type commands ("sud" then "o rm ...") is still caught.
    target: name of the element the command lands on; a risky name ("Send",
    "Delete", "Pay") asks even when nothing else would.
    asked: the user's own request. A risky word the user dictated ("write buy
    milk") does not ask: typing submits nothing, and Enter still asks.
    focus, focus_value: name and text of the focused control (for Return in a browser's address bar).
    app: the front app; in a terminal every typed character asks first.
    """
    if cmd.verb == "open" and "://" in cmd.text:
        return gate_url(cmd.text, asked)
    if cmd.verb == "open":
        if not APP_NAME.fullmatch(cmd.text):
            return "deny"
        return "confirm" if SCRIPT_HOSTS.search(cmd.text) else "allow"
    if TERMINALS.search(app) and cmd.verb in ("type", "press"):  # any key, paste included
        return "deny" if DENY.search(typed_before[-200:] + typed_chars(cmd)) else "confirm"
    if cmd.verb == "type":
        if DENY.search(typed_before[-200:] + cmd.text) or len(cmd.text) > MAX_TYPE:
            return "deny"
        # control characters (\n, \r, \t, escapes) can press Enter or move focus;
        # shell metacharacters mean it may be a command line
        if any(not c.isprintable() for c in cmd.text) or SHELL_META.search(cmd.text):
            return "confirm"
        if SECRET_WORDS.search(cmd.text) and cmd.text.casefold() not in asked.casefold():
            return "confirm"
    if cmd.verb == "press":
        if (ch := typed_chars(cmd)) and DENY.search(typed_before[-200:] + ch):
            return "deny"
        keys = set(normalize_keys(cmd.text))
        # Return in a browser's address bar loads what it holds: a search, or a site the gate checks.
        if keys & ENTER_KEYS and len(keys) == 1 and app in BROWSER_APPS and ADDRESS_BAR.search(focus):
            value = focus_value.strip()
            first = value.split()[0] if value else ""
            if re.search(r"[:/\\]", value) or "." in first:  # an address of some kind: the URL rules decide
                url = first if "://" in first else "https://" + first
                return "allow" if gate_url(url, asked) == "allow" else "confirm"
            if " " in value and not RISKY.search(value):  # several plain words: a search
                return "allow"
        if ENTER_KEYS & keys or any(combo <= keys for combo in SEND_SHORTCUTS):
            return "confirm"
        # Delete or Backspace on its own removes a character or what is selected in the app you
        # work in: no question. With Command it trashes files, mail, notes; with Shift it can empty the Trash.
        if DELETE_KEYS & keys and ("command" in keys and DATA_APPS.search(app) or {"command", "shift"} <= keys):
            return "confirm"
    if cmd.verb in ("click", "double", "type") and RISKY.search(target):
        return "confirm"
    return "allow"


def shown(s: str) -> str:
    """Model text made safe for the terminal: control characters (ANSI escapes) shown escaped."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in s)
