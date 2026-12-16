from PIL import Image

from sewak import agent


def test_runaway_reply_is_cut_off(monkeypatch, tmp_path, capsys):
    import sys
    import types

    pulled = []

    def endless(*args, **kwargs):
        while True:
            pulled.append(1)
            yield "press a\n"

    monkeypatch.setitem(sys.modules, "pyautogui", types.SimpleNamespace(size=lambda: types.SimpleNamespace(width=100)))
    monkeypatch.setattr(agent, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(agent, "screenshot", lambda: Image.new("RGB", (100, 100)))
    monkeypatch.setattr(agent.ax, "elements", lambda front: ("Notes", []))
    monkeypatch.setattr(agent.ax, "front_app", lambda: (42, "Notes"))
    monkeypatch.setattr(agent.providers, "stream", endless)
    agent.run("x", "m", live=False, max_turns=1, effort="low")
    assert len(pulled) == agent.MAX_COMMANDS
    assert capsys.readouterr().out.count("press a") == agent.MAX_COMMANDS
