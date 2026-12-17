"""Claude through the Claude Code CLI you are signed in to: no API key needed.

Runs `claude -p` as a plain text model: no tools, no MCP servers, no hooks or
CLAUDE.md (--safe-mode), nothing saved. One process serves a whole task, so
only the first turn pays its start-up. Sewak never reads your Claude sign-in.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

WORKDIR = Path.home() / ".sewak" / "claude"  # empty: no project files or settings to pick up
REPLY_TIMEOUT_S = 120
DRAIN_S = 1.5  # how long to wait for a reply we stopped reading before starting a fresh process


class Failed(Exception):
    """The CLI is missing, signed out, or reported an error."""


def find() -> str:
    home = Path.home()
    usual = f"{home}/.local/bin:{home}/.claude/local:/opt/homebrew/bin:/usr/local/bin"
    path = shutil.which("claude") or shutil.which("claude", path=usual)
    if not path:
        raise Failed("Claude Code is not installed. Get it from claude.com/claude-code, then run `claude` once to sign in.")
    return path


def environment(base: dict[str, str]) -> dict[str, str]:
    """Your environment, minus API keys (they would be billed instead of your plan) and
    the variables that make Claude Code think it runs inside another session."""
    keep = ("CLAUDE_CODE_USE_", "CLAUDE_CODE_SKIP_", "CLAUDE_CODE_OAUTH_TOKEN")
    drop = ("CLAUDE_CODE_", "CLAUDE_AGENT_SDK", "CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT",
            "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
    return {k: v for k, v in base.items() if k.startswith(keep) or not k.startswith(drop)}


class Session:
    def __init__(self, model: str, system: str, effort: str) -> None:
        WORKDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.key = (model, system, effort)
        self.asks = 0
        self.busy = False  # a reply is still coming that nobody reads any more
        self.events: queue.Queue[dict | None] = queue.Queue()
        self.proc = subprocess.Popen(
            [find(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
             "--include-partial-messages", "--no-session-persistence", "--safe-mode", "--disable-slash-commands",
             "--tools", "", "--strict-mcp-config", "--model", model, "--effort", effort, "--system-prompt", system],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", cwd=WORKDIR, env=environment(dict(os.environ)),
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                self.events.put(json.loads(line))
            except ValueError:
                continue
        self.events.put(None)  # the process ended

    def ready(self) -> bool:
        """Alive, with the last reply finished (waiting a moment for it if needed)."""
        deadline = time.monotonic() + DRAIN_S
        while self.busy and self.proc.poll() is None:
            try:
                event = self.events.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                return False
            if event is None or event.get("type") == "result":
                self.busy = False
        return self.proc.poll() is None

    def ask(self, content: list[dict]) -> Iterator[str]:
        self.busy = True
        self.asks += 1
        try:
            self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n")
            self.proc.stdin.flush()
        except OSError:
            raise Failed("Claude Code stopped. Run `claude` in a terminal to check it works.") from None
        while True:
            try:
                event = self.events.get(timeout=REPLY_TIMEOUT_S)
            except queue.Empty:
                raise Failed("Claude Code did not answer in time.") from None
            if event is None:
                raise Failed("Claude Code stopped. Run `claude` in a terminal to check it works.")
            if event.get("type") == "stream_event":
                text = event["event"].get("delta", {}).get("text")
                if text:
                    yield text
            elif event.get("type") == "result":
                self.busy = False
                if event.get("is_error"):
                    raise Failed(f"Claude Code: {event.get('result') or event.get('subtype')}")
                if event.get("stop_reason") == "refusal":
                    from .providers import Refused

                    raise Refused
                return

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()


_session: Session | None = None
_spare: Session | None = None  # started while the current one works, so a swap costs nothing
SWAP_AFTER = 3  # turns; every turn repeats the whole state, so a long conversation only slows replies


def stream(model: str, system: str, content: list[dict], effort: str) -> Iterator[str]:
    """Every turn carries the full task state, so a fresh process can take over at any point."""
    global _session, _spare
    key = (model, system, effort)
    if _session is not None and _spare is not None and _spare.key == key and _session.asks >= SWAP_AFTER:
        _session.close()
        _session, _spare = _spare, None
    if _session is None or _session.key != key or not _session.ready():
        close()
        _session = Session(*key)
    if _session.asks == SWAP_AFTER - 1 and _spare is None:
        _spare = Session(*key)
    yield from _session.ask(content)


def prewarm(model: str, system: str, effort: str) -> None:
    """Start the CLI ahead of the first request: costs no tokens, saves its ~1 s start-up."""
    global _session
    if _session is None or _session.key != (model, system, effort):
        close()
        _session = Session(model, system, effort)


def restart() -> None:
    """End of a task: a fresh conversation, already started for the next one."""
    global _session, _spare
    if _session is not None:
        key = _session.key
        _session.close()
        _session, _spare = _spare, None
        prewarm(*key)


def close() -> None:
    global _session, _spare
    for session in (_session, _spare):
        if session is not None:
            session.close()
    _session = _spare = None


atexit.register(close)
