"""Accessibility element table of the front app (macOS AX API).

The model gets a numbered list of the buttons, fields and links it can see,
and acts with `click #N` / `type #N "..."` instead of guessing pixels.
Pressing through AX also leaves the user's pointer where it is.

macOS imports stay inside functions so the pure helpers test anywhere.
"""

from __future__ import annotations

import time
from functools import cache
from dataclasses import dataclass
from typing import Any

ACTIONABLE = {
    "AXButton", "AXTextField", "AXTextArea", "AXCheckBox", "AXRadioButton", "AXPopUpButton",
    "AXComboBox", "AXLink", "AXMenuButton", "AXMenuItem", "AXSlider", "AXDisclosureTriangle",
    "AXIncrementor", "AXSearchField", "AXTab",
}
MAX_TEXTS = 80  # plain on-screen text, listed so the model can read without a screenshot
LONG = 160  # characters kept of a text or a field's contents
TEXT_ROLES = {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField"}
LIST_ROLES = {"AXOutline", "AXTable", "AXList", "AXBrowser", "AXRow", "AXButton"}  # typing here writes nothing


@dataclass
class Element:
    id: int
    role: str  # "button", "textfield", ...
    name: str
    x: float  # frame in screen points
    y: float
    w: float
    h: float
    ref: Any = None  # AXUIElementRef
    value: str = ""  # what a field or the screen says; kept apart from the name the safety gate reads

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.x + self.w and self.y <= py <= self.y + self.h


def clean(text: str, limit: int = 60) -> str:
    """Untrusted screen text as one short plain line: no newlines or control
    characters (they could forge extra table rows), no double quotes, no angle
    brackets (they could close the <elements> block early)."""
    text = "".join(c if c.isprintable() else " " for c in str(text))
    text = " ".join(text.split()).replace('"', "'").replace("<", "‹").replace(">", "›")
    return text[:limit]


def format_table(elements: list[Element], scale: float) -> str:
    """One line per element, centers in screenshot pixels (points / scale)."""
    lines = []
    for e in elements:
        cx, cy = e.center
        name = clean(e.name, LONG if e.role == "text" else 60)
        value = f" value='{clean(e.value, LONG)}'" if e.value else ""
        lines.append(f'#{e.id} {e.role} "{name}"{value} at {round(cx / scale)},{round(cy / scale)}')
    return "\n".join(lines)


def hit(elements: list[Element], px: float, py: float) -> Element | None:
    """Smallest element containing a point (screen points): what a pixel click lands on."""
    under = [e for e in elements if e.contains(px, py)]
    return min(under, key=lambda e: e.w * e.h, default=None)


def names_at(elements: list[Element], px: float, py: float) -> str:
    """Names of everything under a point, for the safety gate: a plain "$49.99" label
    on top of a "Pay $49.99" button must not hide the button."""
    return " | ".join(e.name for e in elements if e.contains(px, py))


# ---------- macOS ----------

def _attr(el, name: str):
    import ApplicationServices as AS

    err, value = AS.AXUIElementCopyAttributeValue(el, name, None)
    return value if err == 0 else None


def front_app() -> tuple[int, str] | None:
    """(pid, name) of the frontmost app; falls back to the owner of the top normal window."""
    from AppKit import NSWorkspace
    from Foundation import NSDate, NSRunLoop

    # AppKit only learns about app switches while the run loop runs; a command-line
    # process never runs it, so without this the answer is frozen at launch.
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.01))
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is not None:
        return int(app.processIdentifier()), str(app.localizedName() or "")

    import Quartz

    windows = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
        Quartz.kCGNullWindowID,
    )
    for w in windows or []:
        if w.get("kCGWindowLayer") == 0:
            return int(w["kCGWindowOwnerPID"]), str(w.get("kCGWindowOwnerName", ""))
    return None


@cache
def host_pid() -> int | None:
    """The app Sewak runs inside (Terminal, iTerm...), found up the process tree; None in the Mac app.
    Its window is where you watch Sewak, never what Sewak works on."""
    import os
    import subprocess

    from AppKit import NSRunningApplication

    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            return None
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if app is not None and app.activationPolicy() == 0:  # a regular app with a window
            return pid
        out = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        pid = int(out) if out.isdigit() else 0
    return None


def work_app(last: tuple[int, str] | None = None) -> tuple[int, str] | None:
    """The app to work on: the front one; if that is Sewak's own terminal, the app just behind it,
    or else `last`, the one Sewak worked in before you clicked the terminal."""
    import Quartz

    front = front_app()
    host = host_pid()
    if front is None or host is None or front[0] != host:
        return front
    for w in Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []:
        pid = int(w.get("kCGWindowOwnerPID", 0))
        if w.get("kCGWindowLayer") == 0 and pid != host and w.get("kCGWindowOwnerName") not in ("Window Server", "Dock"):
            return pid, str(w.get("kCGWindowOwnerName", ""))
    return last or front


def wait_front(wanted, timeout: float = 3.0) -> bool:
    """Wait until wanted((pid, name)) is true of the front app."""
    deadline = time.monotonic() + timeout
    while True:
        front = front_app()
        if front is not None and wanted(front):
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)


def activate(pid: int) -> bool:
    """Bring an app back to the front. False if it did not get there."""
    from AppKit import NSRunningApplication

    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app is None:
        return False
    app.activateWithOptions_(2)  # NSApplicationActivateIgnoringOtherApps
    if wait_front(lambda front: front[0] == pid, timeout=0.7):
        return True
    # macOS may ignore a background process; Accessibility can still do it.
    import ApplicationServices as AS

    AS.AXUIElementSetAttributeValue(AS.AXUIElementCreateApplication(pid), "AXFrontmost", True)
    return wait_front(lambda front: front[0] == pid)


