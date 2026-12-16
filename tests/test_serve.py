import io
import json
import threading
import time

from sewak import serve, ui


def start(monkeypatch, handle):
    """A Brain with a scripted task handler. Returns (brain, events so far)."""
    out = io.StringIO()
    brain = serve.Brain(out)
    monkeypatch.setattr(ui, "_show", brain.show)
    monkeypatch.setattr(ui, "_ask", brain.ask)
    monkeypatch.setattr(serve.cli, "handle", handle)
    return brain, lambda: [json.loads(line) for line in out.getvalue().splitlines()]


def run_until_asked(brain, events, message):
    worker = threading.Thread(target=brain.work, args=(message,), daemon=True)
    worker.start()
    while not any(e["type"] == "ask" for e in events()):
        time.sleep(0.01)
    return worker


def asks(task, args, turns, guard):
    ui.show("  💬 result: " + str(ui.ask("  ⚠️  confirm `press return` in Notes?")), "reply")


def test_question_reaches_the_app_and_only_its_own_answer_counts(monkeypatch):
    brain, events = start(monkeypatch, asks)
    worker = run_until_asked(brain, events, {"text": "x"})
    brain.listen(io.StringIO('not json\n{"type":"answer","id":99,"ok":true}\n{"type":"answer","id":1,"ok":true}\n'))
    worker.join(2)
    assert events() == [
        {"type": "ask", "id": 1, "text": "Press return in Notes?"},
        {"type": "line", "kind": "reply", "text": "result: True"},
        {"type": "finished"},
    ]


def test_stop_answers_no_and_stays_stopped(monkeypatch):
    brain, events = start(monkeypatch, asks)
    worker = run_until_asked(brain, events, {"text": "x"})
    brain.stop()
    worker.join(2)
    assert events()[1]["text"] == "result: False"
    assert brain.ask("again?") is False


def test_a_fatal_problem_is_reported_not_fatal(monkeypatch):
    def fails(*args):
        raise SystemExit("Grant Screen Recording")
    brain, events = start(monkeypatch, fails)
    brain.work({"text": "x"})
    assert events() == [{"type": "line", "kind": "error", "text": "Grant Screen Recording"}, {"type": "finished"}]


def test_plain_words():
    f = serve.friendly
    assert f('click #7  -> #7 button "Send"') == "Click “Send”"
    assert f('type #3 "hi there"  -> #3 textfield "Message"') == 'Type "hi there" into “Message”'
    assert f('confirm `click #7`  -> #7 button "Pay $5" in Shop?') == "Click “Pay $5” in Shop?"
    assert f('confirm `type "rm | x"` in Terminal?') == 'Type "rm | x" in Terminal?'
    assert f('click 5 6  -> points [5, 6]  (would ask)') == "Click 5 6 (would ask first)"
    assert f('open "Notes"') == "Open Notes" and f("press cmd+n") == "Press cmd+n"


def test_microphone_silence_is_recognised():
    import numpy as np

    from sewak import voice
    assert voice.silent(np.zeros(1600, dtype="float32"))
    assert not voice.silent(np.full(1600, 1e-4, dtype="float32")) and not voice.silent(np.zeros(0))


def test_double_tap_stops_and_yes_no():
    import time

    import pytest
    Quartz = pytest.importorskip("Quartz")
    from sewak import voice

    p, calls = voice.PushToTalk(), []
    p.on_double_tap = lambda: calls.append("stop")

    def tap():
        for down in (True, False):
            e = Quartz.CGEventCreateKeyboardEvent(None, 61, down)
            Quartz.CGEventSetFlags(e, Quartz.kCGEventFlagMaskAlternate if down else 0)
            p._on_event(Quartz.kCGEventFlagsChanged, e)

    tap()
    assert calls == []  # one tap: nothing
    tap()
    assert calls == ["stop"]  # two quick taps
    time.sleep(voice.DOUBLE_TAP_S + 0.05)
    tap()
    assert calls == ["stop"]
    assert p.record(timeout=0.05) is None  # nobody holds the key: gives up instead of hanging
    for heard, ok in (("Yes.", True), ("Sure, do it", True), ("Ho", True), ("No, don't", False),
                      ("", False), ("yes no", False), ("hmm", False)):
        assert voice.is_yes(heard) is ok, heard
