"""Safety gate: every command is denied, confirmed with the user, or allowed.

Sewak just does what you ask. It asks first only for what cannot be taken back:
sending a message or email, paying or buying, throwing away files, mail or an
account, running a terminal command, and typing a secret you did not say.
Never, even with your yes: commands that wreck the Mac (sudo, rm -rf ...) and
links that are not web pages (file:, javascript:).
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from .commands import Command

SECRET_WORDS = re.compile(r"\b(password|passcode|pin|otp|cvv|card number|ssn|seed phrase|private key)\b", re.I)
# Shortcuts that send at once: Mail (cmd+shift+d), many apps (cmd+return is caught with Return).
SEND_SHORTCUTS = [{"command", "shift", "d"}]
# Typed text that could wreck the machine if it lands in a terminal.
DENY = re.compile(
    r"\bsudo\b|\brm\s+-[a-z]*[rf]|\bmkfs\b|\bdd\s+if=|\bchmod\s+-R\b|\bchown\s+-R\b"
    r"|\b(curl|wget)\b[^\n|]*\|\s*(ba|z)?sh\b|:\(\)\s*\{|\bshutdown\b|\breboot\b|\bdiskutil\s+erase",
    re.I,
)
MAX_TYPE = 2000
# Apps where Return runs a command.
TERMINALS = re.compile(r"terminal|iterm|warp|ghostty|alacritty|kitty|wezterm|hyper|tabby|console", re.I)
# Apps where Command+R runs a script.
SCRIPT_HOSTS = re.compile(r"script editor|automator|shortcuts", re.I)
TERMINAL_RUN_KEYS = [{"ctrl", "j"}, {"ctrl", "m"}]  # in a terminal these are Return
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


def gate_url(url: str) -> str:
    """Any web page opens; other kinds of link never (file:, javascript:, a user@ trick)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "deny"
    if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
            or len(url) > MAX_TYPE or any(c.isspace() or not c.isprintable() for c in url)):
        return "deny"
    return "allow"


# What a click must never do without you: send, pay, or destroy something that matters.
CRITICAL_TARGET = re.compile(
    r"\b(send|post|publish|reply|reply all|forward|submit|pay|pay now|buy|buy now|purchase|checkout|check out"
    r"|place order|order now|transfer|donate|subscribe|delete account|delete permanently|delete forever"
    r"|empty trash|erase|uninstall)\b", re.I)
# Apps where Return sends what you wrote.
CHAT_APPS = re.compile(r"messages|whatsapp|slack|telegram|discord|teams|signal|messenger|wechat|mail|outlook", re.I)
# In a browser, a focused field with one of these names is a message box: Return sends it.
CHAT_FIELD = re.compile(r"message|chat|reply|comment|compose|write a|send", re.I)


def gate(cmd: Command, typed_before: str = "", target: str = "", app: str = "", asked: str = "",
         focus: str = "", focus_value: str = "") -> str:
    """'deny' | 'confirm' | 'allow'.

    typed_before: text already typed this task, so a deny phrase split across
    several type commands ("sud" then "o rm ...") is still caught.
    target: names of what a click lands on ("Send", "Pay now").
    asked: the user's own words; a secret they dictated is theirs to type.
    focus: name of the focused control (is Return sending a chat message?).
    app: the app in front.
    """
    if cmd.verb == "open":
        if "://" in cmd.text:
            return gate_url(cmd.text)
        return "allow" if APP_NAME.fullmatch(cmd.text) else "deny"
    in_terminal = bool(TERMINALS.search(app))
    chat = bool(CHAT_APPS.search(app)) or bool(CHAT_FIELD.search(focus))
    if cmd.verb == "type":
        if DENY.search(typed_before[-200:] + cmd.text) or len(cmd.text) > MAX_TYPE:
            return "deny"
        if ("\n" in cmd.text or "\r" in cmd.text) and (in_terminal or chat):  # a line break here is Return
            return "confirm"
        if SECRET_WORDS.search(cmd.text) and cmd.text.casefold() not in asked.casefold():
            return "confirm"
    if cmd.verb == "press":
        if (ch := typed_chars(cmd)) and DENY.search(typed_before[-200:] + ch):
            return "deny"
        keys = set(normalize_keys(cmd.text))
        if keys & ENTER_KEYS and (in_terminal or chat or keys & {"command", "ctrl"}):
            return "confirm"  # runs a command, sends a message, or a send shortcut (cmd+Return)
        if any(combo <= keys for combo in SEND_SHORTCUTS):
            return "confirm"
        if in_terminal and any(combo <= keys for combo in TERMINAL_RUN_KEYS):
            return "confirm"
        if SCRIPT_HOSTS.search(app) and {"command", "r"} <= keys:
            return "confirm"
        # With Command, Delete throws away files, mail, notes, photos; Shift+Command+Delete empties the Trash.
        if DELETE_KEYS & keys and ("command" in keys and DATA_APPS.search(app) or {"command", "shift"} <= keys):
            return "confirm"
    if cmd.verb in ("click", "double") and CRITICAL_TARGET.search(target):
        return "confirm"
    return "allow"


def shown(s: str) -> str:
    """Model text made safe for the terminal: control characters (ANSI escapes) shown escaped."""
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in s)
