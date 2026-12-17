import sys
import types

import pytest
from PIL import Image

from sewak import agent, ax


@pytest.fixture
def fake_run(monkeypatch, tmp_path):
    """Run one dry-run task against scripted replies; returns the parts sent each turn."""
    def go(replies, els=(), max_turns=1):
        sent, script = [], iter(replies)

        def stream(model, system, parts, effort, base_url):
            sent.append(parts)
            yield from next(script)

        monkeypatch.setitem(sys.modules, "pyautogui",
                            types.SimpleNamespace(size=lambda: types.SimpleNamespace(width=100)))
        monkeypatch.setattr(agent, "RUNS_DIR", tmp_path)
        monkeypatch.setattr(agent, "screenshot", lambda: Image.new("RGB", (100, 100)))
        monkeypatch.setattr(agent.screen, "size", lambda: (100, 100))
        monkeypatch.setattr(agent.ax, "elements", lambda front: ("Notes", list(els)))
        monkeypatch.setattr(agent.ax, "front_app", lambda: (42, "Notes"))
        monkeypatch.setattr(agent.providers, "stream", stream)
        agent.run("x", "m", live=False, max_turns=max_turns, effort="low")
        return [[kind for kind, _ in parts] for parts in sent]
    return go


BUTTONS = [ax.Element(i, "button", f"b{i}", 0, 0, 9, 9) for i in range(1, 11)]


def test_runaway_reply_is_cut_off(fake_run, capsys):
    pulled = []

    def endless():
        while True:
            pulled.append(1)
            yield "press a\n"

    fake_run([endless()])
    assert len(pulled) == agent.MAX_COMMANDS
    assert capsys.readouterr().out.count("press a") == agent.MAX_COMMANDS


def test_picture_only_when_the_element_list_is_thin(fake_run):
    assert fake_run([["done"]], BUTTONS) == [["text"]]
    assert fake_run([["done"]], BUTTONS[:3]) == [["image", "text"]]


def test_model_can_ask_for_a_picture(fake_run):
    # the extra look does not use up the single dry-run turn
    assert fake_run([["screenshot\n"], ["done"]], BUTTONS) == [["text"], ["image", "text"]]


def test_stuck_task_stops(monkeypatch, fake_run, capsys):
    monkeypatch.setattr(agent, "start_guard", lambda: types.SimpleNamespace(
        reset=lambda: None, wait_quiet=lambda: None, stopped=False, touched_since=lambda t: False))
    monkeypatch.setattr(agent, "execute", lambda *a, **k: "ran")
    monkeypatch.setattr(agent, "release_all", lambda: None)
    monkeypatch.setattr(agent, "settle", lambda front, **kwargs: None)
    run = agent.run
    monkeypatch.setattr(agent, "run", lambda *a, **k: run(*a, **{**k, "live": True}))
    turns = fake_run([["click #1\n"] for _ in range(9)], BUTTONS, max_turns=9)
    assert len(turns) == 3 and "stuck" in capsys.readouterr().out
    assert turns[2] == ["image", "text"]  # it got a picture before giving up


def test_stop_ends_the_whole_request(monkeypatch):
    from sewak import cli
    from sewak.guard import Guard

    guard, asked_model = Guard(), []

    def stop_while_opening(cmd, *args, **kwargs):
        guard.stopped = True  # Esc twice while the app is opening
        return "ran"

    monkeypatch.setattr(agent, "execute", stop_while_opening)
    monkeypatch.setattr(agent, "release_all", lambda: None)
    monkeypatch.setattr(agent.ax, "front_app", lambda: (1, "Chrome"))
    monkeypatch.setattr(cli, "run", lambda *a, **k: asked_model.append(a))
    args = types.SimpleNamespace(live=True, model="m", effort="low", camera=False, base_url=None, speak=False)
    cli.handle("open chrome and find a cheap flight", args, 5, guard)
    cli.handle("open chrome and search for cats", args, 5, guard)
    assert guard.stopped and not asked_model


def test_settle_returns_fast_when_nothing_changes(monkeypatch):
    import time
    monkeypatch.setattr(agent, "signature", lambda front: ("same",))
    t0 = time.monotonic(); agent.settle(None)
    assert time.monotonic() - t0 < 0.8


def test_settle_waits_for_a_change_to_finish(monkeypatch):
    import time
    states = iter(["a", "a", "b", "c", "c"] + ["c"] * 50)
    monkeypatch.setattr(agent, "signature", lambda front: next(states))
    t0 = time.monotonic(); agent.settle(None)
    assert 0.35 < time.monotonic() - t0 < 0.8


def test_an_app_that_needed_a_picture_gets_one_every_turn(fake_run):
    # it used to alternate: no picture, "screenshot", picture, no picture, "screenshot" ...
    turns = fake_run([["screenshot\n"], ["click #1\n"], ["click #2\n"], ["done"]], BUTTONS, max_turns=3)
    assert turns == [["text"], ["image", "text"], ["image", "text"], ["image", "text"]]


def test_visual_requests_start_with_a_picture():
    for text in ("draw a cat", "what color is it", "open excalidraw"):
        assert agent.VISUAL.search(text), text
    assert not agent.VISUAL.search("compute 12 times 9")