def focused(pid: int) -> tuple[str, str | None]:
    """(role, text) of the app's focused control; text is None when it cannot be read. Never a password."""
    import ApplicationServices as AS

    el = _attr(AS.AXUIElementCreateApplication(pid), "AXFocusedUIElement")
    if el is None or _attr(el, "AXSubrole") == "AXSecureTextField":
        return "", None
    role = str(_attr(el, "AXRole") or "")
    value = _attr(el, "AXValue") if role in TEXT_ROLES else None
    return role, value if isinstance(value, str) else None


def focused_name(pid: int) -> str:
    """Name of the app's focused control ("Address and search bar"), or ""."""
    import ApplicationServices as AS

    el = _attr(AS.AXUIElementCreateApplication(pid), "AXFocusedUIElement")
    if el is None:
        return ""
    return str(next((v for a in ("AXTitle", "AXDescription", "AXPlaceholderValue") if (v := _attr(el, a))), ""))


def elements(front: tuple[int, str] | None = None, max_nodes: int = 4000, max_elements: int = 230,
             budget_s: float = 0.8) -> tuple[str, list[Element]]:
    """Walk the front app's windows. Returns (app name, visible actionable elements).

    Password fields are never read or listed, and nothing under them is walked.
    """
    import ApplicationServices as AS
    import Quartz

    front = front or front_app()
    if front is None:
        return "", []
    pid, app_name = front
    app = AS.AXUIElementCreateApplication(pid)
    # Chrome / Electron only expose web content to AX when asked.
    AS.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)

    screen = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
    sw, sh = screen.size.width, screen.size.height
    deadline = time.monotonic() + budget_s
    window = _attr(app, "AXFocusedWindow") or _attr(app, "AXMainWindow")
    stack = [window] if window is not None else list(_attr(app, "AXWindows") or [])[:1]
    seen: set[tuple] = set()
    found: list[Element] = []
    nodes = texts = 0
    while stack and nodes < max_nodes and len(found) < max_elements and time.monotonic() < deadline:
        el = stack.pop(0)  # breadth-first: top-level controls before deep content
        nodes += 1
        role = _attr(el, "AXRole") or ""
        if _attr(el, "AXSubrole") == "AXSecureTextField":
            continue
        children = _attr(el, "AXChildren")
        if children:
            stack.extend(children)
        is_text = role == "AXStaticText" and texts < MAX_TEXTS
        if role not in ACTIONABLE and not is_text:
            continue
        pos, size = _attr(el, "AXPosition"), _attr(el, "AXSize")
        if pos is None or size is None:
            continue
        _, p = AS.AXValueGetValue(pos, AS.kAXValueCGPointType, None)
        _, s = AS.AXValueGetValue(size, AS.kAXValueCGSizeType, None)
        if s.width < 2 or s.height < 2 or p.x + s.width < 0 or p.y + s.height < 0 or p.x > sw or p.y > sh:
            continue
        name = next((str(v) for a in ("AXTitle", "AXDescription", "AXPlaceholderValue")
                     if (v := _attr(el, a))), "")
        value = clean(_attr(el, "AXValue") or "", LONG) if role in TEXT_ROLES or is_text else ""
        if is_text:
            name, value = value or name, ""
            if not name or any(name == f.name for f in found):
                continue  # often just the label of a button already listed
            texts += 1
        if not name and role not in TEXT_ROLES:
            continue  # an unnamed button tells the model nothing the screenshot doesn't
        key = (role, name, round(p.x), round(p.y), round(s.width), round(s.height))
        if key in seen:
            continue
        seen.add(key)
        found.append(Element(len(found) + 1, "text" if is_text else role.removeprefix("AX").lower(),
                             clean(name, LONG if is_text else 60), p.x, p.y, s.width, s.height, el, value))
    return app_name, found


def place_window(pid: int, where: str) -> bool:
    """Move the app's front window to the left or right half, full size or the center."""
    import ApplicationServices as AS
    import Quartz
    from AppKit import NSScreen

    app = AS.AXUIElementCreateApplication(pid)
    window = _attr(app, "AXFocusedWindow") or _attr(app, "AXMainWindow")
    if window is None:
        return False
    screen = NSScreen.screens()[0]
    free = screen.visibleFrame()  # without menu bar and Dock; y grows upwards
    x, w, h = free.origin.x, free.size.width, free.size.height
    y = screen.frame().size.height - free.origin.y - h
    if where == "center":
        _, size = AS.AXValueGetValue(_attr(window, "AXSize"), AS.kAXValueCGSizeType, None)
        x, y, w, h = x + (w - size.width) / 2, y + (h - size.height) / 2, size.width, size.height
    elif where != "full":
        w /= 2
        x += w if where == "right" else 0
    size = AS.AXValueCreate(AS.kAXValueCGSizeType, Quartz.CGSizeMake(w, h))
    point = AS.AXValueCreate(AS.kAXValueCGPointType, Quartz.CGPointMake(x, y))
    AS.AXUIElementSetAttributeValue(window, "AXSize", size)
    moved = AS.AXUIElementSetAttributeValue(window, "AXPosition", point) == 0
    AS.AXUIElementSetAttributeValue(window, "AXSize", size)  # again: the old place may have limited it
    return moved


def press(e: Element) -> bool:
    """AXPress: clicks the control without moving the user's pointer. False if unsupported."""
    import ApplicationServices as AS

    return AS.AXUIElementPerformAction(e.ref, "AXPress") == 0


def focus(e: Element) -> bool:
    import ApplicationServices as AS

    return AS.AXUIElementSetAttributeValue(e.ref, "AXFocused", True) == 0
