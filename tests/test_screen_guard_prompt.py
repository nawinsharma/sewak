from PIL import Image

from sewak import ax
from sewak.guard import Guard
from sewak.prompt import build_context
from sewak.screen import diff


def test_diff():
    a, b = Image.new("RGB", (200, 100), "white"), Image.new("RGB", (200, 100), "black")
    assert diff(a, a) == 0
    assert diff(a, b) > 200


def test_guard_touch():
    gd = Guard()
    assert not gd.touched_since(0.5)
    gd.touched = 1.0
    assert gd.touched_since(0.5) and not gd.touched_since(2.0)


def test_context_wraps_elements_and_caps_history():
    els = [ax.Element(1, "button", "Go", 0, 0, 10, 10)]
    ctx = build_context("search", "Safari", els, 1.0, [f"click {i} 0" for i in range(50)])
    assert "<elements>\n#1 button \"Go\" at 5,5\n</elements>" in ctx
    assert "click 20 0" in ctx and "click 19 0" not in ctx  # last 30 commands only
    assert ctx.count("click ") == 30


def test_context_says_when_camera_is_off():
    assert "Camera: off" in build_context("watch me", "Finder", [], 1.0, [])
    assert "Camera: off" not in build_context("watch me", "Finder", [], 1.0, [], camera=True)
