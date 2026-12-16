"""Notes Sewak keeps between tasks: "remember that I prefer Chrome".

Plain text in ~/.sewak/memory.txt, one note per line, yours to read and edit.
Only what you ask for is saved; the model cannot write here. Notes are sent to
the model you use, so anything that looks like a secret is refused.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

FILE = Path.home() / ".sewak" / "memory.txt"
MAX_NOTES = 50
MAX_CHARS = 200
SECRET = re.compile(
    r"\b(password|passcode|passphrase|pin|otp|cvv|secret|api[ _-]?key|token|private key|seed phrase)\b"
    r"|\b(sk|pk|ghp|gho|xox[abp])[-_][\w-]{8,}|(?:\d[ -]?){12,}", re.I)


def notes() -> list[str]:
    try:
        return [n for n in FILE.read_text().splitlines() if n.strip()][:MAX_NOTES]
    except FileNotFoundError:
        return []


def _save(items: list[str]) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with os.fdopen(os.open(FILE, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), "w") as f:
        f.write("".join(n + "\n" for n in items))


def command(text: str) -> str | None:
    """Handle "remember that ...", "forget ...", "what do you remember"; None if it is something else."""
    t = " ".join(text.split()).strip(" .!?")
    if re.fullmatch(r"what do you remember(?: about me)?|show (?:your |my )?(?:memory|notes)", t, re.I):
        return "\n".join(f"- {n}" for n in notes()) or "Nothing yet. Say: remember that ..."
    if m := re.fullmatch(r"(?:please )?remember(?: that|:) (.+)|(?:please )?remember ((?:i|my|i'm|we|our)\b.+)", t, re.I):
        note = (m.group(1) or m.group(2))[:MAX_CHARS]
        if SECRET.search(note):
            return "That looks like a password or key, so I did not save it."
        items = notes()
        if len(items) >= MAX_NOTES:
            return "My memory is full. Say: forget ... to drop something first."
        if note.casefold() not in (n.casefold() for n in items):
            _save([*items, note])
        return f"I will remember: {note}"
    if m := re.fullmatch(r"(?:please )?forget (everything|(?:that |about )?(.+))", t, re.I):
        items = notes()
        wanted = None if m.group(1).lower() == "everything" else m.group(2).casefold()
        keep = [n for n in items if wanted is not None and wanted not in n.casefold()]
        if len(keep) == len(items):
            return "I had no note about that."
        _save(keep)
        return f"Forgot {len(items) - len(keep)} note(s)."
    return None
