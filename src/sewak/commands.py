"""Line-command grammar: one command per line, parsed leniently.

    click #N | double #N | type #N "text"     act on element N of the AX table
    click X Y [right] | double X Y | move X Y | drag X1 Y1 X2 Y2
    scroll DY | type "text" | press KEY[+KEY] | wait MS | open "App" | open "https://..."
    draw X1 Y1 X2 Y2 [X3 Y3 ...] (freehand stroke) | set #N "text" (replace a field's text) | window left|right|full|center
    say "message" | done "summary" | look        (look: webcam photo, next turn)
    screenshot                                   (picture of the screen, next turn)

Models write bullets, numbering, backticks, click(10, 20) and smart quotes;
all are accepted. Prose lines return None and are ignored.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass

VERBS = {"click", "double", "move", "drag", "scroll", "type", "press", "wait", "say", "done", "open", "look", "screenshot", "set", "window", "draw"}
MAX_POINTS = 200
WINDOW_PLACES = {"left", "right", "full", "center"}
NUM_ARGS = {"click": 2, "double": 2, "move": 2, "drag": 4, "scroll": 1, "wait": 1}


@dataclass
class Command:
    verb: str
    nums: list[int]
    text: str = ""
    button: str = "left"
    line: str = ""
    element: int | None = None  # click #N / double #N / type #N
    replace: bool = False  # set #N "text": type over what is there


def parse_line(line: str) -> Command | None:
    """One model line -> Command, or None for prose/garbage."""
    s = line.strip().lstrip("-*• ").strip().strip("`").strip()
    s = re.sub(r"^\d+[.)]\s*", "", s)
    m = re.match(r"[A-Za-z_]+", s)
    if m and m.group().lower() in NUM_ARGS:  # click(10, 20) -> click 10 20; typed text keeps its punctuation
        s = re.sub(r"[(),]", " ", s)
    s = s.replace("“", '"').replace("”", '"')
    try:
        parts = shlex.split(s)
    except ValueError:
        return None
    if not parts or parts[0].lower() not in VERBS:
        return None
    verb, args = parts[0].lower(), parts[1:]
    if verb == "press" and args and re.fullmatch(r"#\d+", args[0]):
        verb = "click"  # "press #3": a button, not a key
    if verb == "type" and not "".join(args):
        return None
    if verb == "window":
        return Command(verb, [], text=args[0].lower(), line=line.strip()) if args and args[0].lower() in WINDOW_PLACES else None
    replace = verb == "set"
    if replace:
        if not args or not re.fullmatch(r"#\d+", args[0]):
            return None
        verb = "type"  # the same thing to the safety gate and the executor
    if verb in ("click", "double", "type") and args and re.fullmatch(r"#\d+", args[0]):
        if verb == "type" and len(args) < 2:
            return None
        text = " ".join(args[1:]).replace("\\n", "\n") if verb == "type" else ""
        return Command(verb, [], text=text, element=int(args[0][1:]), line=line.strip(), replace=replace)
    if verb == "draw":
        try:
            nums = [int(float(a)) for a in args]
        except ValueError:
            return None
        if len(nums) < 4 or len(nums) % 2 or len(nums) > 2 * MAX_POINTS:
            return None
        return Command(verb, nums, line=line.strip())
    if verb in NUM_ARGS:
        try:
            nums = [int(float(a)) for a in args[: NUM_ARGS[verb]]]
        except ValueError:
            return None
        if len(nums) != NUM_ARGS[verb]:
            return None
        button = "right" if verb == "click" and "right" in [a.lower() for a in args] else "left"
        return Command(verb, nums, button=button, line=line.strip())
    if verb == "press":
        return Command(verb, [], text=args[0].lower(), line=line.strip()) if args else None
    if verb == "type" and s[len(parts[0]):].lstrip()[:1] in ("'", '"'):
        # quoted: type only the quoted text; small models add `at #3` / `into #3` after it
        target = next((int(a[1:]) for a in args[1:] if re.fullmatch(r"#\d+", a)), None)
        return Command(verb, [], text=args[0].replace("\\n", "\n"), element=target, line=line.strip()) if args else None
    return Command(verb, [], text=" ".join(args).replace("\\n", "\n"), line=line.strip())
