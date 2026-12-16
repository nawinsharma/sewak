from sewak import ax
from sewak.act import execute
from sewak.commands import parse_line

ELEMENTS = [ax.Element(1, "button", "Send", 100, 100, 50, 20)]


def test_dry_run_posts_nothing():
    assert execute(parse_line("click #1"), 1.0, live=False, elements=ELEMENTS) == "dry"
    assert execute(parse_line("click 5 5"), 1.0, live=False) == "dry"


def test_unknown_element_is_invalid():
    assert execute(parse_line("click #9"), 1.0, live=False, elements=ELEMENTS) == "invalid"


def test_denied_never_runs():
    assert execute(parse_line('type "sudo rm -rf /"'), 1.0, live=True) == "denied"


def test_open_rejects_option_like_names():
    assert execute(parse_line('open "-n /bin/sh"'), 1.0, live=True) == "denied"
    assert execute(parse_line('open "Photo Booth"'), 1.0, live=False) == "dry"


def live_setup(monkeypatch, focus=True, fields=(("", None),)):
    """A live run with fake input: records what would be sent, in order."""
    import sys
    import types

    from sewak import act

    sent, values = [], list(fields)
    monkeypatch.setitem(sys.modules, "pyautogui", types.SimpleNamespace(
        hotkey=lambda *k: sent.append(k), write=lambda s, interval: sent.append(s)))
    monkeypatch.setattr("builtins.input", lambda _: "y")
    monkeypatch.setattr(act.ax, "activate", lambda pid: sent.append(("activate", pid)) or focus)
    monkeypatch.setattr(act.ax, "front_app", lambda: NOTES)
    monkeypatch.setattr(act.ax, "focused", lambda pid: values.pop(0) if len(values) > 1 else values[0])
    return sent


NOTES = (42, "Notes")


def test_input_goes_to_the_app_the_model_saw(monkeypatch):
    sent = live_setup(monkeypatch, fields=[("AXTextArea", ""), ("AXTextArea", "buy milk")])
    assert execute(parse_line('type "buy milk"'), 1.0, live=True, target=NOTES) == "ran"
    assert sent == [("activate", 42), "buy milk"]


def test_nothing_is_sent_if_the_app_cannot_be_refocused(monkeypatch):
    sent = live_setup(monkeypatch, focus=False)
    for line in ("press return", 'type "buy milk"'):
        assert execute(parse_line(line), 1.0, live=True, target=NOTES) == "invalid"
    assert sent == [("activate", 42)] * 2


def test_typing_that_goes_nowhere_is_reported(monkeypatch):
    live_setup(monkeypatch, fields=[("AXTextArea", "old")])
    assert execute(parse_line('type "buy milk"'), 1.0, live=True, target=NOTES) == "invalid"
    sent = live_setup(monkeypatch, fields=[("AXOutline", None)])  # a list has the focus
    assert execute(parse_line('type "buy milk"'), 1.0, live=True, target=NOTES) == "invalid"
    assert sent == [("activate", 42)]


def test_label_on_a_button_does_not_hide_its_name(monkeypatch, capsys):
    page = [ax.Element(1, "button", "Pay $49.99", 0, 0, 100, 40), ax.Element(2, "text", "$49.99", 40, 10, 20, 20)]
    for line in ("click #2", "click 50 20", "click #1"):
        execute(parse_line(line), 1.0, live=False, elements=page)
    assert capsys.readouterr().out.count("would ask") == 3


def test_drag_and_draw_press_move_release(monkeypatch):
    import sys
    import types

    events = []
    fake = types.SimpleNamespace(
        moveTo=lambda x, y, duration=0: events.append(("move", x, y)),
        mouseDown=lambda button: events.append(("down", button)),
        mouseUp=lambda button: events.append(("up", button)))
    monkeypatch.setitem(sys.modules, "pyautogui", fake)
    assert execute(parse_line("drag 1 2 3 4"), 2.0, live=True) == "ran"
    assert events == [("move", 2, 4), ("down", "left"), ("move", 6, 8), ("up", "left")]
    events.clear()
    execute(parse_line("draw 0 0 5 5 9 0"), 1.0, live=True)
    assert events == [("move", 0, 0), ("down", "left"), ("move", 5, 5), ("move", 9, 0), ("up", "left")]
