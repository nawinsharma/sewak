"""Accessibility element table of the front app (macOS AX API).

The model gets a numbered list of the buttons, fields and links it can see,
and acts with `click #N` / `type #N "..."` instead of guessing pixels.
Pressing through AX also leaves the user's pointer where it is.

macOS imports stay inside functions so the pure helpers test anywhere.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

ACTIONABLE = {
    "AXButton", "AXTextField", "AXTextArea", "AXCheckBox", "AXRadioButton", "AXPopUpButton",
    "AXComboBox", "AXLink", "AXMenuButton", "AXMenuItem", "AXSlider", "AXDisclosureTriangle",
    "AXIncrementor", "AXSearchField", "AXTab",
}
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
        name = clean(e.name)
        lines.append(f'#{e.id} {e.role} "{name}" at {round(cx / scale)},{round(cy / scale)}')
    return "\n".join(lines)


def hit(elements: list[Element], px: float, py: float) -> Element | None:
    """Smallest element containing a point (screen points): what a pixel click lands on."""
    under = [e for e in elements if e.contains(px, py)]
    return min(under, key=lambda e: e.w * e.h, default=None)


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


def elements(front: tuple[int, str] | None = None, max_nodes: int = 4000, max_elements: int = 150,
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
    nodes = 0
    while stack and nodes < max_nodes and len(found) < max_elements and time.monotonic() < deadline:
        el = stack.pop(0)  # breadth-first: top-level controls before deep content
        nodes += 1
        role = _attr(el, "AXRole") or ""
        if _attr(el, "AXSubrole") == "AXSecureTextField":
            continue
        children = _attr(el, "AXChildren")
        if children:
            stack.extend(children)
        if role not in ACTIONABLE:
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
        if role in TEXT_ROLES and (value := _attr(el, "AXValue")):
            name = f"{name} value='{clean(value, 30)}'".strip()
        if not name and role not in TEXT_ROLES:
            continue  # an unnamed button tells the model nothing the screenshot doesn't
        key = (role, name, round(p.x), round(p.y), round(s.width), round(s.height))
        if key in seen:
            continue
        seen.add(key)
        found.append(Element(len(found) + 1, role.removeprefix("AX").lower(), clean(name),
                             p.x, p.y, s.width, s.height, el))
    return app_name, found


def press(e: Element) -> bool:
    """AXPress: clicks the control without moving the user's pointer. False if unsupported."""
    import ApplicationServices as AS

    return AS.AXUIElementPerformAction(e.ref, "AXPress") == 0


def focus(e: Element) -> bool:
    import ApplicationServices as AS

    return AS.AXUIElementSetAttributeValue(e.ref, "AXFocused", True) == 0
